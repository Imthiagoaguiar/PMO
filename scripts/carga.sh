#!/bin/bash
# Teste de carga completo num ambiente DESCARTÁVEL (não toca no seu banco nem na API da porta 8000):
#   - banco Postgres "pmo_carga" (criado e apagado aqui), Redis no banco 2, API na porta 8200
#   - API com WEB_CONCURRENCY processos (padrão 2, como em produção) + 1 worker da fila
#   - front montado apontando para essa API (porta 5280), para medir as telas num navegador de verdade
#   - monitora conexões do Postgres e CPU; no fim, uma rodada do vigia olhando este ambiente
#
# Cenário padrão ("entrada"): mede as telas com o sistema vazio; 500 pessoas entram (espalhadas em
# CHEGADA s) e, todas logadas, usam ao mesmo tempo por USO s; as telas são medidas de novo nesse meio.
#   scripts/carga.sh
#   USUARIOS=500 PAUSA=0.2:1 WEB_CONCURRENCY=4 scripts/carga.sh     # pico: cliques sem parar, 4 processos
#   MODO=fases FASES=100:60,500:60 scripts/carga.sh                  # o cenário antigo, por fases
#
# Precisa de: Postgres e Redis no ar (brew services) e o .env com DATABASE_URL (usa o mesmo usuário).
set -euo pipefail
# No Mac: não deixa o computador dormir no meio do teste (em 22/12/2026 ele dormiu e a medição se perdeu).
if command -v caffeinate >/dev/null && [ -z "${CARGA_ACORDADO:-}" ]; then
  CARGA_ACORDADO=1 exec caffeinate -i "$0" "$@"
fi
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"
PY="$RAIZ/.venv/bin/python"
PGB="${PG_BIN_DIR:-/opt/homebrew/opt/postgresql@17/bin}"
USUARIOS="${USUARIOS:-500}"; PROJETOS="${PROJETOS:-2000}"; TAREFAS="${TAREFAS:-25}"
MODO="${MODO:-entrada}"; CHEGADA="${CHEGADA:-10}"; USO="${USO:-120}"; PAUSA="${PAUSA:-3:8}"; RODADAS="${RODADAS:-5}"
FASES="${FASES:-50:60,150:60,300:60}"; WEB_CONCURRENCY="${WEB_CONCURRENCY:-2}"
SAIDA="${SAIDA:-$RAIZ/logs/carga-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$SAIDA"

BASE_URL="$(grep '^DATABASE_URL=' .env | cut -d= -f2-)"
DONO="$(echo "$BASE_URL" | sed -E 's#^[^:]+://([^:@/]+).*#\1#')"
export DATABASE_URL="$(echo "$BASE_URL" | sed -E 's#/[^/]+$#/pmo_carga#')"
export REDIS_URL="redis://localhost:6379/2" LIMITES_BACKEND=redis FILA_SINCRONA=false
export LOG_ARQUIVO="$SAIDA/api.log" LOG_ARQUIVO_TRABALHADOR="$SAIDA/trabalhador.log" LOG_ARQUIVO_LIMPEZA= LOG_ARQUIVO_BACKUP=
export BACKUP_DIR= RESEND_API_KEY= CLERK_EMISSOR= VERIFICAR_SENHAS_VAZADAS=false EXIGIR_2FA_ADMIN=false
export VIGIA_API_URL="http://localhost:8200" PYTHONPATH="$RAIZ"
export CORS_ORIGENS='["http://localhost:5280"]' COOKIE_SECURE=false
PIDS=()

limpar() {
  for p in "${PIDS[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done
  sleep 2
  "$PGB/dropdb" -h localhost --if-exists pmo_carga 2>/dev/null && echo "pmo_carga apagado" || true
  redis-cli -n 2 FLUSHDB >/dev/null 2>&1 || true
}
trap limpar EXIT

echo "== Banco descartável pmo_carga (resultados em $SAIDA)"
"$PGB/dropdb" -h localhost --if-exists pmo_carga
"$PGB/createdb" -h localhost -O "$DONO" pmo_carga
"$PGB/psql" -h localhost -d pmo_carga -qc "ALTER SCHEMA public OWNER TO \"$DONO\""
redis-cli -n 2 FLUSHDB >/dev/null
"$PY" -m alembic upgrade head 2>&1 | tail -1
"$PY" scripts/carga.py semear --usuarios "$USUARIOS" --projetos "$PROJETOS" --tarefas "$TAREFAS"

echo "== API ($WEB_CONCURRENCY processos) na porta 8200 + worker"
"$PY" -m uvicorn app.main:app --port 8200 --workers "$WEB_CONCURRENCY" --log-level warning \
  --proxy-headers --forwarded-allow-ips 127.0.0.1 > "$SAIDA/uvicorn.txt" 2>&1 &
API_PID=$!
PIDS+=($API_PID)
# Segundos de CPU já gastos pela API (processo principal + os filhos do uvicorn). A diferença entre duas
# leituras dividida pelo tempo = quantos núcleos a API usou de verdade (o %CPU do ps é uma média que engana).
cpu_api() {
  ps -o time= -p "$API_PID,$(pgrep -d, -P "$API_PID")" 2>/dev/null |
    awk '{n=split($1,p,":"); s=0; for(i=1;i<=n;i++) s=s*60+p[i]; t+=s} END {printf "%.1f", t}'
}
nucleos() {  # nucleos <cpu antes> <cpu depois> <segundos>
  awk -v a="$1" -v b="$2" -v t="$3" 'BEGIN {printf "%.1f núcleos em média (%.0f s de CPU em %.0f s)", (b-a)/t, b-a, t}'
}
"$PY" -m app.trabalhador > "$SAIDA/trabalhador.txt" 2>&1 &
PIDS+=($!)
for _ in $(seq 1 60); do curl -sf http://localhost:8200/saude >/dev/null && break; sleep 0.5; done
curl -sf http://localhost:8200/saude || { cat "$SAIDA/uvicorn.txt"; exit 1; }
echo

# Monitor: conexões do Postgres (por estado) e CPU/memória dos processos da API, a cada 2 s.
(
  echo "hora conexoes_ativas conexoes_ociosas aguardando_lock cpu_api_% mem_api_MB"
  while true; do
    linha=$("$PGB/psql" -h localhost -d pmo_carga -Atc "select count(*) filter (where state='active'), count(*) filter (where state like 'idle%'), count(*) filter (where wait_event_type='Lock') from pg_stat_activity where datname='pmo_carga'" 2>/dev/null | tr '|' ' ')
    uso=$(ps -A -o pid=,ppid=,%cpu=,rss=,command= | awk '/uvicorn app.main:app --port 8200|multiprocessing.spawn|resource_tracker/ {c+=$3; m+=$4} END {printf "%.0f %.0f", c, m/1024}')
    echo "$(date +%H:%M:%S) $linha $uso"
    sleep 2
  done
) > "$SAIDA/monitor.txt" &
PIDS+=($!)

if [ "$MODO" = "fases" ]; then
  echo "== Carga: fases $FASES (cada usuário virtual com o próprio IP)"
  "$PY" scripts/carga.py rodar --url http://localhost:8200 --fases "$FASES" --usuarios "$USUARIOS" | tee "$SAIDA/resultado.txt"
  echo "== Escritório atrás de um IP só: 120 logins juntos"
  "$PY" scripts/carga.py login-mesmo-ip --url http://localhost:8200 --quantos 120 --usuarios "$USUARIOS" | tee -a "$SAIDA/resultado.txt"
else
  echo "== Front apontando para a API de carga (porta 5280)"
  (cd frontend && VITE_API_URL=http://localhost:8200 npx vite build --outDir "$SAIDA/front" --emptyOutDir --logLevel error)
  (cd frontend && npx vite preview --outDir "$SAIDA/front" --port 5280 --strictPort --host localhost > "$SAIDA/front.txt" 2>&1) &
  PIDS+=($!)
  for _ in $(seq 1 40); do curl -sf http://localhost:5280/ >/dev/null && break; sleep 0.5; done
  TELA=(env CARGA_SAIDA="$SAIDA" node scripts/carga-tela.mjs http://localhost:5280 u0@carga.com "$("$PY" -c 'import sys; sys.path.insert(0, "scripts"); import carga; print(carga.SENHA)')" "$RODADAS")

  echo "== Antes: telas com o sistema vazio"
  "${TELA[@]}" "sistema vazio" | tee "$SAIDA/resultado.txt"

  echo "== $USUARIOS pessoas entram e usam ao mesmo tempo por ${USO}s (pausa $PAUSA s entre cliques)"
  rm -f "$SAIDA/entraram"
  CPU0=$(cpu_api); T0=$(date +%s)
  "$PY" scripts/carga.py entrada --url http://localhost:8200 --usuarios "$USUARIOS" --chegada "$CHEGADA" \
    --uso "$USO" --pausa "$PAUSA" --sinal "$SAIDA/entraram" > "$SAIDA/carga.txt" 2>&1 &
  CARGA=$!
  PIDS+=($CARGA)
  while [ ! -f "$SAIDA/entraram" ] && kill -0 $CARGA 2>/dev/null; do sleep 1; done
  CPU1=$(cpu_api); T1=$(date +%s)
  sleep 10  # todos logados e já clicando
  "${TELA[@]}" "com $USUARIOS pessoas logadas usando" | tee -a "$SAIDA/resultado.txt"
  wait $CARGA || true
  CPU2=$(cpu_api); T2=$(date +%s)
  cat "$SAIDA/carga.txt" | tee -a "$SAIDA/resultado.txt"
  {
    echo "CPU da API na entrada: $(nucleos "$CPU0" "$CPU1" $((T1 - T0)))"
    echo "CPU da API no uso:     $(nucleos "$CPU1" "$CPU2" $((T2 - T1)))"
    "$PY" scripts/carga.py servidor --log "$SAIDA/api.log" --de "$T0" --ate "$T1" --titulo "entrada (inclui a espera na fila da API)"
    "$PY" scripts/carga.py servidor --log "$SAIDA/api.log" --de "$T1" --ate "$T2" --titulo "uso com todos logados"
  } | tee -a "$SAIDA/resultado.txt"
fi

echo "== Pico do monitor"
sort -k2 -n "$SAIDA/monitor.txt" | tail -1 | sed 's/^/conexões ativas no pico: /'
awk 'NR>1 && $5>m {m=$5; l=$0} END {print "CPU da API no pico: " l}' "$SAIDA/monitor.txt"

echo "== Vigia olhando este ambiente"
"$PY" -m app.vigia --uma-vez 2>&1 | tail -3 | tee -a "$SAIDA/resultado.txt"
"$PY" -c "
from app.database import SessionLocal
from app.models import VigiaRodada
from sqlalchemy import select
with SessionLocal() as db:
    r = db.scalar(select(VigiaRodada).order_by(VigiaRodada.id.desc()))
    for a in r.achados: print(' -', a['gravidade'], a['origem'], '|', a['titulo'], '|', '; '.join(a['evidencias'])[:200])
" | tee -a "$SAIDA/resultado.txt"

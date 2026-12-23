#!/bin/bash
# Teste de carga no SERVIDOR DE VERDADE, rodado do seu Mac (o simulador fica fora do servidor, como os clientes).
#
#   SERVIDOR=metvo@IP_DO_SERVIDOR DOMINIO=app.metvo.com.br PW_CHANNEL=chrome scripts/carga-servidor.sh
#
# O que acontece (≈ 10 min; o sistema fica uns 30 s fora do ar em cada troca de modo):
#   1. no servidor: cria o banco descartável pmo_carga e semeia 500 pessoas de 25 empresas e 2000 projetos;
#   2. liga o modo teste (deploy/docker-compose.carga.yml): a API passa a usar o pmo_carga;
#   3. daqui: mede as telas num Chrome de verdade com o sistema vazio; as 500 pessoas entram e usam por
#      2 minutos; mede as telas de novo nesse meio. Enquanto isso, anota a CPU e a memória do servidor;
#   4. traz o log da API (quanto o servidor levou, sem a internet) e monta o relatório;
#   5. SEMPRE no fim, mesmo se der erro ou você apertar Ctrl+C: volta o modo normal e apaga o pmo_carga.
# O banco de verdade não é tocado, mas durante o teste quem entrar no sistema vê os dados de teste:
# rode antes de abrir para os clientes ou numa janela combinada.
#
# Precisa de: acesso SSH ao servidor (o mesmo do "Colocar no ar"), o código atualizado lá (git pull) e uma
# internet boa aqui (cabo de preferência): 500 pessoas puxam uns 50 Mbit/s.
set -euo pipefail
if command -v caffeinate >/dev/null && [ -z "${CARGA_ACORDADO:-}" ]; then
  CARGA_ACORDADO=1 exec caffeinate -i "$0" "$@"  # o Mac não dorme no meio do teste
fi
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"
PY="$RAIZ/.venv/bin/python"
: "${SERVIDOR:?defina SERVIDOR (ex.: metvo@203.0.113.10)}"
: "${DOMINIO:?defina DOMINIO (ex.: app.metvo.com.br)}"
PASTA="${PASTA:-metvo}"  # onde o repositório está no servidor (git clone ... metvo)
USUARIOS="${USUARIOS:-500}"; PROJETOS="${PROJETOS:-2000}"; TAREFAS="${TAREFAS:-25}"
CHEGADA="${CHEGADA:-10}"; USO="${USO:-120}"; PAUSA="${PAUSA:-3:8}"; RODADAS="${RODADAS:-5}"
SAIDA="${SAIDA:-$RAIZ/logs/carga-servidor-$(date +%Y%m%d-%H%M%S)}"
URL="https://$DOMINIO"
mkdir -p "$SAIDA"

ssh4() { ssh -4 -o BatchMode=yes -o ConnectTimeout=15 "$SERVIDOR" "$@"; }

echo "== Conferindo o servidor"
IP_TESTE="$(ssh4 'echo "${SSH_CLIENT%% *}"')"  # o seu IP público, como o servidor o vê (sem serviço de fora)
[ -n "$IP_TESTE" ] || { echo "Não consegui descobrir o seu IP pelo SSH."; exit 1; }
DC="docker compose --env-file deploy/.env.producao -f deploy/docker-compose.yml"
DCC="CARGA_IP=$IP_TESTE $DC -f deploy/docker-compose.carga.yml"
remoto() { ssh4 "cd $PASTA && $1"; }
remoto "test -f deploy/docker-compose.carga.yml" || {
  echo "O servidor ainda não tem deploy/docker-compose.carga.yml: rode 'git pull' na pasta $PASTA de lá."; exit 1; }
remoto 'echo "núcleos: $(nproc)  memória: $(free -m | awk "/Mem:/ {print \$2}") MB"' | tee "$SAIDA/servidor.txt"
curl -sf "$URL/api/saude" >/dev/null || { echo "$URL/api/saude não respondeu: o sistema está no ar?"; exit 1; }
echo "Seu IP (o único que pode simular pessoas no teste): $IP_TESTE"

if [ "${SIM:-}" != "1" ]; then
  printf "\nIsto liga o modo teste em %s por uns 10 minutos (quem entrar verá dados de teste). Continuar? [s/N] " "$DOMINIO"
  read -r resposta
  [ "$resposta" = "s" ] || [ "$resposta" = "S" ] || { echo "Cancelado."; exit 0; }
fi

STATS_PID=""
restaurar() {
  set +e
  [ -n "$STATS_PID" ] && kill "$STATS_PID" 2>/dev/null
  echo "== Voltando o servidor ao normal"
  remoto "$DC up -d --no-deps api trabalhador web >/dev/null 2>&1
          $DC exec -T db dropdb -U pmo --if-exists pmo_carga
          $DC exec -T redis redis-cli -n 2 FLUSHDB >/dev/null
          $DC exec -T api rm -f logs/carga-api.log logs/carga-trabalhador.log"
  for _ in $(seq 1 60); do curl -sf "$URL/api/saude" >/dev/null && break; sleep 2; done
  echo "Saúde depois do teste: $(curl -s "$URL/api/saude")"
}
trap restaurar EXIT

echo "== Banco descartável pmo_carga e semeadura (uns 2 minutos)"
remoto "$DC exec -T db dropdb -U pmo --if-exists pmo_carga && $DC exec -T db createdb -U pmo pmo_carga"
remoto "$DCC run --rm -T --no-deps api alembic upgrade head" 2>&1 | tail -1
ssh4 "cd $PASTA && $DCC run --rm -T --no-deps api python - semear --usuarios $USUARIOS --projetos $PROJETOS --tarefas $TAREFAS" \
  < scripts/carga.py

echo "== Ligando o modo teste"
remoto "$DCC up -d --no-deps api trabalhador web" 2>&1 | tail -3
for _ in $(seq 1 60); do curl -sf "$URL/api/saude" >/dev/null && break; sleep 2; done
curl -sf "$URL/api/saude" >/dev/null || { echo "A API não voltou no modo teste."; exit 1; }

# CPU (100% = 1 núcleo) e memória de cada contêiner, a cada ~3 s.
ssh4 "while true; do echo \"# \$(date +%s)\"; docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}'; sleep 1; done" \
  > "$SAIDA/servidor-stats.txt" 2>/dev/null &
STATS_PID=$!

SENHA="$("$PY" -c 'import sys; sys.path.insert(0, "scripts"); import carga; print(carga.SENHA)')"
TELA=(env CARGA_SAIDA="$SAIDA" node scripts/carga-tela.mjs "$URL" u0@carga.com "$SENHA" "$RODADAS")

echo "== Antes: telas com o sistema vazio"
"${TELA[@]}" "sistema vazio (servidor de verdade)" | tee "$SAIDA/resultado.txt"

echo "== $USUARIOS pessoas entram e usam ao mesmo tempo por ${USO}s (pausa $PAUSA s entre cliques)"
T0=$(date +%s)
"$PY" scripts/carga.py entrada --url "$URL/api" --usuarios "$USUARIOS" --chegada "$CHEGADA" \
  --uso "$USO" --pausa "$PAUSA" --sinal "$SAIDA/entraram" > "$SAIDA/carga.txt" 2>&1 &
CARGA=$!
while [ ! -f "$SAIDA/entraram" ] && kill -0 $CARGA 2>/dev/null; do sleep 1; done
T1=$(date +%s)
sleep 10  # todos logados e já clicando
"${TELA[@]}" "com $USUARIOS pessoas logadas usando (servidor de verdade)" | tee -a "$SAIDA/resultado.txt"
wait $CARGA || true
T2=$(date +%s)
cat "$SAIDA/carga.txt" | tee -a "$SAIDA/resultado.txt"

echo "== O que o próprio servidor mediu"
remoto "$DCC exec -T api cat logs/carga-api.log" > "$SAIDA/api.log" || true
{
  "$PY" scripts/carga.py servidor --log "$SAIDA/api.log" --de "$T0" --ate "$T1" --titulo "entrada (sem a internet)"
  "$PY" scripts/carga.py servidor --log "$SAIDA/api.log" --de "$T1" --ate "$T2" --titulo "uso com todos logados (sem a internet)"
  echo
  echo "=== CPU e memória do servidor ($(cat "$SAIDA/servidor.txt")) ==="
  awk -v t0="$T0" -v t1="$T1" -v t2="$T2" '
    /^# / {t=$2; next}
    t >= t0 && t < t2 {
      fase = (t < t1) ? "entrada" : "uso"; c = $2; sub("%", "", c)
      chave = fase " " $1; soma[chave] += c; n[chave]++; if (c > max[chave]) max[chave] = c
    }
    END {for (k in soma) printf "%-38s CPU média %5.0f%%  pico %5.0f%%   (100%% = 1 núcleo)\n", k, soma[k]/n[k], max[k]}
  ' "$SAIDA/servidor-stats.txt" | sort
} | tee -a "$SAIDA/resultado.txt"
echo
echo "Resultado completo: $SAIDA/resultado.txt"

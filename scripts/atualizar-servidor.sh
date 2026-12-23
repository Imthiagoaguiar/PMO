#!/bin/bash
# Atualiza o servidor com o que está no GitHub. Rode do seu Mac, na pasta do projeto, DEPOIS do git push:
#
#   scripts/atualizar-servidor.sh
#
# O que faz (uns 2 a 5 minutos; o sistema fica fora do ar só alguns segundos no fim):
#   1. confere se o seu Mac não tem commit que ainda não subiu (o servidor baixa do GitHub, não do Mac);
#   2. faz um backup do banco ANTES de atualizar (se a versão nova trouxer mudança no banco, dá para voltar);
#   3. baixa a versão nova no servidor (git pull), remonta e reinicia o que mudou, aplicando as migrations;
#   4. apaga as imagens antigas do Docker (o disco não enche com o tempo);
#   5. espera o sistema responder "ok" no endereço de verdade.
#
# Outro servidor ou domínio: SERVIDOR=metvo@outro.ip DOMINIO=app.exemplo.com.br scripts/atualizar-servidor.sh
set -euo pipefail
SERVIDOR="${SERVIDOR:-metvo@app.metvo.com.br}"
DOMINIO="${DOMINIO:-app.metvo.com.br}"
PASTA="${PASTA:-metvo}"
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"

echo "== 1/5 Conferindo o seu Mac"
git fetch -q origin
if [ -n "$(git log --oneline origin/main..HEAD 2>/dev/null)" ]; then
  echo "Você tem commits que ainda não subiram para o GitHub:"
  git log --oneline origin/main..HEAD
  echo "Rode 'git push' e depois este comando de novo."
  exit 1
fi
echo "Versão que vai para o servidor: $(git log --oneline -1 origin/main)"

remoto() { ssh -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 "$SERVIDOR" "$@"; }
remoto true 2>/dev/null || {
  echo "Não consegui entrar no servidor ($SERVIDOR)."
  echo "Se a chave SSH pediu senha, rode antes: ssh-add --apple-use-keychain ~/.ssh/id_ed25519"
  exit 1
}

DC="docker compose --env-file deploy/.env.producao -f deploy/docker-compose.yml"

echo "== 2/5 Backup do banco antes de atualizar"
if remoto "cd $PASTA && $DC ps --status running --services | grep -qx backup"; then
  remoto "cd $PASTA && $DC exec -T backup python -m app.backup" | tail -1
else
  echo "(o serviço de backup não está rodando; segui sem o backup extra)"
fi

echo "== 3/5 Baixando a versão nova e reiniciando (pode levar alguns minutos)"
remoto "cd $PASTA && git pull --ff-only -q && echo \"Servidor agora em: \$(git log --oneline -1)\""
remoto "cd $PASTA && $DC up -d --build --remove-orphans 2>&1" \
  | grep -E "Recreated|Started|Error|error|failed" | grep -v "^#" || true

echo "== 4/5 Limpando imagens antigas"
remoto "docker image prune -f >/dev/null && df -h / | awk 'NR==2 {print \"Disco livre no servidor: \" \$4 \" (\" \$5 \" usado)\"}'"

echo "== 5/5 Esperando o sistema responder"
for _ in $(seq 1 40); do
  if saude="$(curl -sf -m 5 "https://$DOMINIO/api/saude" 2>/dev/null)" && [[ "$saude" == *'"status":"ok"'* ]]; then
    echo "Pronto: https://$DOMINIO está no ar com a versão nova. ($saude)"
    exit 0
  fi
  sleep 3
done
echo "O sistema não respondeu \"ok\" em 2 minutos. Últimas linhas do log da API:"
remoto "cd $PASTA && $DC logs --tail 30 api"
exit 1

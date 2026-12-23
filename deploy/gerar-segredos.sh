#!/usr/bin/env bash
# Cria deploy/.env.producao a partir do exemplo e preenche as senhas e chaves que estiverem vazias:
# POSTGRES_PASSWORD, SECRET_KEY, CHAVE_2FA e CHAVE_MESTRA (cada uma diferente, geradas aqui no servidor).
#
#   deploy/gerar-segredos.sh
#
# Rodar de novo não troca nada que já esteja preenchido (trocar CHAVE_MESTRA ou CHAVE_2FA depois deixaria os
# dados ou o 2FA inutilizáveis). Os valores não aparecem na tela.
set -euo pipefail

cd "$(dirname "$0")"
ARQUIVO=.env.producao
if [ ! -f "$ARQUIVO" ]; then
  cp .env.producao.exemplo "$ARQUIVO"
  echo "Criado deploy/$ARQUIVO a partir do exemplo."
fi
chmod 600 "$ARQUIVO"

# Aleatório do sistema, em base64 de URL (sem + / =), como o secrets.token_urlsafe do Python.
token() { head -c "$1" /dev/urandom | base64 | tr -d '\n=' | tr '+/' '-_'; }
# Fernet e CHAVE_MESTRA: 32 bytes em base64 de URL COM o "=" do fim (é o formato que o Python espera).
chave32() { head -c 32 /dev/urandom | base64 | tr -d '\n' | tr '+/' '-_'; }

preencher() {
  local nome="$1" valor="$2"
  if grep -qE "^${nome}=.+" "$ARQUIVO"; then
    echo "  $nome: já preenchida, mantida."
  elif grep -qE "^${nome}=$" "$ARQUIVO"; then
    # Sem sed -i com o valor na linha de comando (apareceria no ps): reescreve por awk lendo do ambiente.
    VALOR="$valor" awk -v nome="$nome" 'BEGIN { FS = OFS = "=" }
      $0 == nome "=" { print nome "=" ENVIRON["VALOR"]; next } { print }' "$ARQUIVO" > "$ARQUIVO.tmp"
    chmod 600 "$ARQUIVO.tmp"
    mv "$ARQUIVO.tmp" "$ARQUIVO"
    echo "  $nome: gerada."
  else
    echo "  $nome: não achei a linha \"$nome=\" no arquivo; acrescente à mão." >&2
  fi
}

echo "Preenchendo deploy/$ARQUIVO:"
preencher POSTGRES_PASSWORD "$(token 32)"
preencher SECRET_KEY "$(token 64)"
preencher CHAVE_2FA "$(chave32)"
preencher CHAVE_MESTRA "$(chave32)"

cat <<'TEXTO'

IMPORTANTE: guarde uma cópia da CHAVE_MESTRA num cofre de senhas (1Password, Bitwarden...), LONGE deste servidor.
Sem ela, nem os backups do R2 voltam. Para ver:  grep ^CHAVE_MESTRA= deploy/.env.producao

Falta preencher à mão (veja "Colocar no ar" no README):
  RESEND_API_KEY, BACKUP_FORA_* (Cloudflare R2), VIGIA_EMAILS e, se precisar, DOMINIO e CORS_ORIGENS.
TEXTO

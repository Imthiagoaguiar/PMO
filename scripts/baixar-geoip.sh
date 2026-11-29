#!/bin/bash
# Baixa (ou atualiza) a base gratuita de localização por IP DB-IP Lite (cidade), usada no mapa da central de suporte.
# Licença CC BY 4.0: a central mostra "IP Geolocation by DB-IP". Sai uma versão nova por mês; rode 1x por mês.
# Nenhum IP é enviado para fora: a consulta é feita no próprio servidor (app/geoip.py).
#
#   scripts/baixar-geoip.sh            # grava em dados/geoip/dbip-city-lite.mmdb (GEOIP_ARQUIVO)
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
DESTINO="${GEOIP_ARQUIVO:-$RAIZ/dados/geoip/dbip-city-lite.mmdb}"
mkdir -p "$(dirname "$DESTINO")"
TEMP="$(mktemp -d)"
trap 'rm -rf "$TEMP"' EXIT
for MES in "$(date +%Y-%m)" "$(date -v-1m +%Y-%m 2>/dev/null || date -d '1 month ago' +%Y-%m)"; do
  if curl -sSf -o "$TEMP/base.mmdb.gz" "https://download.db-ip.com/free/dbip-city-lite-$MES.mmdb.gz"; then
    gunzip "$TEMP/base.mmdb.gz"
    mv "$TEMP/base.mmdb" "$DESTINO"
    echo "Base de $MES gravada em $DESTINO ($(du -h "$DESTINO" | cut -f1)). Reinicie a API para usar a nova."
    exit 0
  fi
done
echo "Não foi possível baixar a base (sem internet ou o site mudou)." >&2
exit 1

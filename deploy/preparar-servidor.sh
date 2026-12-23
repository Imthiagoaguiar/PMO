#!/usr/bin/env bash
# Prepara um VPS novo (Ubuntu LTS: 26.04 ou 24.04) para rodar o METVO. Rode UMA vez, como root, logo depois de contratar:
#
#   ssh root@IP_DO_SERVIDOR
#   curl -fsSLO https://raw.githubusercontent.com/<voce>/<repo>/main/deploy/preparar-servidor.sh   # ou scp
#   bash preparar-servidor.sh
#
# O que faz:
# - atualiza o sistema e liga as atualizações de segurança automáticas;
# - firewall: só SSH (22), HTTP (80) e HTTPS (443, TCP e UDP/HTTP3) entram;
# - fail2ban: bloqueia quem erra a senha do SSH repetidamente;
# - instala o Docker (repositório oficial) e o plugin compose;
# - cria o usuário "metvo" (no grupo docker), com a mesma chave SSH do root, para o dia a dia;
# - cria 2 GB de swap se não houver (evita o Postgres morrer por falta de memória num pico);
# - fuso horário de São Paulo.
#
# Não mexe no login do SSH por senha: desligue você mesmo depois de conferir que entra com a chave
# (PasswordAuthentication no em /etc/ssh/sshd_config.d/ e `systemctl reload ssh`).
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Rode como root (ssh root@servidor)." >&2
  exit 1
fi
. /etc/os-release
if [ "${ID:-}" != "ubuntu" ]; then
  echo "Feito para Ubuntu LTS (26.04 ou 24.04). Este é: ${PRETTY_NAME:-desconhecido}." >&2
  exit 1
fi
case "${VERSION:-}" in
  *LTS*) ;;
  *) echo "AVISO: ${PRETTY_NAME} não é LTS (só 9 meses de atualizações de segurança). Para servidor, prefira 26.04 ou 24.04 LTS." >&2 ;;
esac
# O Docker publica pacotes para cada versão do Ubuntu alguns dias ou semanas depois do lançamento.
if ! curl -fsI "https://download.docker.com/linux/ubuntu/dists/${VERSION_CODENAME}/Release" >/dev/null; then
  echo "O Docker ainda não tem pacotes para o Ubuntu ${VERSION_ID} (${VERSION_CODENAME}). Use o 24.04 LTS." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
# Num VPS recém-criado, a atualização automática do Ubuntu costuma estar rodando e prende o apt: espera a vez
# (até 10 min) em vez de falhar com "Could not get lock" (aconteceu na 1ª instalação, 23/12/2026).
apt-get() { command apt-get -o DPkg::Lock::Timeout=600 "$@"; }
echo "==> Atualizando o sistema"
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl git ufw fail2ban unattended-upgrades

echo "==> Atualizações de segurança automáticas"
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "==> Fuso horário"
timedatectl set-timezone America/Sao_Paulo

echo "==> Firewall (22, 80, 443)"
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

echo "==> fail2ban (SSH)"
systemctl enable --now fail2ban

if ! command -v docker >/dev/null 2>&1; then
  echo "==> Docker"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  # Logs dos contêineres com tamanho limitado (sem isso, crescem até encher o disco).
  cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "20m", "max-file": "5" } }
JSON
  systemctl restart docker
fi
# Atenção: o Docker abre as portas dos contêineres por fora do ufw. No docker-compose do METVO só o "web"
# (80/443) publica porta; banco e Redis ficam na rede interna.

if ! id metvo >/dev/null 2>&1; then
  echo "==> Usuário metvo"
  adduser --disabled-password --gecos "" metvo
  usermod -aG docker metvo
  if [ -f /root/.ssh/authorized_keys ]; then
    install -d -m 700 -o metvo -g metvo /home/metvo/.ssh
    install -m 600 -o metvo -g metvo /root/.ssh/authorized_keys /home/metvo/.ssh/authorized_keys
  fi
fi

if ! swapon --show | grep -q .; then
  echo "==> Swap de 2 GB"
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

echo
echo "Pronto. Próximos passos (como o usuário metvo):"
echo "  ssh metvo@$(hostname -I | awk '{print $1}')"
echo "  git clone <repositório> metvo && cd metvo"
echo "  deploy/gerar-segredos.sh"
echo "Veja \"Colocar no ar\" no README."

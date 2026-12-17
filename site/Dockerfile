# Site de divulgação do KRONO: build estático + Caddy. Independente do sistema (não fala com a API).
#   docker build -t krono-site .            (dentro da pasta site/)
#   docker run -d -p 8080:80 krono-site      (HTTP, atrás de um balanceador que faz o HTTPS)
# Veja "Site de divulgação" no README para HTTPS no próprio contêiner e para os instaladores.
FROM node:22-alpine AS build
WORKDIR /site
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
# Todas as páginas (index.html, cadastro.html...): página nova entra sozinha.
COPY *.html vite.config.js ./
COPY src ./src
COPY public ./public
RUN npm run build

FROM caddy:2.8-alpine
# Padrão: HTTP na porta 80 (atrás de um balanceador). Com -e DOMINIO=krono.com.br, HTTPS automático.
ENV DOMINIO=:80
# Endereço público da API (com /api) e do sistema: o cadastro de empresa usa. Ex.: -e API_URL=https://app.krono.com.br/api
# E-mail comercial do "Fale com a gente" (plano Empresarial). Ex.: -e CONTATO_EMAIL=comercial@krono.com.br
ENV API_URL="" APP_URL="" CONTATO_EMAIL=""
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /site/dist /srv
RUN mkdir -p /srv/instaladores
EXPOSE 80 443 443/udp
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8099/ || exit 1

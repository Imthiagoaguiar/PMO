import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';

// Política de segurança da página publicada: só carrega o que vem do próprio site.
// Entra apenas no build, porque o modo dev do Vite injeta estilos que ela bloquearia.
const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self' data:",
  // A API do sistema fica em outro endereço (config.json). Aqui vale qualquer https (e a API local, em teste);
  // no servidor, o cabeçalho do Caddy restringe ao endereço exato da API.
  "connect-src 'self' https: http://localhost:8000",
  "font-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join('; ');

const cspNoBuild = {
  name: 'metvo-csp',
  apply: 'build',
  transformIndexHtml: () => [
    { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: CSP }, injectTo: 'head-prepend' },
  ],
};

export default defineConfig({
  // Caminhos relativos: o site funciona na raiz de um domínio ou numa subpasta.
  base: './',
  plugins: [tailwindcss(), cspNoBuild],
  build: {
    rollupOptions: {
      input: { inicio: resolve(import.meta.dirname, 'index.html'), cadastro: resolve(import.meta.dirname, 'cadastro.html') },
    },
  },
});

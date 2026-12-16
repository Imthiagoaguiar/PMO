import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';

// Política de segurança da página publicada: só carrega o que vem do próprio site.
// Entra apenas no build, porque o modo dev do Vite injeta estilos que ela bloquearia.
const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self' data:",
  "connect-src 'self'",
  "font-src 'self'",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join('; ');

const cspNoBuild = {
  name: 'krono-csp',
  apply: 'build',
  transformIndexHtml: () => [
    { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: CSP }, injectTo: 'head-prepend' },
  ],
};

export default defineConfig({
  // Caminhos relativos: o site funciona na raiz de um domínio ou numa subpasta.
  base: './',
  plugins: [tailwindcss(), cspNoBuild],
});

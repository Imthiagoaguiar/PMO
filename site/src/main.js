import './style.css';
import { carregarConfig, carregarPlanos, formatarPreco, linkContato, textoDoLimite } from './config.js';

const FONTE = '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Inter, Roboto, sans-serif';

/* ---------------------------------------------------------------------------
   1. Cabeçalho com vidro fosco ao rolar
   --------------------------------------------------------------------------- */
const topNav = document.getElementById('top-nav');
function atualizarCabecalho() {
  topNav.classList.toggle('nav-scrolled', window.scrollY > 24);
}
window.addEventListener('scroll', atualizarCabecalho, { passive: true });
atualizarCabecalho();

document.getElementById('ano').textContent = String(new Date().getFullYear());

/* ---------------------------------------------------------------------------
   2. Hero: animação abstrata infinita
   --------------------------------------------------------------------------- */
const heroCanvas = document.getElementById('hero-canvas');
const heroCtx = heroCanvas.getContext('2d');
let heroW = 0;
let heroH = 0;
let heroVisivel = true;
const heroInicio = performance.now();
const mouse = { tx: 0, ty: 0, x: 0, y: 0 };

let movimentoReduzido = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function redimensionarHero() {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  heroW = window.innerWidth;
  heroH = window.innerHeight;
  heroCanvas.width = Math.floor(heroW * dpr);
  heroCanvas.height = Math.floor(heroH * dpr);
  heroCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
  desenharHero(performance.now());
}

window.addEventListener(
  'mousemove',
  (e) => {
    mouse.tx = (e.clientX / Math.max(1, heroW) - 0.5) * 2;
    mouse.ty = (e.clientY / Math.max(1, heroH) - 0.5) * 2;
  },
  { passive: true },
);

new IntersectionObserver((entradas) => {
  heroVisivel = entradas[0].isIntersecting;
}, { threshold: 0.05 }).observe(heroCanvas);

function desenharHero(agora) {
  const t = movimentoReduzido ? 4.2 : (agora - heroInicio) / 1000;

  if (movimentoReduzido) {
    mouse.x = 0;
    mouse.y = 0;
  } else {
    mouse.x += (mouse.tx - mouse.x) * 0.04;
    mouse.y += (mouse.ty - mouse.y) * 0.04;
  }

  heroCtx.fillStyle = '#FAFAFA';
  heroCtx.fillRect(0, 0, heroW, heroH);

  const celular = heroW < 768;
  const cx = heroW * 0.5 + mouse.x * (celular ? 10 : 28);
  const cy = heroH * 0.5 + mouse.y * (celular ? 8 : 22);
  const menor = Math.min(heroW, heroH);

  // Nebulosa sutil em Ocean Blue e Aqua
  const brilho = heroCtx.createRadialGradient(
    cx + Math.sin(t * 0.25) * 40,
    cy + Math.cos(t * 0.2) * 30,
    10,
    cx,
    cy,
    Math.max(heroW, heroH) * 0.62,
  );
  brilho.addColorStop(0, 'rgba(104, 207, 235, 0.22)');
  brilho.addColorStop(0.45, 'rgba(31, 75, 93, 0.05)');
  brilho.addColorStop(1, 'rgba(250, 250, 250, 0)');
  heroCtx.fillStyle = brilho;
  heroCtx.fillRect(0, 0, heroW, heroH);

  // Arcos orbitais com pulso na ponta
  const arcos = celular ? 3 : 5;
  for (let i = 0; i < arcos; i++) {
    const raio = menor * (0.34 + i * 0.14);
    const velocidade = (i % 2 === 0 ? 1 : -1) * (0.14 - i * 0.018);
    const angulo = t * velocidade + i * 1.35;
    const comprimento = 0.9 + (i % 3) * 0.42;

    heroCtx.save();
    heroCtx.translate(cx, cy);

    heroCtx.beginPath();
    heroCtx.arc(0, 0, raio, 0, Math.PI * 2);
    heroCtx.strokeStyle = 'rgba(31, 75, 93, 0.10)';
    heroCtx.lineWidth = 1;
    heroCtx.stroke();

    heroCtx.beginPath();
    heroCtx.arc(0, 0, raio, angulo, angulo + comprimento);
    heroCtx.strokeStyle = i % 2 === 0 ? `rgba(104, 207, 235, ${0.75 - i * 0.08})` : `rgba(31, 75, 93, ${0.38 - i * 0.04})`;
    heroCtx.lineWidth = i % 2 === 0 ? 1.6 : 2.2;
    heroCtx.lineCap = 'round';
    heroCtx.stroke();

    const px = Math.cos(angulo + comprimento) * raio;
    const py = Math.sin(angulo + comprimento) * raio;
    const ponto = heroCtx.createRadialGradient(px, py, 0, px, py, 14);
    ponto.addColorStop(0, 'rgba(104, 207, 235, 0.9)');
    ponto.addColorStop(1, 'rgba(104, 207, 235, 0)');
    heroCtx.fillStyle = ponto;
    heroCtx.beginPath();
    heroCtx.arc(px, py, 14, 0, Math.PI * 2);
    heroCtx.fill();

    heroCtx.restore();
  }

  // Ondas de luz deslizando na horizontal
  const ondas = celular ? 2 : 3;
  const passo = celular ? 28 : 18;
  for (let w = 0; w < ondas; w++) {
    heroCtx.save();
    heroCtx.beginPath();
    const yBase = heroH * (0.34 + w * 0.16) + mouse.y * (10 + w * 4);
    const amp = (celular ? 20 : 34) + w * 10;
    const freq = 0.0024 + w * 0.0007;
    const fase = t * (0.45 + w * 0.15) + w * 2.1;

    for (let x = -passo; x <= heroW + passo; x += passo) {
      const y = yBase + Math.sin(x * freq + fase) * amp + Math.cos(x * freq * 0.5 - fase * 0.7) * (amp * 0.4);
      if (x === -passo) heroCtx.moveTo(x, y);
      else heroCtx.lineTo(x, y);
    }

    const grad = heroCtx.createLinearGradient(0, yBase, heroW, yBase);
    grad.addColorStop(0, 'rgba(31, 75, 93, 0)');
    grad.addColorStop(0.28, w === 1 ? 'rgba(104, 207, 235, 0.6)' : 'rgba(31, 75, 93, 0.28)');
    grad.addColorStop(0.55, 'rgba(104, 207, 235, 0.4)');
    grad.addColorStop(1, 'rgba(31, 75, 93, 0)');

    heroCtx.strokeStyle = grad;
    heroCtx.lineWidth = w === 1 ? 1.4 : 1;
    heroCtx.stroke();
    heroCtx.restore();
  }
}

/* ---------------------------------------------------------------------------
   3. Teaser de 14 segundos em loop
   --------------------------------------------------------------------------- */
const teaserCanvas = document.getElementById('teaser-canvas');
const teaserCtx = teaserCanvas.getContext('2d');
const botaoPlay = document.getElementById('teaser-play-btn');
const botaoReiniciar = document.getElementById('teaser-replay-btn');
const iconePausa = document.getElementById('icon-pause');
const iconePlay = document.getElementById('icon-play');
const trilha = document.getElementById('teaser-progress-track');
const barra = document.getElementById('teaser-progress-bar');
const tempoTexto = document.getElementById('teaser-timecode');

const DURACAO = 14;
// Momento "parado" mostrado quando a animação está desligada: o nome KRONO na tela.
const QUADRO_PARADO = 11.4;
let teaserW = 0;
let teaserH = 0;
let teaserTempo = 0;
let teaserTocando = false;
let teaserVisivel = false;
let pausadoPeloUsuario = false;
let ultimoQuadro = performance.now();

function redimensionarTeaser() {
  const caixa = teaserCanvas.parentElement.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  teaserW = caixa.width;
  teaserH = caixa.height;
  teaserCanvas.width = Math.floor(teaserW * dpr);
  teaserCanvas.height = Math.floor(teaserH * dpr);
  teaserCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
  desenharTeaser(teaserTempo);
}

function atualizarControles() {
  const pct = Math.min(100, Math.max(0, (teaserTempo / DURACAO) * 100));
  barra.style.width = `${pct}%`;
  const seg = Math.floor(teaserTempo);
  trilha.setAttribute('aria-valuenow', String(seg));
  trilha.setAttribute('aria-valuetext', `${seg} de ${DURACAO} segundos`);
  tempoTexto.textContent = `00:${String(seg).padStart(2, '0')} / 00:${DURACAO}`;

  iconePausa.classList.toggle('hidden', !teaserTocando);
  iconePlay.classList.toggle('hidden', teaserTocando);
  botaoPlay.setAttribute('aria-label', teaserTocando ? 'Pausar teaser' : 'Reproduzir teaser');
}

function suavizar(x) {
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
}

function legenda(texto, alpha, yRel = 0.82) {
  if (alpha <= 0.01) return;
  teaserCtx.save();
  const tamanho = Math.max(13, Math.min(20, teaserW * 0.022));
  teaserCtx.font = `400 ${tamanho}px ${FONTE}`;
  teaserCtx.fillStyle = `rgba(31, 30, 25, ${0.85 * alpha})`;
  teaserCtx.textAlign = 'center';
  teaserCtx.textBaseline = 'middle';
  teaserCtx.fillText(texto, teaserW * 0.5, teaserH * yRel);
  teaserCtx.restore();
}

function desenharTeaser(t) {
  teaserCtx.fillStyle = '#FAFAFA';
  teaserCtx.fillRect(0, 0, teaserW, teaserH);

  const cx = teaserW * 0.5;
  const cy = teaserH * 0.45;
  const menor = Math.min(teaserW, teaserH);

  if (t < 4.5) {
    // Ato 1: ponto de luz acende e pulsa
    const entrada = Math.min(1, t / 0.8);
    const saida = t > 3.7 ? Math.max(0, 1 - (t - 3.7) / 0.8) : 1;
    const alpha = entrada * saida;

    for (let i = 0; i < 3; i++) {
      const onda = (t * 0.85 + i * 0.33) % 1;
      const r = 10 + onda * (menor * 0.36);
      teaserCtx.beginPath();
      teaserCtx.arc(cx, cy, r, 0, Math.PI * 2);
      teaserCtx.strokeStyle = `rgba(31, 75, 93, ${(1 - onda) * 0.45 * alpha})`;
      teaserCtx.lineWidth = 1.5;
      teaserCtx.stroke();
    }

    const pulso = 0.8 + 0.2 * Math.sin(t * 5.2);
    const halo = teaserCtx.createRadialGradient(cx, cy, 0, cx, cy, 56 * pulso);
    halo.addColorStop(0, `rgba(104, 207, 235, ${0.95 * alpha})`);
    halo.addColorStop(0.35, `rgba(104, 207, 235, ${0.35 * alpha})`);
    halo.addColorStop(1, 'rgba(250, 250, 250, 0)');
    teaserCtx.fillStyle = halo;
    teaserCtx.beginPath();
    teaserCtx.arc(cx, cy, 56 * pulso, 0, Math.PI * 2);
    teaserCtx.fill();

    teaserCtx.beginPath();
    teaserCtx.arc(cx, cy, 4.5, 0, Math.PI * 2);
    teaserCtx.fillStyle = `rgba(31, 75, 93, ${alpha})`;
    teaserCtx.fill();

    legenda('O tempo de um projeto nunca para.', Math.max(0, Math.min(1, (t - 0.8) / 0.8)) * saida);
  } else if (t < 9.5) {
    // Ato 2: feixes em Ocean Blue e Aqua se alinham
    const local = t - 4.5;
    const entrada = Math.min(1, local / 0.6);
    const saida = local > 4.2 ? Math.max(0, 1 - (local - 4.2) / 0.8) : 1;
    const alpha = entrada * saida;
    const alinhamento = suavizar(Math.min(1, local / 2.6));

    const feixes = 6;
    for (let i = 0; i < feixes; i++) {
      const abertura = (i - (feixes - 1) / 2) * (menor * 0.11);
      const y = cy + abertura * (1 - alinhamento * 0.72);
      const x = ((local * 210 + i * 140) % (teaserW + 260)) - 260;
      const comprimento = teaserW * (0.28 + (i % 3) * 0.12);
      const aqua = i % 2 === 0;

      const grad = teaserCtx.createLinearGradient(x, y, x + comprimento, y);
      grad.addColorStop(0, 'rgba(250, 250, 250, 0)');
      grad.addColorStop(0.5, aqua ? `rgba(104, 207, 235, ${0.75 * alpha})` : `rgba(31, 75, 93, ${0.9 * alpha})`);
      grad.addColorStop(1, 'rgba(250, 250, 250, 0)');

      teaserCtx.beginPath();
      teaserCtx.moveTo(x, y);
      teaserCtx.lineTo(x + comprimento, y);
      teaserCtx.strokeStyle = grad;
      teaserCtx.lineWidth = aqua ? 2.4 : 3.2;
      teaserCtx.lineCap = 'round';
      teaserCtx.stroke();
    }

    legenda('Quando tudo se conecta, o prazo deixa de ser surpresa.', Math.max(0, Math.min(1, (local - 0.9) / 0.8)) * saida);
  } else {
    // Ato 3: clarão revela KRONO
    const local = t - 9.5;
    const entrada = Math.min(1, local / 0.9);
    const saida = local > 3.5 ? Math.max(0, 1 - (local - 3.5) / 1.0) : 1;
    const alpha = entrada * saida;

    const raio = menor * (0.45 + Math.sin(local * 0.8) * 0.04);
    const clarao = teaserCtx.createRadialGradient(cx, cy, 0, cx, cy, raio);
    clarao.addColorStop(0, `rgba(104, 207, 235, ${0.35 * alpha})`);
    clarao.addColorStop(0.45, `rgba(104, 207, 235, ${0.12 * alpha})`);
    clarao.addColorStop(1, 'rgba(250, 250, 250, 0)');
    teaserCtx.fillStyle = clarao;
    teaserCtx.fillRect(0, 0, teaserW, teaserH);

    teaserCtx.save();
    const tamanho = Math.max(26, Math.min(54, teaserW * 0.056));
    teaserCtx.font = `600 ${tamanho}px ${FONTE}`;
    teaserCtx.fillStyle = `rgba(31, 30, 25, ${alpha})`;
    teaserCtx.textAlign = 'center';
    teaserCtx.textBaseline = 'middle';
    teaserCtx.fillText('K R O N O', cx, cy);
    teaserCtx.restore();

    legenda('Em breve na sua operação.', Math.max(0, Math.min(1, (local - 0.6) / 0.8)) * saida, 0.72);
  }

  atualizarControles();
}

// Toca sozinho quando aparece na tela, a menos que a pessoa tenha pausado ou
// o computador peça para reduzir movimento.
function decidirAutoPlay() {
  teaserTocando = teaserVisivel && !pausadoPeloUsuario && !movimentoReduzido;
  atualizarControles();
}

new IntersectionObserver((entradas) => {
  teaserVisivel = entradas[0].isIntersecting;
  decidirAutoPlay();
}, { threshold: 0.45 }).observe(teaserCanvas);

// Play manual funciona mesmo com "reduzir movimento": foi a pessoa que pediu.
botaoPlay.addEventListener('click', () => {
  teaserTocando = !teaserTocando;
  pausadoPeloUsuario = !teaserTocando;
  if (teaserTocando && teaserTempo >= DURACAO - 0.05) teaserTempo = 0;
  atualizarControles();
});

botaoReiniciar.addEventListener('click', () => {
  teaserTempo = 0;
  teaserTocando = true;
  pausadoPeloUsuario = false;
  desenharTeaser(teaserTempo);
});

function irPara(segundos) {
  teaserTempo = Math.max(0, Math.min(DURACAO - 0.01, segundos));
  desenharTeaser(teaserTempo);
}

trilha.addEventListener('click', (e) => {
  const caixa = trilha.getBoundingClientRect();
  irPara(((e.clientX - caixa.left) / caixa.width) * DURACAO);
});

trilha.addEventListener('keydown', (e) => {
  const passos = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 };
  if (e.key in passos) irPara(Math.floor(teaserTempo) + passos[e.key]);
  else if (e.key === 'Home') irPara(0);
  else if (e.key === 'End') irPara(DURACAO);
  else return;
  e.preventDefault();
});

/* ---------------------------------------------------------------------------
   4. "Reduzir movimento" do sistema: fundo parado e teaser sem tocar sozinho
   --------------------------------------------------------------------------- */
function aplicarMovimento() {
  document.body.classList.toggle('reduced-motion-mode', movimentoReduzido);
  if (movimentoReduzido) {
    desenharHero(performance.now());
    if (!teaserTocando) {
      teaserTempo = QUADRO_PARADO;
      desenharTeaser(teaserTempo);
    }
  }
  decidirAutoPlay();
}

window.matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', (e) => {
  movimentoReduzido = e.matches;
  aplicarMovimento();
});

/* ---------------------------------------------------------------------------
   5. Laço de animação
   --------------------------------------------------------------------------- */
function laco(agora) {
  const dt = Math.min(0.05, (agora - ultimoQuadro) / 1000);
  ultimoQuadro = agora;

  if (!movimentoReduzido && heroVisivel) desenharHero(agora);
  if (teaserTocando) {
    teaserTempo = (teaserTempo + dt) % DURACAO;
    desenharTeaser(teaserTempo);
  }
  requestAnimationFrame(laco);
}

window.addEventListener('resize', () => {
  redimensionarHero();
  redimensionarTeaser();
});

redimensionarHero();
redimensionarTeaser();
aplicarMovimento();
requestAnimationFrame(laco);

/* ---------------------------------------------------------------------------
   6. Download: lê public/downloads.json e aponta o botão para o instalador
   --------------------------------------------------------------------------- */
const PLATAFORMAS = {
  macos: {
    nome: 'macOS',
    formato: 'Pacote universal (.dmg)',
    requisito: 'Requer macOS 13 Ventura ou superior',
    instalar: 'Abra o arquivo .dmg e arraste o KRONO para a pasta Aplicativos.',
  },
  windows: {
    nome: 'Windows',
    formato: 'Instalador 64-bit (.exe)',
    requisito: 'Requer Windows 10 ou Windows 11 (64-bit)',
    instalar: 'Abra o instalador baixado e siga os passos na tela.',
  },
};

const abas = [...document.querySelectorAll('.platform-tab')];
const painel = document.getElementById('painel-download');
const meta = document.getElementById('platform-meta');
const requisito = document.getElementById('platform-req');
const cta = document.getElementById('download-cta');
const ctaTexto = document.getElementById('download-cta-label');
const ctaIcone = document.getElementById('download-cta-icon');
const aviso = document.getElementById('download-aviso');
const shaBloco = document.getElementById('download-sha');
const shaValor = document.getElementById('download-sha-valor');

let manifesto = null;
let plataforma = detectarPlataforma();

function detectarPlataforma() {
  const nome = (navigator.userAgentData?.platform || navigator.platform || navigator.userAgent || '').toLowerCase();
  return nome.includes('win') ? 'windows' : 'macos';
}

// Só aceita link https ou caminho do próprio site: um manifesto adulterado não
// consegue transformar o botão em "javascript:" ou em outro esquema.
function linkSeguro(url) {
  if (typeof url !== 'string' || !url.trim()) return null;
  try {
    const u = new URL(url, window.location.href);
    if (u.protocol === 'https:' || u.origin === window.location.origin) return u.href;
  } catch {
    /* URL inválida */
  }
  return null;
}

function renderizarDownload() {
  const info = PLATAFORMAS[plataforma];
  const pacote = manifesto?.plataformas?.[plataforma] ?? {};
  const url = linkSeguro(pacote.url);
  const versao = manifesto?.versao ? `Versão v${manifesto.versao}` : null;
  const tamanho = Number.isFinite(pacote.tamanho_mb) ? `${Math.round(pacote.tamanho_mb)} MB` : null;

  abas.forEach((aba) => {
    const ativa = aba.dataset.platform === plataforma;
    aba.setAttribute('aria-selected', String(ativa));
    aba.tabIndex = ativa ? 0 : -1;
    aba.classList.toggle('bg-krono-charcoal', ativa);
    aba.classList.toggle('text-krono-white', ativa);
    aba.classList.toggle('text-krono-charcoal/65', !ativa);
    aba.classList.toggle('hover:text-krono-charcoal', !ativa);
    if (ativa) painel.setAttribute('aria-labelledby', aba.id);
  });

  meta.textContent = [versao, tamanho, info.formato].filter(Boolean).join(' • ');
  requisito.textContent = info.requisito;
  aviso.textContent = '';

  if (url) {
    cta.href = url;
    cta.removeAttribute('aria-disabled');
    if (pacote.arquivo) cta.setAttribute('download', pacote.arquivo);
    else cta.removeAttribute('download');
    ctaTexto.textContent = `Baixar KRONO para ${info.nome}`;
    ctaIcone.classList.remove('hidden');
  } else {
    cta.href = '#download';
    cta.setAttribute('aria-disabled', 'true');
    cta.removeAttribute('download');
    ctaTexto.textContent = `Em breve para ${info.nome}`;
    ctaIcone.classList.add('hidden');
    aviso.textContent = 'O instalador está sendo preparado. Volte em breve.';
  }

  const sha = typeof pacote.sha256 === 'string' && /^[0-9a-f]{64}$/i.test(pacote.sha256) ? pacote.sha256 : null;
  shaBloco.classList.toggle('hidden', !(url && sha));
  shaValor.textContent = sha ?? '';
}

abas.forEach((aba, i) => {
  aba.addEventListener('click', () => {
    plataforma = aba.dataset.platform;
    renderizarDownload();
  });
  // Setas trocam de aba, como pede o padrão de abas acessíveis.
  aba.addEventListener('keydown', (e) => {
    const delta = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!delta) return;
    e.preventDefault();
    const proxima = abas[(i + delta + abas.length) % abas.length];
    plataforma = proxima.dataset.platform;
    renderizarDownload();
    proxima.focus();
  });
});

cta.addEventListener('click', (e) => {
  if (cta.getAttribute('aria-disabled') === 'true') {
    e.preventDefault();
    return;
  }
  aviso.textContent = `Seu download começou. ${PLATAFORMAS[plataforma].instalar}`;
});

renderizarDownload();

fetch('downloads.json', { cache: 'no-cache' })
  .then((r) => (r.ok ? r.json() : null))
  .then((dados) => {
    manifesto = dados;
  })
  .catch(() => {
    manifesto = null;
  })
  .finally(renderizarDownload);

/* ---------------------------------------------------------------------------
   7. Planos: lista da API do sistema (nomes, limites e preços num lugar só)
   --------------------------------------------------------------------------- */
const listaPlanos = document.getElementById('lista-planos');

function cartaoDoPlano(plano, contato) {
  const item = document.createElement('li');
  const destaque = !plano.sob_consulta; // o que dá para contratar pelo site
  item.className = `flex flex-col rounded-3xl border p-7 sm:p-8 ${destaque ? 'border-krono-ocean bg-krono-ocean/[0.03]' : 'border-krono-charcoal/[0.1] bg-white'}`;

  const nome = document.createElement('h3');
  nome.className = 'text-lg font-semibold tracking-tight';
  nome.textContent = plano.nome;

  const preco = document.createElement('p');
  preco.className = 'mt-3 flex items-baseline gap-1.5';
  const valor = document.createElement('span');
  valor.className = 'text-3xl font-semibold tracking-tight text-krono-charcoal';
  if (plano.sob_consulta) {
    valor.textContent = 'Sob consulta';
    preco.append(valor);
  } else {
    valor.textContent = formatarPreco(plano.preco_mensal_centavos);
    const periodo = document.createElement('span');
    periodo.className = 'text-sm text-krono-charcoal/60';
    periodo.textContent = 'por mês';
    preco.append(valor, periodo);
  }

  const limite = document.createElement('p');
  limite.className = 'mt-2 text-sm font-medium text-krono-ocean';
  limite.textContent = textoDoLimite(plano.limite_pessoas);

  const descricao = document.createElement('p');
  descricao.className = 'mt-3 flex-1 text-sm text-krono-charcoal/65 leading-relaxed';
  descricao.textContent = plano.descricao;

  const botao = 'mt-7 inline-flex items-center justify-center px-6 py-3 rounded-full text-sm font-medium transition-colors';
  const link = document.createElement('a');
  if (plano.sob_consulta) {
    link.className = `${botao} border border-krono-charcoal/20 hover:bg-krono-charcoal/[0.04]`;
    link.textContent = 'Fale com a gente';
    const mailto = linkContato(contato, plano.nome);
    if (mailto) link.href = mailto;
    else {
      // Sem e-mail comercial configurado: o botão some e fica só o texto.
      link.hidden = true;
    }
  } else {
    link.className = `${botao} bg-krono-charcoal text-krono-white hover:bg-krono-charcoal/90`;
    link.href = `cadastro.html?plano=${encodeURIComponent(plano.codigo)}`;
    link.textContent = `Começar com o ${plano.nome}`;
  }

  item.append(nome, preco, limite, descricao, link);
  return item;
}

Promise.all([carregarPlanos(), carregarConfig()]).then(([planos, { contato }]) => {
  listaPlanos.replaceChildren();
  if (!planos) {
    const aviso = document.createElement('li');
    aviso.className = 'sm:col-span-2 text-center text-sm text-krono-charcoal/60';
    aviso.textContent = 'Não foi possível carregar os planos agora. Eles aparecem também no cadastro.';
    listaPlanos.append(aviso);
    return;
  }
  planos.forEach((plano) => listaPlanos.append(cartaoDoPlano(plano, contato)));
});

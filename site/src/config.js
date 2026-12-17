// Onde ficam a API e o sistema. No servidor, o Caddy responde /config.json com as variáveis API_URL e APP_URL do
// contêiner; em desenvolvimento, vale o public/config.json (API e sistema locais).

let promessa = null;

// E-mail comercial (plano Empresarial, sob consulta). Só um endereço simples: nada de "?" ou "&" no mailto.
const EMAIL = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

function semBarraNoFim(url) {
  return typeof url === 'string' ? url.trim().replace(/\/+$/, '') : '';
}

// Só https (ou localhost, em teste): um config.json adulterado não manda os dados do cadastro para http aberto.
function urlAceita(url) {
  try {
    const u = new URL(url);
    return u.protocol === 'https:' || ['localhost', '127.0.0.1'].includes(u.hostname);
  } catch {
    return false;
  }
}

export function carregarConfig() {
  promessa ??= fetch('config.json', { cache: 'no-cache' })
    .then((r) => (r.ok ? r.json() : {}))
    .catch(() => ({}))
    .then((c) => {
      const api = semBarraNoFim(c.api);
      const app = semBarraNoFim(c.app);
      const contato = typeof c.contato === 'string' ? c.contato.trim() : '';
      return {
        api: urlAceita(api) ? api : '',
        app: urlAceita(app) ? app : '',
        contato: EMAIL.test(contato) ? contato : '',
      };
    });
  return promessa;
}

/** Planos vêm da API do sistema (app/planos.py): nomes e limites num lugar só. Nulo se a API não responder. */
export async function carregarPlanos() {
  const { api } = await carregarConfig();
  if (!api) return null;
  try {
    const r = await fetch(`${api}/auth/planos`);
    if (!r.ok) return null;
    const planos = await r.json();
    return Array.isArray(planos) ? planos : null;
  } catch {
    return null;
  }
}

export function textoDoLimite(limite) {
  return limite === null || limite === undefined ? 'Pessoas sem limite' : `Até ${limite} pessoas`;
}

const REAIS = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

/** 89990 -> "R$ 899,90". */
export function formatarPreco(centavos) {
  return REAIS.format(centavos / 100);
}

/** Link para falar com o KRONO sobre o plano Empresarial; vazio se o e-mail comercial não foi configurado. */
export function linkContato(contato, plano = 'Empresarial') {
  if (!contato) return '';
  const assunto = encodeURIComponent(`Plano ${plano} do KRONO`);
  const corpo = encodeURIComponent('Olá! Quero conhecer o plano ' + plano + ' do KRONO.\n\nEmpresa:\nQuantas pessoas, mais ou menos:\n');
  return `mailto:${contato}?subject=${assunto}&body=${corpo}`;
}

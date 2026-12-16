// Onde ficam a API e o sistema. No servidor, o Caddy responde /config.json com as variáveis API_URL e APP_URL do
// contêiner; em desenvolvimento, vale o public/config.json (API e sistema locais).

let promessa = null;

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
      return { api: urlAceita(api) ? api : '', app: urlAceita(app) ? app : '' };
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

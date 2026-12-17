import './style.css';
import { carregarConfig, carregarPlanos, formatarPreco, linkContato, textoDoLimite } from './config.js';

document.getElementById('ano').textContent = String(new Date().getFullYear());

const form = document.getElementById('form-cadastro');
const caixaErro = document.getElementById('erro');
const botao = document.getElementById('enviar');
const opcoes = document.getElementById('planos-opcoes');
const campo = (id) => document.getElementById(id);

// O mesmo que o servidor recusa (app/routers/auth.py): avisa antes de enviar.
const PROVEDORES_GRATUITOS = new Set([
  'gmail.com', 'googlemail.com', 'hotmail.com', 'hotmail.com.br', 'outlook.com', 'outlook.com.br', 'live.com',
  'msn.com', 'yahoo.com', 'yahoo.com.br', 'ymail.com', 'icloud.com', 'me.com', 'mac.com', 'aol.com', 'bol.com.br',
  'uol.com.br', 'terra.com.br', 'ig.com.br', 'globo.com', 'globomail.com', 'zipmail.com.br', 'r7.com',
  'protonmail.com', 'proton.me', 'pm.me', 'gmx.com', 'gmx.net', 'yandex.com', 'mail.com', 'tutanota.com', 'zoho.com',
]);

/* ---------- CNPJ ---------- */
const soDigitos = (v) => v.replace(/\D/g, '');

function cnpjValido(valor) {
  const d = soDigitos(valor);
  if (d.length !== 14 || /^(\d)\1+$/.test(d)) return false;
  const digito = (base) => {
    const pesos = base.length === 12 ? [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2] : [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
    const resto = [...base].reduce((soma, n, i) => soma + Number(n) * pesos[i], 0) % 11;
    return resto < 2 ? 0 : 11 - resto;
  };
  const d1 = digito(d.slice(0, 12));
  return d1 === Number(d[12]) && digito(d.slice(0, 13)) === Number(d[13]);
}

campo('cnpj').addEventListener('input', (e) => {
  const d = soDigitos(e.target.value).slice(0, 14);
  const partes = [d.slice(0, 2), d.slice(2, 5), d.slice(5, 8), d.slice(8, 12), d.slice(12, 14)];
  let texto = partes[0];
  if (partes[1]) texto += `.${partes[1]}`;
  if (partes[2]) texto += `.${partes[2]}`;
  if (partes[3]) texto += `/${partes[3]}`;
  if (partes[4]) texto += `-${partes[4]}`;
  e.target.value = texto;
});

/* ---------- Planos (da API) ---------- */
const escolhido = new URLSearchParams(window.location.search).get('plano');

function opcaoDoPlano(plano, marcado) {
  const rotulo = document.createElement('label');
  rotulo.className = 'opcao-plano';
  const radio = document.createElement('input');
  radio.type = 'radio';
  radio.name = 'plano';
  radio.value = plano.codigo;
  radio.required = true;
  radio.className = 'sr-only';
  radio.checked = marcado;
  const texto = document.createElement('span');
  texto.className = 'grid gap-0.5 flex-1';
  const topo = document.createElement('span');
  topo.className = 'flex items-baseline justify-between gap-3';
  const nome = document.createElement('span');
  nome.className = 'text-sm font-semibold';
  nome.textContent = plano.nome;
  const preco = document.createElement('span');
  preco.className = 'text-sm font-semibold';
  preco.textContent = `${formatarPreco(plano.preco_mensal_centavos)} por mês`;
  topo.append(nome, preco);
  const limite = document.createElement('span');
  limite.className = 'text-xs font-medium text-krono-ocean';
  limite.textContent = textoDoLimite(plano.limite_pessoas);
  const descricao = document.createElement('span');
  descricao.className = 'text-xs text-krono-charcoal/60';
  descricao.textContent = plano.descricao;
  texto.append(topo, limite, descricao);
  rotulo.append(radio, texto);
  return rotulo;
}

// Plano sob consulta (Empresarial) não se contrata aqui: vira um convite para falar com o KRONO.
function avisoSobConsulta(plano, contato) {
  const aviso = document.createElement('p');
  aviso.className = 'rounded-2xl border border-dashed border-krono-charcoal/15 p-4 text-xs text-krono-charcoal/65 leading-relaxed';
  const limite = plano.limite_pessoas === null ? 'mais pessoas' : `até ${plano.limite_pessoas} pessoas`;
  aviso.append(`Precisa de ${limite}? O plano ${plano.nome} é montado com a gente. `);
  const mailto = linkContato(contato, plano.nome);
  if (mailto) {
    const link = document.createElement('a');
    link.href = mailto;
    link.className = 'font-medium text-krono-ocean underline underline-offset-2';
    link.textContent = 'Fale com a gente';
    aviso.append(link, '.');
  }
  return aviso;
}

function desenharPlanos(planos, contato) {
  opcoes.replaceChildren();
  const contrataveis = (planos || []).filter((p) => !p.sob_consulta);
  if (!contrataveis.length) {
    const aviso = document.createElement('p');
    aviso.className = 'text-sm text-krono-charcoal/60';
    aviso.textContent = 'Não foi possível carregar os planos agora. Recarregue a página em instantes.';
    opcoes.append(aviso);
    return;
  }
  const temEscolhido = contrataveis.some((p) => p.codigo === escolhido);
  contrataveis.forEach((plano, i) => opcoes.append(opcaoDoPlano(plano, temEscolhido ? plano.codigo === escolhido : i === 0)));
  planos.filter((p) => p.sob_consulta).forEach((plano) => opcoes.append(avisoSobConsulta(plano, contato)));
}

Promise.all([carregarPlanos(), carregarConfig()]).then(([planos, { contato }]) => desenharPlanos(planos, contato));
carregarConfig().then(({ app }) => {
  const link = campo('link-termos');
  if (app) link.href = `${app}/termos`;
  else link.removeAttribute('href');
});

/* ---------- Erros ---------- */
function mostrarErro(texto, idDoCampo) {
  caixaErro.textContent = texto;
  caixaErro.classList.remove('hidden');
  form.querySelectorAll('[aria-invalid]').forEach((el) => el.removeAttribute('aria-invalid'));
  if (idDoCampo && campo(idDoCampo)) {
    campo(idDoCampo).setAttribute('aria-invalid', 'true');
    campo(idDoCampo).focus();
  } else {
    caixaErro.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }
}

function limparErro() {
  caixaErro.classList.add('hidden');
  caixaErro.textContent = '';
  form.querySelectorAll('[aria-invalid]').forEach((el) => el.removeAttribute('aria-invalid'));
}

// Validação do Pydantic vem como lista ({loc: ["body", "cnpj"], msg: "Value error, CNPJ inválido"}).
const CAMPOS_DA_API = { empresa: 'empresa', cnpj: 'cnpj', nome: 'nome', email: 'email', senha: 'senha', aceite_termos: 'aceite' };

function erroDaApi(status, corpo) {
  if (status === 429) return ['Muitas tentativas seguidas. Aguarde alguns minutos e tente de novo.'];
  const detalhe = corpo?.detail;
  if (typeof detalhe === 'string') {
    const alvo = /e-mail/i.test(detalhe) ? 'email' : /senha/i.test(detalhe) ? 'senha' : /CNPJ/.test(detalhe) ? 'cnpj' : null;
    return [detalhe, alvo];
  }
  if (Array.isArray(detalhe) && detalhe.length) {
    const primeiro = detalhe[0];
    const nomeCampo = Array.isArray(primeiro.loc) ? primeiro.loc[primeiro.loc.length - 1] : null;
    const mensagens = {
      email: 'Confira o e-mail.',
      senha: 'A senha precisa ter de 12 a 128 caracteres.',
      empresa: 'Confira o nome da empresa.',
      nome: 'Confira o seu nome.',
      plano: 'Escolha um plano.',
      aceite_termos: 'Para cadastrar, aceite os termos de uso e privacidade.',
    };
    const texto = mensagens[nomeCampo] ?? String(primeiro.msg ?? 'Confira os dados.').replace(/^Value error, /, '');
    return [texto.charAt(0).toUpperCase() + texto.slice(1), CAMPOS_DA_API[nomeCampo]];
  }
  return ['Não foi possível cadastrar agora. Tente de novo em instantes.'];
}

/* ---------- Envio ---------- */
function conferir() {
  const dados = Object.fromEntries(new FormData(form));
  if ((dados.empresa ?? '').trim().length < 2) return ['Informe o nome da empresa.', 'empresa'];
  if (!cnpjValido(dados.cnpj ?? '')) return ['CNPJ inválido. Confira os números.', 'cnpj'];
  if (!dados.plano) return ['Escolha um plano.'];
  if ((dados.nome ?? '').trim().length < 2) return ['Informe o seu nome.', 'nome'];
  const email = (dados.email ?? '').trim().toLowerCase();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return ['Confira o e-mail.', 'email'];
  if (PROVEDORES_GRATUITOS.has(email.split('@')[1])) {
    return ['Use o e-mail da empresa (não vale e-mail pessoal, como Gmail ou Hotmail).', 'email'];
  }
  if ((dados.senha ?? '').length < 12) return ['A senha precisa ter no mínimo 12 caracteres.', 'senha'];
  if (dados.senha !== dados.senha2) return ['As duas senhas não são iguais.', 'senha2'];
  if (!campo('aceite').checked) return ['Para cadastrar, aceite os termos de uso e privacidade.', 'aceite'];
  return null;
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  limparErro();
  const problema = conferir();
  if (problema) {
    mostrarErro(...problema);
    return;
  }
  const { api } = await carregarConfig();
  if (!api) {
    mostrarErro('O cadastro está indisponível no momento. Tente de novo mais tarde.');
    return;
  }
  const dados = Object.fromEntries(new FormData(form));
  const corpo = {
    empresa: dados.empresa.trim(),
    cnpj: soDigitos(dados.cnpj),
    plano: dados.plano,
    nome: dados.nome.trim(),
    email: dados.email.trim(),
    senha: dados.senha,
    aceite_termos: true,
    site: dados.site || null,
  };

  botao.disabled = true;
  botao.textContent = 'Enviando…';
  try {
    const r = await fetch(`${api}/auth/cadastro-empresa`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo),
    });
    const resposta = await r.json().catch(() => null);
    if (r.status === 202) {
      form.classList.add('hidden');
      campo('sucesso-mensagem').textContent = resposta?.mensagem ?? '';
      campo('sucesso').classList.remove('hidden');
      campo('sucesso').focus();
      return;
    }
    mostrarErro(...erroDaApi(r.status, resposta));
  } catch {
    mostrarErro('Não foi possível falar com o KRONO agora. Confira a sua internet e tente de novo.');
  } finally {
    botao.disabled = false;
    botao.textContent = 'Cadastrar empresa';
  }
});

/**
 * Cliente da API.
 *
 * - O access token (JWT de 15 min) fica SÓ em memória: some ao recarregar a página, e nenhum
 *   script injetado consegue lê-lo do localStorage.
 * - O refresh token vive num cookie httpOnly (path=/auth) que o JavaScript não enxerga;
 *   POST /auth/refresh troca ele por um novo access token.
 * - Ao receber 401, tenta renovar UMA vez e repete a requisição.
 */

const API = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000"

export class ApiError extends Error {
  status: number
  detalhes: string[]
  /** Retry-After da resposta (429/503), em segundos, quando o servidor informou. */
  esperarSegundos?: number

  constructor(status: number, mensagem: string, detalhes: string[] = [], esperarSegundos?: number) {
    super(mensagem)
    this.status = status
    this.detalhes = detalhes
    this.esperarSegundos = esperarSegundos
  }
}

let accessToken: string | null = null
let renovacaoEmAndamento: Promise<Renovacao> | null = null
let aoExpirarSessao: (() => void) | null = null

/** Há sessão aberta nesta aba (para enviar algo sem disparar a renovação/o logout). */
export function temSessao(): boolean {
  return accessToken !== null
}

export function definirAoExpirarSessao(callback: () => void) {
  aoExpirarSessao = callback
}

/** "expirada": só um 401 de verdade. "falhou": 429, erro do servidor ou rede — a sessão pode estar viva. */
export type Renovacao = "ok" | "expirada" | "falhou"

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms))

async function tentarRenovar(): Promise<Renovacao> {
  for (let tentativa = 1; tentativa <= 3; tentativa++) {
    let resposta: Response
    try {
      resposta = await fetch(`${API}/auth/refresh`, { method: "POST", credentials: "include" })
    } catch {
      return "falhou"
    }
    if (resposta.ok) {
      accessToken = (await resposta.json()).access_token
      return "ok"
    }
    if (resposta.status === 409) {
      // Outra aba acabou de renovar: o navegador já guardou o cookie novo. Basta repetir.
      await esperar(250 * tentativa)
      continue
    }
    if (resposta.status === 401) {
      accessToken = null
      return "expirada"
    }
    return "falhou"
  }
  return "falhou"
}

/**
 * Uma renovação por vez — nesta aba E entre abas. O back ROTACIONA o refresh token e trata o
 * reuso de um token antigo como roubo (derruba todas as sessões). Duas abas renovando juntas
 * mandariam o mesmo cookie; a trava do navegador (Web Locks) faz a segunda esperar a primeira
 * e já sair com o cookie novo.
 */
export function renovarSessao(): Promise<Renovacao> {
  if (!renovacaoEmAndamento) {
    const travas = typeof navigator !== "undefined" ? navigator.locks : undefined
    const execucao = travas ? travas.request("pmo-renovar-sessao", tentarRenovar) : tentarRenovar()
    renovacaoEmAndamento = execucao.finally(() => {
      renovacaoEmAndamento = null
    })
  }
  return renovacaoEmAndamento
}

interface ErroValidacao {
  loc?: (string | number)[]
  msg?: string
}

function extrairErro(status: number, corpo: unknown): ApiError {
  const detail = (corpo as { detail?: unknown } | null)?.detail

  if (typeof detail === "string") return new ApiError(status, detail)
  if (Array.isArray(detail)) {
    // 422 do Pydantic: [{loc: ["body", "campo"], msg: "..."}]
    const itens = (detail as ErroValidacao[]).map((e) => {
      const campo = (e.loc ?? []).filter((p) => p !== "body" && p !== "query").join(".")
      const msg = String(e.msg ?? "inválido").replace(/^Value error, /, "")
      return campo ? `${campo}: ${msg}` : msg
    })
    return new ApiError(status, "Verifique os dados informados.", itens)
  }
  if (detail && typeof detail === "object") {
    // Importação de planilha: {mensagem, erros: [...]}
    const d = detail as { mensagem?: string; erros?: string[] }
    return new ApiError(status, d.mensagem ?? "Requisição inválida.", d.erros ?? [])
  }

  const padrao: Record<number, string> = {
    401: "Sua sessão expirou. Entre novamente.",
    403: "Você não tem permissão para esta ação.",
    404: "Não encontrado.",
    413: "Arquivo grande demais.",
    429: "Muitas requisições. Aguarde um pouco.",
  }
  return new ApiError(status, padrao[status] ?? "Erro inesperado no servidor. Tente novamente.")
}

export interface Opcoes extends Omit<RequestInit, "body"> {
  json?: unknown
  form?: FormData | URLSearchParams
  /** Não tenta renovar a sessão num 401 (rotas de login/refresh). */
  semRenovar?: boolean
}

async function executar(caminho: string, opcoes: Opcoes = {}, repetida = false): Promise<Response> {
  const { json, form, semRenovar, headers: headersExtras, ...init } = opcoes
  const headers = new Headers(headersExtras)
  let body: BodyInit | undefined
  if (json !== undefined) {
    headers.set("Content-Type", "application/json")
    body = JSON.stringify(json)
  } else if (form) {
    body = form // o navegador define o Content-Type (multipart ou urlencoded)
  }
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`)

  let resposta: Response
  try {
    resposta = await fetch(`${API}${caminho}`, {
      ...init,
      headers,
      body,
      // O cookie de sessão só é necessário (e só é enviado) nas rotas /auth.
      credentials: caminho.startsWith("/auth/") ? "include" : "same-origin",
    })
  } catch {
    throw new ApiError(0, "Não foi possível conectar à API. Verifique se ela está rodando.")
  }

  if (resposta.status === 401 && !semRenovar && !repetida) {
    const renovacao = await renovarSessao()
    if (renovacao === "ok") return executar(caminho, opcoes, true)
    if (renovacao === "expirada") aoExpirarSessao?.()
    // Falha passageira (limite, servidor, rede): NÃO desloga — a sessão pode continuar válida.
    else throw new ApiError(0, "Não foi possível renovar sua sessão agora. Tente de novo em instantes.")
  }
  if (!resposta.ok) {
    const corpo = await resposta.json().catch(() => null)
    const erro = extrairErro(resposta.status, corpo)
    const espera = Number(resposta.headers.get("Retry-After"))
    if (Number.isFinite(espera) && espera > 0) erro.esperarSegundos = espera
    throw erro
  }
  return resposta
}

/** A espera da nova tentativa automática foi cancelada pela pessoa (ou a tela fechou). */
export class TentativaCancelada extends Error {}

/** Servidor cheio (503: fila de logins lotada) ou limite de logins por IP da rede (429): vale esperar e repetir. */
export function ehSobrecarga(erro: unknown): erro is ApiError {
  return erro instanceof ApiError && (erro.status === 503 || erro.status === 429)
}

export interface OpcoesNovaTentativa {
  /** Avisado antes de cada espera: número da nova tentativa e quantos segundos vai esperar. */
  aoEsperar?: (tentativa: number, segundos: number) => void
  sinal?: AbortSignal
  /** Depois disso desiste e mostra o erro do servidor. */
  limiteMs?: number
  /** Para os testes. */
  agora?: () => number
  sortear?: () => number
}

function pausa(ms: number, sinal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (sinal?.aborted) return reject(new TentativaCancelada())
    const relogio = setTimeout(() => {
      sinal?.removeEventListener("abort", cancelar)
      resolve()
    }, ms)
    function cancelar() {
      clearTimeout(relogio)
      reject(new TentativaCancelada())
    }
    sinal?.addEventListener("abort", cancelar, { once: true })
  })
}

/**
 * Repete a ação sozinha enquanto o servidor estiver cheio (pico de logins), em vez de mostrar erro.
 * Espera o Retry-After (padrão 5 s) mais um sorteio de até 3 s, para quem tentou junto não voltar junto.
 * Erros de verdade (senha errada, sem permissão, etc.) passam direto, na primeira vez.
 */
export async function comNovaTentativa<T>(acao: () => Promise<T>, opcoes: OpcoesNovaTentativa = {}): Promise<T> {
  const { aoEsperar, sinal, limiteMs = 120_000, agora = Date.now, sortear = Math.random } = opcoes
  const inicio = agora()
  for (let tentativa = 1; ; tentativa++) {
    if (sinal?.aborted) throw new TentativaCancelada()
    try {
      return await acao()
    } catch (erro) {
      if (!ehSobrecarga(erro)) throw erro
      const ms = Math.min(erro.esperarSegundos ?? 5, 30) * 1000 + Math.round(sortear() * 3000)
      if (agora() - inicio + ms > limiteMs) throw erro
      aoEsperar?.(tentativa, Math.round(ms / 1000))
      await pausa(ms, sinal)
    }
  }
}

export async function api<T = void>(caminho: string, opcoes?: Opcoes): Promise<T> {
  const resposta = await executar(caminho, opcoes)
  if (resposta.status === 204) return undefined as T
  return (await resposta.json()) as T
}

/** `filename*` (UTF-8, com acentos) tem prioridade sobre o `filename` em ASCII (RFC 6266). */
function nomeDoArquivo(disposicao: string): string | undefined {
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(disposicao)?.[1]
  if (utf8) {
    try {
      return decodeURIComponent(utf8.trim())
    } catch {
      // codificação inválida: cai no nome em ASCII
    }
  }
  return /filename="([^"]+)"/.exec(disposicao)?.[1]
}

/** Baixa um arquivo autenticado (ex.: exportação .xlsx) e dispara o download no navegador. */
export async function baixarArquivo(caminho: string, nomePadrao: string, opcoes?: Opcoes): Promise<void> {
  const resposta = await executar(caminho, opcoes)
  const disposicao = resposta.headers.get("Content-Disposition") ?? ""
  const nome = nomeDoArquivo(disposicao) ?? nomePadrao
  const url = URL.createObjectURL(await resposta.blob())
  const link = Object.assign(document.createElement("a"), { href: url, download: nome })
  document.body.append(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

/** Resultado da 1ª etapa: sessão aberta, ou a senha foi aceita e falta o código do 2FA. */
export type ResultadoLogin = { requer2fa: false } | { requer2fa: true; desafio: string }

export async function entrar(email: string, senha: string): Promise<ResultadoLogin> {
  const form = new URLSearchParams({ username: email, password: senha })
  const resposta = await api<{ access_token?: string; requer_2fa?: boolean; desafio?: string }>("/auth/login", {
    method: "POST",
    form,
    semRenovar: true,
  })
  if (resposta.requer_2fa && resposta.desafio) return { requer2fa: true, desafio: resposta.desafio }
  accessToken = resposta.access_token ?? null
  return { requer2fa: false }
}

export async function entrarComCodigo(desafio: string, codigo: string): Promise<void> {
  const resposta = await api<{ access_token: string }>("/auth/login/2fa", {
    method: "POST",
    json: { desafio, codigo },
    semRenovar: true,
  })
  accessToken = resposta.access_token
}

export async function sair(): Promise<void> {
  try {
    await api("/auth/logout", { method: "POST", semRenovar: true })
  } finally {
    accessToken = null
  }
}

export function esquecerSessaoLocal() {
  accessToken = null
}

/**
 * Idempotency-Key da criação: a MESMA chave enquanto o conteúdo enviado for o mesmo (duplo clique,
 * nova tentativa depois de uma queda de rede, a resposta que se perdeu) e uma chave nova assim que
 * o conteúdo muda. O back devolve o projeto já criado em vez de criar outro.
 */
export function criarGeradorDeChave() {
  let atual: { assinatura: string; chave: string } | null = null
  return {
    para(assinatura: string): string {
      if (!atual || atual.assinatura !== assinatura) atual = { assinatura, chave: crypto.randomUUID() }
      return atual.chave
    },
    renovar() {
      atual = null
    },
  }
}

/** 409 de bloqueio otimista: outra pessoa salvou antes (a tela precisa recarregar os dados). */
export function ehConflitoDeVersao(erro: unknown): boolean {
  return erro instanceof ApiError && erro.status === 409 && /alterado por outra pessoa/i.test(erro.message)
}

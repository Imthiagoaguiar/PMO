import { api } from "@/lib/api"

/**
 * Rastreador de bugs (invisível; descrito nos termos de uso). Quando algo quebra na tela, manda para a central só o
 * CÓDIGO: tipo do erro, mensagem limpa, pilha de chamadas (arquivo:linha:coluna e função), a tela (sem os números),
 * a versão e o navegador. Nunca o que a pessoa digitou nem dados de projeto. A API limpa tudo de novo ao receber.
 * No máximo 1 envio a cada 5 s e cada erro uma vez por aba.
 */
const enviados = new Set<string>()
let ultimo = 0

const VERSAO = (import.meta.env.VITE_VERSAO as string | undefined) ?? "web"

/** Textos entre aspas (de todo tipo), e-mails, tokens, números e endereços viram marcadores (a API faz o mesmo). */
export function limparMensagem(texto: string): string {
  return texto
    .replace(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g, "<email>")
    .replace(/https?:\/\/\S+/g, "<url>")
    .replace(/'[^'\n]{0,500}'|"[^"\n]{0,500}"|`[^`\n]{0,500}`|“[^”\n]{0,500}”|‘[^’\n]{0,500}’|„[^“”\n]{0,500}[“”]|«[^»\n]{0,500}»|‹[^›\n]{0,500}›/g, "<texto>")
    .replace(/\beyJ[\w-]*(?:\.[\w-]+){1,2}/g, "<token>")
    .replace(/\b(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{20,}/g, "<token>")
    .replace(/\d+([.,]\d+)*/g, "<n>")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 300)
}

/** "at Cronograma (https://site/assets/index-ab12.js:10:20)" -> "/assets/index-ab12.js:10:20 em Cronograma". */
export function quadrosDaPilha(pilha: string | undefined): string[] {
  if (!pilha) return []
  const quadros: string[] = []
  for (const linha of pilha.split("\n")) {
    const chrome = /^\s*at (?:(.+?) \()?(.+?):(\d+):(\d+)\)?\s*$/.exec(linha)
    const firefox = /^(.*?)@(.+?):(\d+):(\d+)$/.exec(linha.trim())
    const achado = chrome ?? firefox
    if (!achado) continue
    const [, funcao, arquivo, l, c] = achado
    const caminho = arquivo.replace(/^https?:\/\/[^/]+/, "").replace(/\?.*$/, "")
    quadros.push(`${caminho}:${l}:${c} em ${funcao || "(anônima)"}`)
    if (quadros.length >= 30) break
  }
  return quadros
}

function navegador(): string {
  const ua = navigator.userAgent
  const achado = /(Edg|OPR|Firefox|Chrome|Safari)\/(\d+)/.exec(ua)
  const nome = achado ? { Edg: "Edge", OPR: "Opera" }[achado[1]] ?? achado[1] : "Outro"
  const versao = achado?.[1] === "Safari" ? /Version\/(\d+)/.exec(ua)?.[1] : achado?.[2]
  return `${nome}${versao ? ` ${versao}` : ""}`
}

export function relatarErro(erro: unknown) {
  const e = erro instanceof Error ? erro : new Error(String(erro))
  const mensagem = limparMensagem(e.message || String(erro)) || "(sem mensagem)"
  const pilha = quadrosDaPilha(e.stack)
  const chave = `${e.name}|${mensagem}|${pilha[0] ?? ""}`
  const agora = Date.now()
  if (enviados.has(chave) || agora - ultimo < 5_000) return
  enviados.add(chave)
  ultimo = agora
  api("/rastreador/erros", {
    method: "POST",
    semRenovar: true, // nunca mexe na sessão por causa do rastreador
    json: { tipo: e.name || "Error", mensagem, pilha, rota: window.location.pathname.replace(/\/\d+(?=\/|$)/g, "/:id"),
      versao: VERSAO, navegador: navegador() },
  }).catch(() => {})
}

export function instalarRastreador() {
  window.addEventListener("error", (e) => relatarErro(e.error ?? e.message))
  window.addEventListener("unhandledrejection", (e) => {
    const motivo = e.reason
    // Erros da API (4xx) já são tratados na tela: aqui só o que ninguém esperava.
    if (motivo && typeof motivo === "object" && "status" in motivo) return
    relatarErro(motivo)
  })
}

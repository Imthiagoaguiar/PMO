import { api, temSessao } from "@/lib/api"

/**
 * Erros de tela vão para a central de suporte (com a cidade aproximada de onde vieram). Só a mensagem técnica e
 * o caminho da tela, sem dados do projeto: no máximo 1 a cada 10 s e cada mensagem uma vez por sessão.
 */
const enviadas = new Set<string>()
let ultimo = 0

export function relatarErro(mensagem: string) {
  const texto = mensagem.slice(0, 500).trim()
  const agora = Date.now()
  if (!texto || !temSessao() || enviadas.has(texto) || agora - ultimo < 10_000) return
  enviadas.add(texto)
  ultimo = agora
  // A rota sem a busca (?...) e sem o fragmento: o caminho basta para saber a tela.
  api("/suporte/erros", { method: "POST", json: { mensagem: texto, rota: window.location.pathname.slice(0, 200) } }).catch(() => {})
}

export function instalarRelatorioDeErros() {
  window.addEventListener("error", (e) => relatarErro(`${e.message}${e.filename ? ` (${e.filename.split("/").pop()}:${e.lineno})` : ""}`))
  window.addEventListener("unhandledrejection", (e) => {
    const motivo = e.reason
    // Erros da API (4xx) já são tratados na tela; aqui só o que ninguém esperava.
    if (motivo && typeof motivo === "object" && "status" in motivo) return
    relatarErro(motivo instanceof Error ? `${motivo.name}: ${motivo.message}` : String(motivo))
  })
}

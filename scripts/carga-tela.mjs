// Tempo de carregamento das telas num navegador de verdade (usado pelo scripts/carga.sh).
//   node scripts/carga-tela.mjs <url do front> <e-mail> <senha> <rodadas> "<rótulo>"
// Mede, em cada rodada (navegador limpo, sem cache):
//   - Entrar: do clique em "Entrar" até a lista de projetos aparecer;
//   - Lista de projetos: abrir /projetos já logado (recarrega a página inteira) até a lista aparecer;
//   - Abrir um projeto: do clique no projeto até o título e as tarefas do cronograma aparecerem.
// PW_CHANNEL=chrome usa o Google Chrome instalado.
import { chromium } from "../frontend/node_modules/playwright/index.mjs"

const [url, email, senha, rodadasTexto = "5", rotulo = "medição"] = process.argv.slice(2)
const rodadas = Number(rodadasTexto)
const navegador = await chromium.launch({ channel: process.env.PW_CHANNEL || undefined })
const tempos = { "Entrar (até a lista aparecer)": [], "Lista de projetos": [], "Abrir um projeto (cronograma)": [] }
const [entrar, lista, projeto] = Object.keys(tempos)
const LIMITE = 60_000
let falhas = 0
const porApi = new Map()
const apis = { push: (nome, ms) => { if (ms > 0) (porApi.get(nome) ?? porApi.set(nome, []).get(nome)).push(ms) } }

for (let i = 0; i < rodadas; i++) {
  const contexto = await navegador.newContext({ viewport: { width: 1360, height: 900 } })
  const pagina = await contexto.newPage()
  pagina.setDefaultTimeout(LIMITE)
  // Quanto cada pedido à API levou (para achar o gargalo de cada tela).
  const marco = (o) => process.env.CARGA_LINHA_DO_TEMPO && i === 0 && console.log(`  +${(performance.now() - t0).toFixed(0).padStart(5)}ms ${o}`)
  let t0 = performance.now()
  pagina.on("request", (p) => marco(`-> ${p.method()} ${p.url().replace(url, "")}`))
  pagina.on("framenavigated", (f) => f === pagina.mainFrame() && marco(`navegou ${f.url()}`))
  pagina.on("requestfinished", (pedido) => {
    marco(`<- ${pedido.method()} ${pedido.url().replace(url, "")}`)
    const u = new URL(pedido.url())
    if (u.port !== new URL(url).port) {
      const t = pedido.timing()
      apis.push(`${pedido.method()} ${u.pathname.replace(/\/\d+/g, "/{id}")}`, t.responseEnd)
    }
  })
  const primeiroProjeto = () => pagina.getByRole("link", { name: /^Projeto de carga \d+$/ }).first()
  try {
    await pagina.goto(`${url}/login`)
    await pagina.getByLabel("E-mail").fill(email)
    await pagina.getByLabel("Senha", { exact: true }).fill(senha)
    let t = performance.now()
    t0 = t
    await pagina.getByRole("button", { name: "Entrar" }).click()
    await primeiroProjeto().waitFor()
    marco("LISTA VISÍVEL")
    tempos[entrar].push(performance.now() - t)

    t = performance.now()
    await pagina.goto(`${url}/projetos`)
    await primeiroProjeto().waitFor()
    tempos[lista].push(performance.now() - t)

    const nome = (await primeiroProjeto().textContent()).trim()
    t = performance.now()
    await primeiroProjeto().click()
    await pagina.getByRole("heading", { name: nome }).waitFor()
    await pagina.getByText(/Tarefa \d+ do projeto \d+/).first().waitFor()
    tempos[projeto].push(performance.now() - t)
  } catch (erro) {
    falhas++
    console.error(`rodada ${i + 1}: ${erro.message.split("\n")[0]}`)
    if (process.env.CARGA_SAIDA) await pagina.screenshot({ path: `${process.env.CARGA_SAIDA}/falha-tela-${Date.now()}.png` }).catch(() => {})
  }
  await contexto.close()
}
await navegador.close()

const quantil = (v, q) => v[Math.min(v.length - 1, Math.floor(q * v.length))]
console.log(`\n=== Telas no navegador: ${rotulo} (${rodadas} rodadas${falhas ? `, ${falhas} falharam` : ""}) ===`)
console.log(`${"tela".padEnd(34)}${"mediana".padStart(9)}${"pior".padStart(9)}`)
for (const [tela, v] of Object.entries(tempos)) {
  const o = [...v].sort((a, b) => a - b)
  const fmt = (ms) => (ms === undefined ? "-" : `${(ms / 1000).toFixed(2)}s`)
  console.log(`${tela.padEnd(34)}${fmt(quantil(o, 0.5)).padStart(9)}${fmt(o.at(-1)).padStart(9)}`)
}
console.log("pedidos à API vistos pelo navegador (mediana):")
for (const [nome, v] of [...porApi].sort((a, b) => quantil([...b[1]].sort((x, y) => x - y), 0.5) - quantil([...a[1]].sort((x, y) => x - y), 0.5)).slice(0, 8)) {
  console.log(`  ${nome.padEnd(40)}${(quantil([...v].sort((a, b) => a - b), 0.5) / 1000).toFixed(2)}s  (${v.length}x)`)
}

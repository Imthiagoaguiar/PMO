import { expect, test, type Page } from "@playwright/test"

import { abrirProjeto, entrar, GERENTE, vigiarErros } from "./apoio"

const FOTOS = process.env.E2E_FOTOS // pasta para as capturas de tela (opcional)

async function foto(page: Page, caminho: string) {
  // (sem "networkidle": com o relógio do navegador controlado pelo teste, ele não chega a ficar ocioso)
  await page.waitForTimeout(600) // dados carregados e fim das transições das abas
  await page.screenshot({ path: caminho, fullPage: true })
}

test("tema nas configurações: automático pelo horário local, claro ou escuro fixos", async ({ page }) => {
  const erros = vigiarErros(page)
  const html = page.locator("html")
  // Relógio do navegador às 21:00 (horário local): o automático (padrão) já abre escuro.
  await page.clock.install({ time: new Date("2026-12-10T21:00:00") })
  await entrar(page, GERENTE)
  await expect(html).toHaveClass(/dark/)

  await page.getByRole("button", { name: /Gil Gerente/ }).click()
  await page.getByRole("menuitem", { name: "Configurações" }).click()
  await expect(page.getByRole("heading", { name: "Configurações" })).toBeVisible()
  await expect(page.getByText("Agora: modo escuro (escuro das 18:00 às 06:00, no horário deste computador).")).toBeVisible()
  if (FOTOS) await foto(page, `${FOTOS}/configuracoes.png`)

  // Claro fixo: vale mesmo à noite e depois de recarregar.
  await page.getByRole("radio", { name: /^Claro/ }).check()
  await expect(html).not.toHaveClass(/dark/)
  await page.reload()
  await expect(html).not.toHaveClass(/dark/)
  await expect(page.getByRole("radio", { name: /^Claro/ })).toBeChecked()

  // De volta ao automático, escurecendo só às 21:30: às 21:00 fica claro...
  await page.getByRole("radio", { name: /Automático/ }).check()
  await expect(html).toHaveClass(/dark/)
  await page.getByLabel("Escurece às").fill("21:30")
  await expect(html).not.toHaveClass(/dark/)
  await expect(page.getByText(/escuro das 21:30 às 06:00/)).toBeVisible()
  // ...e escurece sozinho quando o relógio passa das 21:30, sem recarregar.
  await page.clock.fastForward(40 * 60 * 1000)
  await expect(html).toHaveClass(/dark/)

  await abrirProjeto(page)
  if (FOTOS) await foto(page, `${FOTOS}/escuro-cronograma.png`)
  await page.getByRole("tab", { name: "Linha do tempo" }).click()
  await expect(page.getByRole("list", { name: "Mudanças do prazo final" })).toBeVisible()
  if (FOTOS) await foto(page, `${FOTOS}/escuro-linha.png`)

  // Escuro fixo.
  await page.goto("/configuracoes")
  await page.getByRole("radio", { name: /^Escuro/ }).check()
  await expect(page.getByLabel("Escurece às")).toHaveCount(0) // o horário só aparece no automático
  await expect(html).toHaveClass(/dark/)
  expect(erros).toEqual([])
})

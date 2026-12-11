import { expect, test, type Page } from "@playwright/test"

import { abrirProjeto, entrar, GERENTE, vigiarErros } from "./apoio"

const FOTOS = process.env.E2E_FOTOS // pasta para as capturas de tela (opcional)

async function foto(page: Page, caminho: string) {
  await page.waitForLoadState("networkidle")
  await page.waitForTimeout(400) // fim das transições das abas
  await page.screenshot({ path: caminho, fullPage: true })
}

test("modo escuro: troca pelo cabeçalho, fica guardado e segue o computador no modo sistema", async ({ page }) => {
  const erros = vigiarErros(page)
  const html = page.locator("html")
  await entrar(page, GERENTE)
  await expect(html).not.toHaveClass(/dark/) // o navegador do teste está no claro: "sistema" = claro

  await page.getByRole("button", { name: /Trocar tema/ }).click()
  await page.getByRole("menuitemradio", { name: "Escuro" }).click()
  await expect(html).toHaveClass(/dark/)

  // Recarregar não pisca nem volta para o claro (public/tema.js aplica antes de a página aparecer).
  await page.reload()
  await expect(html).toHaveClass(/dark/)
  await abrirProjeto(page)
  if (FOTOS) await foto(page, `${FOTOS}/escuro-cronograma.png`)
  await page.getByRole("tab", { name: "Linha do tempo" }).click()
  if (FOTOS) await foto(page, `${FOTOS}/escuro-linha.png`)
  await page.getByRole("tab", { name: "Orçamento" }).click()
  if (FOTOS) await foto(page, `${FOTOS}/escuro-orcamento.png`)
  await page.goto("/projetos")
  await expect(page.getByRole("link", { name: "Implantação ERP" }).first()).toBeVisible()
  if (FOTOS) await foto(page, `${FOTOS}/escuro-projetos.png`)
  await page.getByRole("button", { name: "Novo projeto" }).click()
  if (FOTOS) await foto(page, `${FOTOS}/escuro-novo-projeto.png`)
  await page.keyboard.press("Escape")

  // Sistema: segue o computador.
  await page.getByRole("button", { name: /Trocar tema/ }).click()
  await page.getByRole("menuitemradio", { name: "Igual ao computador" }).click()
  await expect(html).not.toHaveClass(/dark/)
  await page.emulateMedia({ colorScheme: "dark" })
  await expect(html).toHaveClass(/dark/)
  await page.emulateMedia({ colorScheme: "light" })
  await expect(html).not.toHaveClass(/dark/)
  expect(erros).toEqual([])
})

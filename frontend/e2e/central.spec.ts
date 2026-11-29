import { expect, test } from "@playwright/test"

import { EDITORA, entrar, vigiarErros } from "./apoio"

const FOTOS = process.env.E2E_FOTOS

test("cliente abre chamado e autoriza; o operador atende pela central com o mapa ao vivo", async ({ page }) => {
  const erros = vigiarErros(page)

  // Eva (editora do projeto) abre o chamado já liberando o suporte a VER o projeto por 24 h.
  await entrar(page, EDITORA)
  await page.getByRole("link", { name: "Suporte" }).click()
  await page.getByRole("button", { name: "Abrir chamado" }).first().click()
  await page.getByLabel("Assunto").fill("Erro ao exportar o cronograma")
  await page.getByLabel("O que aconteceu").fill("Clico em Exportar e aparece erro inesperado.")
  await page.getByRole("combobox", { name: "Projeto" }).click()
  await page.getByRole("option", { name: "Implantação ERP" }).click()
  await page.getByText("Autorizo o suporte a ver este projeto por 24 horas").click()
  await page.getByRole("dialog").getByRole("button", { name: "Abrir chamado" }).click()
  await expect(page.getByText(/Liberado para ver \(sem alterar\) até/)).toBeVisible()
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/suporte-cliente.png` })
  await page.keyboard.press("Escape")

  // Operador: a central, separada do app dos clientes.
  await page.context().clearCookies() // sai da sessão da Eva
  await entrar(page, "admin@e2e.com")
  await page.getByRole("link", { name: "Central" }).click()
  await expect(page.getByText("Central OMPY")).toBeVisible()
  await expect(page.getByText("Pessoas online").first()).toBeVisible()
  await expect(page.getByText(/ao vivo ·/)).toBeVisible()
  await expect(page.locator(".leaflet-container")).toBeVisible()
  await expect(page.locator(".leaflet-interactive")).not.toHaveCount(0) // pontos no mapa
  await expect(page.getByText("PC-RECEPCAO", { exact: false }).first()).toBeVisible() // "precisa de atenção"
  if (FOTOS) {
    await page.waitForTimeout(1500) // as imagens do mapa
    await page.screenshot({ path: `${FOTOS}/central-geral.png`, fullPage: true })
  }

  await page.getByRole("tab", { name: /Chamados/ }).click()
  await page.getByRole("button", { name: /Erro ao exportar o cronograma/ }).click()
  await expect(page.getByText(/O cliente liberou a visualização de/)).toBeVisible()
  await page.getByLabel("Responder ao cliente").fill("Achei o problema: corrigido na versão de hoje.")
  await page.getByRole("button", { name: "Enviar" }).click()
  await expect(page.getByText("Achei o problema: corrigido na versão de hoje.")).toBeVisible()
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/central-chamados.png`, fullPage: true })

  await page.getByRole("tab", { name: /Computadores/ }).click()
  await expect(page.getByRole("cell", { name: /DESKTOP-RH/ })).toBeVisible()
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/central-computadores.png`, fullPage: true })

  expect(erros).toEqual([])
})

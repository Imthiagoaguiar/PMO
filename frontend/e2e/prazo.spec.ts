import { expect, test } from "@playwright/test"

import { abrirProjeto, aviso, EDITORA, entrar, GERENTE, vigiarErros } from "./apoio"

test("prazo final: obrigatório ao criar, mudar só com motivo e marcado na linha do tempo", async ({ page }) => {
  const erros = vigiarErros(page)
  await entrar(page, GERENTE)

  // ---------- Criar: sem prazo final o botão não habilita ----------
  await page.getByRole("button", { name: "Novo projeto" }).click()
  await page.getByLabel("Nome do projeto").fill("Projeto com prazo")
  await page.getByLabel("Data de início (opcional)").fill("2026-03-02")
  const criar = page.getByRole("button", { name: "Criar projeto" })
  await expect(criar).toBeDisabled()
  await page.getByLabel("Prazo final").fill("2026-06-30")
  await criar.click()
  await expect(page.getByRole("heading", { name: "Projeto com prazo" })).toBeVisible()
  await expect(page.getByText("Prazo final 30/06/2026")).toBeVisible()

  // ---------- Mudar: exige motivo ----------
  await page.getByRole("button", { name: "Mais ações" }).click()
  await page.getByRole("menuitem", { name: "Mudar prazo final" }).click()
  const dialogo = page.getByRole("dialog", { name: "Mudar prazo final" })
  await dialogo.getByLabel("Novo prazo final").fill("2026-07-31")
  const mudar = dialogo.getByRole("button", { name: "Mudar prazo" })
  await expect(mudar).toBeDisabled()
  await dialogo.getByLabel("Motivo da mudança").fill("Fornecedor atrasou a entrega")
  await mudar.click()
  await expect(aviso(page, "Prazo final agora em 31/07/2026")).toBeVisible()
  await expect(page.getByText("Prazo final 31/07/2026")).toBeVisible()

  // ---------- Linha do tempo: prazo atual, o anterior e o histórico ----------
  await page.getByRole("tab", { name: "Linha do tempo" }).click()
  await expect(page.getByLabel("Prazo final: 31/07/2026")).toBeVisible()
  await expect(page.getByLabel("Prazo anterior: 30/06/2026")).toBeVisible()
  const historico = page.getByRole("list", { name: "Mudanças do prazo final" })
  await expect(historico.getByRole("listitem")).toHaveCount(2)
  await expect(historico).toContainText("Prazo definido: 30/06/2026")
  await expect(historico).toContainText("(+31 dias)")
  await expect(historico).toContainText("Motivo: Fornecedor atrasou a entrega")

  // ---------- Projeto antigo, sem prazo: aviso para definir ----------
  await page.goto("/projetos")
  await page.getByRole("link", { name: "Expansão da Filial" }).first().click()
  await expect(page.getByText("Este projeto ainda não tem prazo final.")).toBeVisible()
  await page.getByRole("button", { name: "Definir prazo final" }).click()
  await expect(page.getByRole("dialog", { name: "Definir prazo final" })).toBeVisible()
  await page.getByRole("button", { name: "Cancelar" }).click()
  await page.getByRole("button", { name: /Gil Gerente/ }).click()
  await page.getByRole("menuitem", { name: "Sair" }).click()

  // ---------- Editora: não muda o prazo ----------
  await entrar(page, EDITORA)
  await abrirProjeto(page)
  await expect(page.getByText("Prazo final 31/12/2027")).toBeVisible()
  await page.getByRole("button", { name: "Mais ações" }).click()
  await expect(page.getByRole("menuitem", { name: "Editar dados" })).toBeVisible()
  await expect(page.getByRole("menuitem", { name: /prazo final/ })).toHaveCount(0)
  expect(erros).toEqual([])
})

import { expect, test } from "@playwright/test"

import { abrirProjeto, aviso, entrar, GERENTE, LEITORA, vigiarErros } from "./apoio"

test("visualizadora vê só o liberado (padrão: cronograma, pilares e linha do tempo) e não encontra nada para alterar", async ({ page }) => {
  const erros = vigiarErros(page)
  await entrar(page, LEITORA)
  await abrirProjeto(page)

  await expect(page.getByText("Termo de Abertura")).toBeVisible()
  await expect(page.getByRole("button", { name: "Editar tarefa" })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Excluir tarefa" })).toHaveCount(0)
  await expect(page.getByRole("button", { name: /Nova tarefa em/ })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Comentários da tarefa" })).toHaveCount(0)
  // Padrão: só cronograma, pilares e linha do tempo (sem a Curva S).
  const abas = page.getByRole("tablist").first().getByRole("tab")
  await expect(abas).toHaveText(["Cronograma", "Pilares", "Linha do tempo"])
  await page.getByRole("tab", { name: "Pilares" }).click()
  await expect(page.getByRole("button", { name: /Editar pilar/ })).toHaveCount(0)
  await page.getByRole("tab", { name: "Linha do tempo" }).click()
  await expect(page.getByRole("tab", { name: "Curva S" })).toHaveCount(0)
  await page.getByRole("button", { name: /Lia Leitora/ }).click()
  await page.getByRole("menuitem", { name: "Sair" }).click()

  // O gerente libera Comentários e Orçamento para os visualizadores.
  await entrar(page, GERENTE)
  await abrirProjeto(page)
  await page.getByRole("tab", { name: "Membros e histórico" }).click()
  await page.getByRole("checkbox", { name: /Comentários/ }).check()
  await page.getByRole("checkbox", { name: /^Orçamento/ }).check()
  await page.getByRole("button", { name: "Salvar" }).click()
  await expect(aviso(page, "os visualizadores passam a ver")).toBeVisible()
  await page.getByRole("button", { name: /Gil Gerente/ }).click()
  await page.getByRole("menuitem", { name: "Sair" }).click()

  // Agora a visualizadora comenta e vê o orçamento.
  await entrar(page, LEITORA)
  await abrirProjeto(page)
  await expect(page.getByRole("tab", { name: "Orçamento" })).toBeVisible()
  await page.getByRole("tab", { name: "Comentários" }).click()
  await page.getByRole("textbox", { name: "Novo comentário" }).fill("Visto pela Lia.")
  await page.getByRole("button", { name: "Comentar" }).click()
  await expect(page.getByText("Visto pela Lia.")).toBeVisible()
  await expect(aviso(page, /erro/i)).toHaveCount(0)
  expect(erros).toEqual([])
})

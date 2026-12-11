import { expect, test } from "@playwright/test"

import { aviso, entrar, GERENTE, vigiarErros } from "./apoio"

test("nova tarefa que depende de outra começa no dia útil seguinte ao término dela", async ({ page }) => {
  const erros = vigiarErros(page)
  await entrar(page, GERENTE)
  // Projeto próprio: as datas daqui não mexem na linha do tempo dos projetos que outros testes conferem.
  await page.getByRole("button", { name: "Novo projeto" }).click()
  await page.getByLabel("Nome do projeto").fill("Projeto com dependências")
  await page.getByLabel("Prazo final").fill("2026-12-31")
  await page.getByRole("button", { name: "Criar projeto" }).click()
  await expect(page.getByRole("heading", { name: "Projeto com dependências" })).toBeVisible()

  // A: termina numa sexta (06/03/2026).
  await page.getByRole("button", { name: "Nova tarefa em Iniciação" }).click()
  await page.getByLabel("Descrição").fill("Levantar requisitos")
  await page.getByLabel("Início").fill("2026-03-02")
  await page.getByLabel("Término").fill("2026-03-06")
  await page.getByRole("button", { name: "Salvar" }).click()
  await expect(aviso(page, "Tarefa criada")).toBeVisible()

  // B: depende de A, 3 dias úteis, sem informar o início.
  await page.getByRole("button", { name: "Nova tarefa em Planejamento" }).click()
  await page.getByLabel("Descrição").fill("Configurar o ERP")
  await page.getByRole("combobox", { name: "Depende de" }).click()
  await page.getByRole("option", { name: /Levantar requisitos/ }).click()
  await expect(page.getByRole("status").filter({ hasText: "o início vai para o dia útil seguinte a 06/03/2026" })).toBeVisible()
  await page.getByRole("button", { name: "Calcular o término por dias úteis" }).click()
  await page.getByLabel("Duração (dias úteis)").fill("3")
  await page.getByRole("button", { name: "Salvar" }).click()
  await expect(aviso(page, "Começa em 09/03/2026, depois de “Levantar requisitos”.")).toBeVisible()

  const linha = page.getByRole("row", { name: /^Configurar o ERP/ })
  await expect(linha).toContainText("09/03/2026")
  await expect(linha).toContainText("11/03/2026")
  // A dependência já aparece na tarefa.
  await linha.getByRole("button", { name: "Editar tarefa" }).click()
  await expect(page.getByRole("region", { name: "Dependências" })).toContainText("Só começa depois de “Levantar requisitos”")
  expect(erros).toEqual([])
})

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
  await expect(page.getByText("Central KRONO")).toBeVisible()
  await expect(page.getByText("Pessoas online").first()).toBeVisible()
  await expect(page.getByText(/ao vivo ·/)).toBeVisible()
  await expect(page.locator(".leaflet-container")).toBeVisible()
  await expect(page.locator(".leaflet-interactive")).not.toHaveCount(0) // pontos no mapa
  await expect(page.getByText("KeyError: GET /projetos/{projeto_id}/exportar").first()).toBeVisible() // bugs recentes
  if (FOTOS) {
    await page.waitForTimeout(1500) // as imagens do mapa
    await page.screenshot({ path: `${FOTOS}/central-geral.png`, fullPage: true })
  }

  // Chamado da Eva: o agente do SAC já fez a triagem (sem Groq no E2E: regras simples).
  await page.getByRole("tab", { name: /Chamados/ }).click()
  await page.getByRole("button", { name: /Erro ao exportar o cronograma/ }).click()
  await expect(page.getByText("Triagem do agente do SAC")).toBeVisible()
  await expect(page.getByText(/Feita por regras simples/)).toBeVisible()
  await expect(page.getByText(/O cliente liberou a visualização de/)).toBeVisible()
  await page.getByRole("button", { name: "Usar o rascunho" }).click()
  await expect(page.getByLabel("Responder ao cliente")).toHaveValue(/Recebemos o seu chamado/)
  await page.getByLabel("Responder ao cliente").fill("Achei o problema: corrigido na versão de hoje.")
  await page.getByRole("button", { name: "Enviar" }).click()
  await expect(page.getByText("Achei o problema: corrigido na versão de hoje.")).toBeVisible()
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/central-chamados.png`, fullPage: true })

  // Mensagem do SAC colada: o agente reconhece a empresa pelo e-mail e monta o chamado.
  await page.getByRole("button", { name: "Ler mensagem do SAC" }).click()
  await page.getByRole("textbox", { name: "Mensagem" }).fill("Ligação da editora@e2e.com: o sistema está muito lento para abrir o cronograma.")
  await page.getByRole("button", { name: "Ler", exact: true }).click()
  await expect(page.getByRole("dialog").getByText("Conferir o chamado")).toBeVisible()
  await expect(page.getByRole("combobox", { name: "Empresa" })).toContainText("Empresa E2E")
  await page.getByRole("button", { name: "Criar chamado" }).click()
  await expect(page.getByRole("heading", { name: /muito lento/ })).toBeVisible()
  await expect(page.getByText("Caixa do SAC: e-mails sem empresa reconhecida")).toBeVisible()

  // Bugs do rastreador: só código.
  await page.getByRole("tab", { name: /Bugs/ }).click()
  await page.getByRole("button", { name: /KeyError: GET/ }).click()
  await expect(page.getByText("Pilha de chamadas (só código)")).toBeVisible()
  await expect(page.getByText(/app\/services.py:612 em exportar_planilha/).first()).toBeVisible()
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/central-bugs.png`, fullPage: true })
  await page.getByRole("button", { name: "Analisar com a Mente" }).click()
  await expect(page.getByText("A mente pensante (Claude) ainda não está ligada")).toBeVisible() // sem chave no E2E
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/central-mente.png` })

  expect(erros).toEqual([])
})

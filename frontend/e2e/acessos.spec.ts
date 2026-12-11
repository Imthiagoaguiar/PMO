import { expect, test } from "@playwright/test"

import { aviso, entrar, SENHA, vigiarErros } from "./apoio"

const FOTOS = process.env.E2E_FOTOS

test("cadastro com CNPJ fica pendente, o TI/RH aprova na área e a pessoa entra", async ({ page }) => {
  const erros = vigiarErros(page)

  // Pedido de conta: CNPJ da empresa + e-mail do domínio.
  await page.goto("/login")
  await page.getByRole("link", { name: "Criar conta" }).click()
  await page.getByLabel("CNPJ da empresa").fill("11222333000181")
  await expect(page.getByLabel("CNPJ da empresa")).toHaveValue("11.222.333/0001-81")
  await page.getByLabel("Seu nome").fill("Nina Nova")
  await page.getByLabel("E-mail da empresa").fill("nina@gmail.com")
  await page.getByLabel("Senha", { exact: true }).fill(SENHA)
  await page.getByLabel("Confirme a senha").fill(SENHA)
  await page.getByRole("button", { name: "Pedir acesso" }).click()
  await expect(page.getByRole("alert")).toContainText("@e2e.com")
  await page.getByLabel("E-mail da empresa").fill("nina@e2e.com")
  await page.getByRole("button", { name: "Pedir acesso" }).click()
  await expect(page.getByText("Pedido enviado", { exact: true })).toBeVisible()
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/cadastro.png` })

  // Pendente: ainda não entra.
  await page.goto("/login")
  await page.getByLabel("E-mail").fill("nina@e2e.com")
  await page.getByLabel("Senha", { exact: true }).fill(SENHA)
  await page.getByRole("button", { name: "Entrar" }).click()
  await expect(page.getByText("aguarda a aprovação do TI/RH")).toBeVisible()

  // TI/RH: cai direto no portal de acessos (sem projetos no menu) e aprova como PMO na área.
  await page.goto("/login")
  await page.getByLabel("E-mail").fill("rh@e2e.com")
  await page.getByLabel("Senha", { exact: true }).fill(SENHA)
  await page.getByRole("button", { name: "Entrar" }).click()
  await expect(page).toHaveURL(/\/acessos/)
  await expect(page.getByRole("link", { name: "Projetos" })).toHaveCount(0)
  await expect(page.getByText("Nina Nova")).toBeVisible()
  await page.getByRole("combobox", { name: "Cargo" }).click()
  await page.getByRole("option", { name: "PMO" }).click()
  await page.getByRole("checkbox", { name: "PMO de Teste" }).check()
  if (FOTOS) await page.screenshot({ path: `${FOTOS}/acessos.png`, fullPage: true })
  await page.getByRole("button", { name: "Aprovar" }).click()
  await expect(aviso(page, "Nina Nova aprovado")).toBeVisible()
  await page.getByRole("tab", { name: "Pessoas" }).click()
  await expect(page.getByRole("row", { name: /Nina Nova/ })).toContainText("PMO de Teste")
  await page.locator("header").getByRole("button", { name: /Rita RH/ }).click()
  await page.getByRole("menuitem", { name: "Sair" }).click()

  // Aprovada: entra e cria um projeto (que nasce na área dela).
  await entrar(page, "nina@e2e.com")
  await page.getByRole("button", { name: "Novo projeto" }).click()
  await expect(page.getByText("Área do projeto: PMO de Teste")).toBeVisible()
  await page.getByLabel("Nome do projeto").fill("Projeto da Nina")
  await page.getByLabel("Prazo final").fill("2027-12-31")
  await page.getByRole("button", { name: "Criar projeto" }).click()
  await expect(page.getByRole("heading", { name: "Projeto da Nina" })).toBeVisible()
  await expect(page.getByText("Área PMO de Teste")).toBeVisible()
  expect(erros).toEqual([])
})

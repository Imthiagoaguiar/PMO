import { expect, test } from "@playwright/test"

import { GERENTE, SENHA, vigiarErros } from "./apoio"

const CHEIO = { detail: "O sistema está com muitos acessos agora. Tente de novo em alguns segundos." }

test("pico de logins: a tela espera e entra sozinha, sem erro e sem clicar de novo", async ({ page }) => {
  const erros = vigiarErros(page)
  let recusas = 2
  // As duas primeiras tentativas encontram o servidor cheio (503 com Retry-After: 1); a terceira vai de verdade.
  await page.route("**/auth/login", async (rota) => {
    if (recusas-- > 0) {
      await rota.fulfill({ status: 503, contentType: "application/json", headers: { "Retry-After": "1" }, body: JSON.stringify(CHEIO) })
    } else {
      await rota.continue()
    }
  })
  await page.goto("/login")
  await page.getByLabel("E-mail").fill(GERENTE)
  await page.getByLabel("Senha", { exact: true }).fill(SENHA)
  await page.getByRole("button", { name: "Entrar" }).click()

  const aguardando = page.getByRole("status").filter({ hasText: "Muita gente entrando agora" })
  await expect(aguardando).toBeVisible()
  await expect(page.getByRole("alert")).toHaveCount(0) // nada de erro vermelho
  await page.waitForURL(/\/projetos/, { timeout: 20_000 })
  await expect(page.getByRole("heading", { name: "Projetos" })).toBeVisible()
  expect(recusas).toBe(-1) // tentou 3 vezes
  expect(erros.filter((e) => !e.includes("503"))).toEqual([])
})

test("pico de logins: Cancelar para de tentar e deixa a pessoa no login", async ({ page }) => {
  let tentativas = 0
  await page.route("**/auth/login", async (rota) => {
    tentativas++
    await rota.fulfill({ status: 503, contentType: "application/json", headers: { "Retry-After": "30" }, body: JSON.stringify(CHEIO) })
  })
  await page.goto("/login")
  await page.getByLabel("E-mail").fill(GERENTE)
  await page.getByLabel("Senha", { exact: true }).fill(SENHA)
  await page.getByRole("button", { name: "Entrar" }).click()
  await page.getByRole("status").getByRole("button", { name: "Cancelar" }).click()

  await expect(page.getByRole("status").filter({ hasText: "Muita gente entrando agora" })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Entrar" })).toBeEnabled()
  await expect(page.getByRole("alert")).toHaveCount(0)
  await page.waitForTimeout(1_500)
  expect(tentativas).toBe(1) // não tentou mais depois do Cancelar
})

test("senha errada continua mostrando o erro na hora (não fica tentando)", async ({ page }) => {
  await page.goto("/login")
  await page.getByLabel("E-mail").fill(GERENTE)
  await page.getByLabel("Senha", { exact: true }).fill("senha-errada-123")
  await page.getByRole("button", { name: "Entrar" }).click()
  await expect(page.getByRole("alert")).toContainText("E-mail ou senha inválidos")
  await expect(page.getByRole("status").filter({ hasText: "Muita gente entrando agora" })).toHaveCount(0)
})

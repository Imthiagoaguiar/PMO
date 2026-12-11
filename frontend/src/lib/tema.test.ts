import { afterEach, describe, expect, it } from "vitest"

import { lerTema, mudarTema, temaEfetivo } from "@/lib/tema"

describe("tema", () => {
  afterEach(() => mudarTema("sistema"))

  it("guarda a escolha e aplica a classe dark", () => {
    mudarTema("escuro")
    expect(lerTema()).toBe("escuro")
    expect(document.documentElement.classList.contains("dark")).toBe(true)
    mudarTema("claro")
    expect(document.documentElement.classList.contains("dark")).toBe(false)
  })

  it("sistema segue o computador e não fica salvo", () => {
    mudarTema("sistema")
    expect(localStorage.getItem("ompy.tema")).toBeNull()
    expect(temaEfetivo("sistema", true)).toBe("escuro")
    expect(temaEfetivo("sistema", false)).toBe("claro")
    expect(temaEfetivo("claro", true)).toBe("claro")
  })

  it("valor estranho no armazenamento vira sistema", () => {
    localStorage.setItem("ompy.tema", "roxo")
    expect(lerTema()).toBe("sistema")
  })
})

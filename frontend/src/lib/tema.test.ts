import { afterEach, describe, expect, it } from "vitest"

import { escuroPeloHorario, HORARIO_PADRAO, lerHorario, lerTema, mudarHorario, mudarTema, temaEfetivo } from "@/lib/tema"

const as = (hora: string) => new Date(`2026-12-10T${hora}:00`) // horário local

describe("tema", () => {
  afterEach(() => {
    mudarTema("automatico")
    mudarHorario(HORARIO_PADRAO)
  })

  it("claro e escuro fixos ficam guardados e aplicam a classe dark", () => {
    mudarTema("escuro")
    expect(lerTema()).toBe("escuro")
    expect(document.documentElement.classList.contains("dark")).toBe(true)
    mudarTema("claro")
    expect(document.documentElement.classList.contains("dark")).toBe(false)
  })

  it("automático é o padrão e não fica salvo", () => {
    mudarTema("automatico")
    expect(localStorage.getItem("metvo.aparencia")).toBeNull()
    expect(lerTema()).toBe("automatico")
    localStorage.setItem("metvo.aparencia", "roxo")
    expect(lerTema()).toBe("automatico")
  })

  it("automático segue o horário local: escuro das 18:00 às 06:00", () => {
    expect(temaEfetivo("automatico", as("12:00"))).toBe("claro")
    expect(temaEfetivo("automatico", as("17:59"))).toBe("claro")
    expect(temaEfetivo("automatico", as("18:00"))).toBe("escuro")
    expect(temaEfetivo("automatico", as("23:30"))).toBe("escuro")
    expect(temaEfetivo("automatico", as("03:00"))).toBe("escuro")
    expect(temaEfetivo("automatico", as("06:00"))).toBe("claro")
    expect(temaEfetivo("claro", as("23:00"))).toBe("claro")
    expect(temaEfetivo("escuro", as("12:00"))).toBe("escuro")
  })

  it("horário personalizado, inclusive sem virar a meia-noite", () => {
    expect(mudarHorario({ escurece: "19:30", clareia: "07:15" })).toBe(true)
    expect(lerHorario()).toEqual({ escurece: "19:30", clareia: "07:15" })
    expect(temaEfetivo("automatico", as("19:29"))).toBe("claro")
    expect(temaEfetivo("automatico", as("07:14"))).toBe("escuro")
    // Escuro durante a tarde (quem prefere assim): 13:00 às 17:00.
    expect(escuroPeloHorario(as("14:00"), { escurece: "13:00", clareia: "17:00" })).toBe(true)
    expect(escuroPeloHorario(as("18:00"), { escurece: "13:00", clareia: "17:00" })).toBe(false)
  })

  it("recusa horário inválido ou igual nas duas pontas", () => {
    expect(mudarHorario({ escurece: "18:00", clareia: "18:00" })).toBe(false)
    expect(mudarHorario({ escurece: "25:00", clareia: "06:00" })).toBe(false)
    localStorage.setItem("metvo.aparencia.horario", "lixo")
    expect(lerHorario()).toEqual(HORARIO_PADRAO)
  })

  it("a escolha da versão anterior não prende a tela no claro", async () => {
    localStorage.setItem("ompy.tema", "claro") // o botão antigo do topo
    const { vi } = await import("vitest")
    vi.resetModules()
    const tema = await import("@/lib/tema")
    expect(localStorage.getItem("ompy.tema")).toBeNull()
    expect(tema.lerTema()).toBe("automatico")
  })

  it("a escolha guardada quando o produto se chamava OMPY continua valendo", async () => {
    localStorage.setItem("ompy.aparencia", "escuro")
    localStorage.setItem("ompy.aparencia.horario", "19:00-07:00")
    const { vi } = await import("vitest")
    vi.resetModules()
    const tema = await import("@/lib/tema")
    expect(tema.lerTema()).toBe("escuro")
    expect(tema.lerHorario()).toEqual({ escurece: "19:00", clareia: "07:00" })
    expect(localStorage.getItem("ompy.aparencia")).toBeNull()
    expect(localStorage.getItem("ompy.aparencia.horario")).toBeNull()
  })

  it("a escolha guardada quando o produto se chamava KRONO continua valendo", async () => {
    localStorage.clear()
    localStorage.setItem("krono.aparencia", "claro")
    localStorage.setItem("krono.aparencia.horario", "20:00-05:00")
    const { vi } = await import("vitest")
    vi.resetModules()
    const tema = await import("@/lib/tema")
    expect(tema.lerTema()).toBe("claro")
    expect(tema.lerHorario()).toEqual({ escurece: "20:00", clareia: "05:00" })
    expect(localStorage.getItem("krono.aparencia")).toBeNull()
  })
})

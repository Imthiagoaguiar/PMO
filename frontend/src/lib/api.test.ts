import { afterEach, describe, expect, it, vi } from "vitest"

import { ApiError, TentativaCancelada, comNovaTentativa, criarGeradorDeChave, ehConflitoDeVersao } from "./api"

describe("criarGeradorDeChave (Idempotency-Key)", () => {
  it("mesmo conteúdo = mesma chave (duplo clique não duplica o projeto)", () => {
    const chaves = criarGeradorDeChave()
    expect(chaves.para('{"nome":"ERP"}')).toBe(chaves.para('{"nome":"ERP"}'))
  })
  it("conteúdo diferente = chave nova", () => {
    const chaves = criarGeradorDeChave()
    expect(chaves.para('{"nome":"ERP"}')).not.toBe(chaves.para('{"nome":"CRM"}'))
  })
  it("renovar gera chave nova até para o mesmo conteúdo (depois de criar com sucesso)", () => {
    const chaves = criarGeradorDeChave()
    const primeira = chaves.para("x")
    chaves.renovar()
    expect(chaves.para("x")).not.toBe(primeira)
  })
})

describe("ehConflitoDeVersao", () => {
  it("reconhece o 409 do bloqueio otimista", () => {
    const erro = new ApiError(409, "Este item foi alterado por outra pessoa enquanto você editava.")
    expect(ehConflitoDeVersao(erro)).toBe(true)
  })
  it("não confunde com outros 409 nem com outros erros", () => {
    expect(ehConflitoDeVersao(new ApiError(409, "Usuário já é membro do projeto."))).toBe(false)
    expect(ehConflitoDeVersao(new ApiError(422, "alterado por outra pessoa"))).toBe(false)
    expect(ehConflitoDeVersao(new Error("alterado por outra pessoa"))).toBe(false)
  })
})

describe("comNovaTentativa (pico de logins)", () => {
  afterEach(() => vi.useRealTimers())

  /** Falha `vezes` com o erro dado e depois dá certo. */
  function acaoQueFalha(vezes: number, erro: ApiError) {
    let chamadas = 0
    const acao = vi.fn(async () => {
      chamadas++
      if (chamadas <= vezes) throw erro
      return "entrou"
    })
    return acao
  }

  it("servidor cheio (503): espera e tenta de novo sozinha, sem mostrar erro", async () => {
    vi.useFakeTimers()
    const acao = acaoQueFalha(2, new ApiError(503, "O sistema está com muitos acessos agora.", [], 5))
    const esperas: number[] = []
    const resultado = comNovaTentativa(acao, { sortear: () => 0, aoEsperar: (_, s) => esperas.push(s) })
    await vi.advanceTimersByTimeAsync(10_000)
    await expect(resultado).resolves.toBe("entrou")
    expect(acao).toHaveBeenCalledTimes(3)
    expect(esperas).toEqual([5, 5])
  })

  it("limite de logins da rede (429) também espera o Retry-After", async () => {
    vi.useFakeTimers()
    const acao = acaoQueFalha(1, new ApiError(429, "Muitas requisições.", [], 12))
    const resultado = comNovaTentativa(acao, { sortear: () => 0 })
    await vi.advanceTimersByTimeAsync(11_999)
    expect(acao).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    await expect(resultado).resolves.toBe("entrou")
  })

  it("senha errada passa direto, na primeira vez", async () => {
    const erro = new ApiError(401, "E-mail ou senha inválidos.")
    const acao = acaoQueFalha(5, erro)
    await expect(comNovaTentativa(acao)).rejects.toBe(erro)
    expect(acao).toHaveBeenCalledTimes(1)
  })

  it("desiste depois do limite e mostra o erro do servidor", async () => {
    vi.useFakeTimers()
    const erro = new ApiError(503, "O sistema está com muitos acessos agora.")
    const acao = acaoQueFalha(100, erro)
    const resultado = comNovaTentativa(acao, { limiteMs: 12_000, sortear: () => 0 })
    const conferido = expect(resultado).rejects.toBe(erro)
    await vi.advanceTimersByTimeAsync(20_000)
    await conferido
    expect(acao).toHaveBeenCalledTimes(3) // 0 s, 5 s, 10 s; a próxima passaria de 12 s
  })

  it("Cancelar interrompe a espera", async () => {
    vi.useFakeTimers()
    const controle = new AbortController()
    const acao = acaoQueFalha(100, new ApiError(503, "cheio"))
    const resultado = comNovaTentativa(acao, { sinal: controle.signal, sortear: () => 0 })
    const conferido = expect(resultado).rejects.toBeInstanceOf(TentativaCancelada)
    await vi.advanceTimersByTimeAsync(1_000)
    controle.abort()
    await conferido
    expect(acao).toHaveBeenCalledTimes(1)
  })

  it("quem tentou junto não volta junto (sorteio de até 3 s)", async () => {
    vi.useFakeTimers()
    const esperas: number[] = []
    const acao = acaoQueFalha(1, new ApiError(503, "cheio"))
    const resultado = comNovaTentativa(acao, { sortear: () => 1, aoEsperar: (_, s) => esperas.push(s) })
    await vi.advanceTimersByTimeAsync(8_000)
    await expect(resultado).resolves.toBe("entrou")
    expect(esperas).toEqual([8])
  })
})

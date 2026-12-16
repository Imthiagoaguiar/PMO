import { describe, expect, it } from "vitest"

import { limparMensagem, quadrosDaPilha } from "@/lib/rastreador"

describe("rastreador de bugs", () => {
  it("limpa a mensagem: nada do que a pessoa digitou vai junto", () => {
    const limpa = limparMensagem(`Cannot read "Contrato da Maria" of undefined (maria@empresa.com.br) id 12345 em https://x.com/a?b=1`)
    expect(limpa).toBe("Cannot read <texto> of undefined (<email>) id <n> em <url>")
  })

  it("aspas tipográficas e tokens também somem", () => {
    const limpa = limparMensagem("nome ‘João da Silva’ «Projeto Sigiloso» token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI0MiJ9.abc chave sk_live_51HxYzAbCdEfGh12345")
    expect(limpa).toBe("nome <texto> <texto> token <token> chave <token>")
    expect(limparMensagem("useMutationObserverCallback is not a function")).toBe("useMutationObserverCallback is not a function")
  })

  it("pilha do Chrome e do Firefox viram arquivo:linha:coluna em função, sem o domínio", () => {
    const chrome = "TypeError: x\n    at Cronograma (https://krono.com.br/assets/index-Ab12.js?v=3:10:20)\n    at https://krono.com.br/assets/vendor.js:1:2"
    expect(quadrosDaPilha(chrome)).toEqual(["/assets/index-Ab12.js:10:20 em Cronograma", "/assets/vendor.js:1:2 em (anônima)"])
    expect(quadrosDaPilha("render@https://krono.com.br/assets/index.js:5:7")).toEqual(["/assets/index.js:5:7 em render"])
    expect(quadrosDaPilha(undefined)).toEqual([])
  })
})

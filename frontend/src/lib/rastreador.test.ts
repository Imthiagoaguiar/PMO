import { describe, expect, it } from "vitest"

import { limparMensagem, quadrosDaPilha } from "@/lib/rastreador"

describe("rastreador de bugs", () => {
  it("limpa a mensagem: nada do que a pessoa digitou vai junto", () => {
    const limpa = limparMensagem(`Cannot read "Contrato da Maria" of undefined (maria@empresa.com.br) id 12345 em https://x.com/a?b=1`)
    expect(limpa).toBe("Cannot read <texto> of undefined (<email>) id <n> em <url>")
  })

  it("pilha do Chrome e do Firefox viram arquivo:linha:coluna em função, sem o domínio", () => {
    const chrome = "TypeError: x\n    at Cronograma (https://ompy.com.br/assets/index-Ab12.js?v=3:10:20)\n    at https://ompy.com.br/assets/vendor.js:1:2"
    expect(quadrosDaPilha(chrome)).toEqual(["/assets/index-Ab12.js:10:20 em Cronograma", "/assets/vendor.js:1:2 em (anônima)"])
    expect(quadrosDaPilha("render@https://ompy.com.br/assets/index.js:5:7")).toEqual(["/assets/index.js:5:7 em render"])
    expect(quadrosDaPilha(undefined)).toEqual([])
  })
})

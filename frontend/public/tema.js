// Aplica o tema (claro/escuro) antes de a página aparecer, sem piscar. Arquivo à parte (e não um <script> no
// HTML) porque a política de segurança do site só aceita scripts do próprio domínio. Mesma regra de
// src/lib/tema.ts: "claro" ou "escuro" fixos; sem escolha, automático pelo horário local (padrão: escuro das
// 18:00 às 06:00).
;(function () {
  try {
    localStorage.removeItem("ompy.tema") // escolha da versão anterior: descartada (ver src/lib/tema.ts)
    // O produto já se chamou OMPY e KRONO: a escolha guardada com um nome antigo passa para as chaves novas.
    ;["aparencia", "aparencia.horario"].forEach(function (nome) {
      ;["krono.", "ompy."].forEach(function (prefixo) {
        var antiga = localStorage.getItem(prefixo + nome)
        if (antiga !== null && localStorage.getItem("metvo." + nome) === null) localStorage.setItem("metvo." + nome, antiga)
        localStorage.removeItem(prefixo + nome)
      })
    })
    var tema = localStorage.getItem("metvo.aparencia")
    var escuro = tema === "escuro"
    if (tema !== "claro" && tema !== "escuro") {
      var horas = /^(\d\d):(\d\d)-(\d\d):(\d\d)$/.exec(localStorage.getItem("metvo.aparencia.horario") || "") || [0, 18, 0, 6, 0]
      var e = Number(horas[1]) * 60 + Number(horas[2])
      var c = Number(horas[3]) * 60 + Number(horas[4])
      var agora = new Date()
      var m = agora.getHours() * 60 + agora.getMinutes()
      escuro = e > c ? m >= e || m < c : m >= e && m < c
    }
    document.documentElement.classList.toggle("dark", escuro)
  } catch {
    /* sem localStorage: fica o claro */
  }
})()

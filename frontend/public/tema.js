// Aplica o tema (claro/escuro) antes de a página aparecer, sem piscar. Arquivo à parte (e não um <script> no
// HTML) porque a política de segurança do site só aceita scripts do próprio domínio. Mesma regra de
// src/lib/tema.ts: "claro" ou "escuro" fixos; sem escolha, automático pelo horário local (padrão: escuro das
// 18:00 às 06:00).
;(function () {
  try {
    localStorage.removeItem("ompy.tema") // escolha da versão anterior: descartada (ver src/lib/tema.ts)
    // O produto se chamava OMPY: a escolha guardada com o nome antigo passa para as chaves novas.
    ;["aparencia", "aparencia.horario"].forEach(function (nome) {
      var antiga = localStorage.getItem("ompy." + nome)
      if (antiga !== null && localStorage.getItem("krono." + nome) === null) localStorage.setItem("krono." + nome, antiga)
      localStorage.removeItem("ompy." + nome)
    })
    var tema = localStorage.getItem("krono.aparencia")
    var escuro = tema === "escuro"
    if (tema !== "claro" && tema !== "escuro") {
      var horas = /^(\d\d):(\d\d)-(\d\d):(\d\d)$/.exec(localStorage.getItem("krono.aparencia.horario") || "") || [0, 18, 0, 6, 0]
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

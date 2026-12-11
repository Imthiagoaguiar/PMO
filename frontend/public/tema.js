// Aplica o tema (claro/escuro) antes de a página aparecer, sem piscar. Arquivo à parte (e não um <script> no
// HTML) porque a política de segurança do site só aceita scripts do próprio domínio. A lógica é a de src/lib/tema.ts.
;(function () {
  try {
    var tema = localStorage.getItem("ompy.tema")
    var escuro = tema === "escuro" || (tema !== "claro" && window.matchMedia("(prefers-color-scheme: dark)").matches)
    document.documentElement.classList.toggle("dark", escuro)
  } catch {
    /* sem localStorage: fica o claro */
  }
})()

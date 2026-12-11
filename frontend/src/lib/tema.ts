import { useSyncExternalStore } from "react"

/** Tema da tela. "sistema" segue o claro/escuro do computador (e muda junto com ele). */
export type Tema = "claro" | "escuro" | "sistema"

const CHAVE = "ompy.tema" // a mesma de public/tema.js, que aplica o tema antes de a página aparecer

function midia(): MediaQueryList | null {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null
}

export function lerTema(): Tema {
  try {
    const valor = localStorage.getItem(CHAVE)
    return valor === "claro" || valor === "escuro" ? valor : "sistema"
  } catch {
    return "sistema"
  }
}

export function temaEfetivo(tema: Tema, sistemaEscuro = midia()?.matches ?? false): "claro" | "escuro" {
  return tema === "sistema" ? (sistemaEscuro ? "escuro" : "claro") : tema
}

function aplicar() {
  document.documentElement.classList.toggle("dark", temaEfetivo(lerTema()) === "escuro")
}

const ouvintes = new Set<() => void>()

function avisar() {
  aplicar()
  ouvintes.forEach((ouvinte) => ouvinte())
}

export function mudarTema(tema: Tema) {
  try {
    if (tema === "sistema") localStorage.removeItem(CHAVE)
    else localStorage.setItem(CHAVE, tema)
  } catch {
    /* sem localStorage: vale só até recarregar */
  }
  avisar()
}

function aoMudarEmOutraAba(evento: StorageEvent) {
  if (evento.key === CHAVE || evento.key === null) avisar()
}

function inscrever(ouvinte: () => void) {
  if (ouvintes.size === 0) {
    midia()?.addEventListener("change", avisar)
    window.addEventListener("storage", aoMudarEmOutraAba)
  }
  ouvintes.add(ouvinte)
  return () => {
    ouvintes.delete(ouvinte)
    if (ouvintes.size === 0) {
      midia()?.removeEventListener("change", avisar)
      window.removeEventListener("storage", aoMudarEmOutraAba)
    }
  }
}

// Escolha + estado do computador num texto só: muda quando qualquer um dos dois muda.
const retrato = () => `${lerTema()}|${midia()?.matches ? 1 : 0}`

/** O tema escolhido, o que está valendo e como trocar. Vale para todas as abas abertas. */
export function useTema() {
  const [tema, sistema] = useSyncExternalStore(inscrever, retrato, () => "sistema|0").split("|")
  return { tema: tema as Tema, efetivo: temaEfetivo(tema as Tema, sistema === "1"), mudar: mudarTema }
}

if (typeof document !== "undefined") aplicar()

import { useSyncExternalStore } from "react"

/**
 * Tema da tela. "automatico" (o padrão) segue o horário local do computador: escuro à noite, claro de dia, e
 * troca sozinho na hora marcada. A lógica de decidir está repetida em public/tema.js, que aplica o tema antes de
 * a página aparecer (sem piscar): mudou aqui, mude lá.
 */
export type Tema = "automatico" | "claro" | "escuro"

/** Horas da troca no modo automático ("HH:MM"). */
export interface Horario {
  escurece: string
  clareia: string
}

export const HORARIO_PADRAO: Horario = { escurece: "18:00", clareia: "06:00" }

// Chaves novas (v2): a escolha guardada pela versão anterior (botão no topo, com "Igual ao computador") é
// descartada, senão um "claro" antigo prenderia a tela no claro e o automático pelo horário nunca valeria.
const CHAVE = "metvo.aparencia"
const CHAVE_HORARIO = "metvo.aparencia.horario" // "18:00-06:00"
const CHAVE_ANTIGA = "ompy.tema"
// O produto já se chamou OMPY e KRONO: a escolha guardada com um nome antigo passa para as chaves novas (e a
// antiga sai). O mais recente primeiro: se houver as duas, vale a do KRONO.
const RENOMEADAS: [string, string][] = [
  ["krono.aparencia", CHAVE],
  ["krono.aparencia.horario", CHAVE_HORARIO],
  ["ompy.aparencia", CHAVE],
  ["ompy.aparencia.horario", CHAVE_HORARIO],
]
const HORA = /^([01]\d|2[0-3]):[0-5]\d$/

function ler(chave: string): string | null {
  try {
    return localStorage.getItem(chave)
  } catch {
    return null
  }
}

function gravar(chave: string, valor: string | null) {
  try {
    if (valor === null) localStorage.removeItem(chave)
    else localStorage.setItem(chave, valor)
  } catch {
    /* sem localStorage: vale só até recarregar */
  }
}

export function lerTema(): Tema {
  const valor = ler(CHAVE)
  return valor === "claro" || valor === "escuro" ? valor : "automatico"
}

export function lerHorario(): Horario {
  const [escurece, clareia] = (ler(CHAVE_HORARIO) ?? "").split("-")
  return HORA.test(escurece ?? "") && HORA.test(clareia ?? "") && escurece !== clareia ? { escurece, clareia } : HORARIO_PADRAO
}

const minutos = (hora: string) => Number(hora.slice(0, 2)) * 60 + Number(hora.slice(3, 5))

/** Escuro entre "escurece" e "clareia" (pode virar a meia-noite: 18:00 às 06:00). */
export function escuroPeloHorario(agora: Date, { escurece, clareia }: Horario): boolean {
  const m = agora.getHours() * 60 + agora.getMinutes()
  const e = minutos(escurece)
  const c = minutos(clareia)
  return e > c ? m >= e || m < c : m >= e && m < c
}

export function temaEfetivo(tema: Tema, agora = new Date(), horario = lerHorario()): "claro" | "escuro" {
  if (tema !== "automatico") return tema
  return escuroPeloHorario(agora, horario) ? "escuro" : "claro"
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
  gravar(CHAVE, tema === "automatico" ? null : tema)
  avisar()
}

/** Recusa hora inválida ou igual nas duas pontas (não haveria troca). */
export function mudarHorario(horario: Horario): boolean {
  if (!HORA.test(horario.escurece) || !HORA.test(horario.clareia) || horario.escurece === horario.clareia) return false
  const padrao = horario.escurece === HORARIO_PADRAO.escurece && horario.clareia === HORARIO_PADRAO.clareia
  gravar(CHAVE_HORARIO, padrao ? null : `${horario.escurece}-${horario.clareia}`)
  avisar()
  return true
}

function aoMudarEmOutraAba(evento: StorageEvent) {
  if (evento.key === CHAVE || evento.key === CHAVE_HORARIO || evento.key === null) avisar()
}

function aoVoltar() {
  if (document.visibilityState === "visible") avisar() // o computador pode ter dormido na hora da troca
}

let relogio: ReturnType<typeof setInterval> | undefined

function inscrever(ouvinte: () => void) {
  if (ouvintes.size === 0) {
    relogio = setInterval(avisar, 30_000) // confere o horário: troca na hora marcada, sem recarregar
    document.addEventListener("visibilitychange", aoVoltar)
    window.addEventListener("storage", aoMudarEmOutraAba)
  }
  ouvintes.add(ouvinte)
  return () => {
    ouvintes.delete(ouvinte)
    if (ouvintes.size === 0) {
      clearInterval(relogio)
      document.removeEventListener("visibilitychange", aoVoltar)
      window.removeEventListener("storage", aoMudarEmOutraAba)
    }
  }
}

// Escolha, horário e o que vale agora num texto só: muda quando qualquer um deles muda.
const retrato = () => {
  const horario = lerHorario()
  return [lerTema(), horario.escurece, horario.clareia, temaEfetivo(lerTema())].join("|")
}

/** O tema escolhido, o horário do automático, o que está valendo agora e como trocar. Vale para todas as abas. */
export function useTema() {
  const [tema, escurece, clareia, efetivo] = useSyncExternalStore(inscrever, retrato, () => "automatico|18:00|06:00|claro").split("|")
  return {
    tema: tema as Tema,
    horario: { escurece, clareia } as Horario,
    efetivo: efetivo as "claro" | "escuro",
    mudar: mudarTema,
    mudarHorario,
  }
}

if (typeof document !== "undefined") {
  gravar(CHAVE_ANTIGA, null)
  for (const [antiga, nova] of RENOMEADAS) {
    const valor = ler(antiga)
    if (valor !== null && ler(nova) === null) gravar(nova, valor)
    gravar(antiga, null)
  }
  aplicar()
}

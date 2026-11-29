import { Bot, Headset, Send } from "lucide-react"
import { useState, type FormEvent, type ReactNode } from "react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import * as fmt from "@/lib/formato"
import {
  NOMES_GRAVIDADE,
  NOMES_SITUACAO_AGENTE,
  NOMES_STATUS_CHAMADO,
  type Chamado,
  type Gravidade,
  type SituacaoAgente,
  type StatusChamado,
} from "@/lib/tiposSuporte"
import { cn } from "@/lib/utils"

/** Ponto + nome: a cor nunca é a única pista (o texto diz a situação). */
export function Situacao({ situacao, className }: { situacao: SituacaoAgente; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-sm", className)}>
      <span aria-hidden className={cn("size-2.5 rounded-full", {
        "bg-situacao-ok": situacao === "ok",
        "bg-situacao-alerta": situacao === "alerta",
        "bg-situacao-erro": situacao === "erro",
        "bg-situacao-desligado": situacao === "desligado" || situacao === "revogado",
      })} />
      {NOMES_SITUACAO_AGENTE[situacao]}
    </span>
  )
}

export function GravidadeBadge({ gravidade }: { gravidade: Gravidade }) {
  return (
    <Badge variant={gravidade === "critica" ? "destructive" : "outline"}
      className={cn(gravidade === "alta" && "border-situacao-alerta text-foreground")}>
      {NOMES_GRAVIDADE[gravidade]}
    </Badge>
  )
}

export function StatusChamadoBadge({ status }: { status: StatusChamado }) {
  return (
    <Badge variant={status === "resolvido" ? "secondary" : status === "aberto" ? "default" : "outline"}>
      {NOMES_STATUS_CHAMADO[status]}
    </Badge>
  )
}

/** Descrição, conversa e o campo de resposta. `extra`: o que cada lado mostra (acesso ao projeto, ações). */
export function ConversaChamado({ chamado, aoResponder, enviando, extra, lado }: {
  chamado: Chamado
  aoResponder: (texto: string) => Promise<unknown>
  enviando: boolean
  extra?: ReactNode
  lado: "cliente" | "suporte"
}) {
  const [texto, setTexto] = useState("")
  async function enviar(e: FormEvent) {
    e.preventDefault()
    if (!texto.trim()) return
    await aoResponder(texto.trim())
    setTexto("")
  }
  return (
    <div className="grid gap-4">
      <div className="rounded-lg border bg-muted/40 p-3 text-sm">
        <p className="mb-1 text-xs text-muted-foreground">
          {chamado.aberto_por?.nome ?? "Registrado pelo suporte"} · {fmt.dataHora(chamado.criado_em)}
        </p>
        <p className="whitespace-pre-wrap">{chamado.descricao}</p>
      </div>
      {extra}
      <ol className="grid gap-2" aria-label="Conversa">
        {chamado.historico.map((m) => {
          const meu = (lado === "suporte") === m.do_suporte
          return (
            <li key={m.id} className={cn("flex max-w-[85%] gap-2", meu ? "justify-self-end" : "justify-self-start")}>
              {!meu && (m.do_suporte ? <Headset className="mt-1 size-4 shrink-0" aria-hidden /> : <Bot className="mt-1 size-4 shrink-0 opacity-0" aria-hidden />)}
              <div className={cn("rounded-lg px-3 py-2 text-sm", meu ? "bg-primary text-primary-foreground" : "border bg-card")}>
                <p className={cn("mb-0.5 text-xs", meu ? "text-primary-foreground/70" : "text-muted-foreground")}>
                  {m.autor_nome ?? "Alguém"} · {fmt.dataHora(m.criado_em)}
                </p>
                <p className="whitespace-pre-wrap">{m.texto}</p>
              </div>
            </li>
          )
        })}
      </ol>
      <form onSubmit={enviar} className="grid gap-2">
        <label htmlFor={`resposta-${chamado.id}`} className="text-sm font-medium">
          {lado === "suporte" ? "Responder ao cliente" : "Escrever para o suporte"}
        </label>
        <Textarea id={`resposta-${chamado.id}`} value={texto} maxLength={5000} onChange={(e) => setTexto(e.target.value)}
          placeholder={lado === "suporte" ? "O que você encontrou, o que o cliente precisa fazer..." : "Mais detalhes, um print descrito, quando acontece..."} />
        <Button type="submit" className="justify-self-end" disabled={!texto.trim() || enviando} carregando={enviando}>
          <Send /> Enviar
        </Button>
      </form>
    </div>
  )
}

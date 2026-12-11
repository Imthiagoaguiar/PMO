import { useMutation } from "@tanstack/react-query"
import { CalendarClock } from "lucide-react"
import { useState, type FormEvent } from "react"
import { toast } from "sonner"

import { Campo } from "@/components/comum"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { api, ehConflitoDeVersao } from "@/lib/api"
import { useAtualizarProjeto } from "@/lib/consultas"
import * as fmt from "@/lib/formato"
import type { PrazoFinal, Projeto } from "@/lib/tipos"

/** "+12 dias", "-3 dias", "+1 dia". */
export function diasDeMudanca(dias: number) {
  return `${dias > 0 ? "+" : ""}${dias} ${Math.abs(dias) === 1 ? "dia" : "dias"}`
}

/**
 * Define (projeto antigo, sem prazo) ou muda o prazo final. Só o PMO que criou o projeto; mudar exige motivo.
 * A mudança fica registrada e marcada na linha do tempo.
 */
export function MudarPrazoDialog({ projeto, aoFechar }: { projeto: Projeto; aoFechar: () => void }) {
  const atualizar = useAtualizarProjeto(projeto.id)
  const definindo = !projeto.prazo_final
  const [prazo, setPrazo] = useState(projeto.prazo_final ?? "")
  const [motivo, setMotivo] = useState("")

  const salvar = useMutation({
    mutationFn: () =>
      api<PrazoFinal>(`/projetos/${projeto.id}/prazo-final`, {
        method: "PUT",
        json: { prazo_final: prazo, motivo: motivo.trim() || null, versao: projeto.versao },
      }),
    onSuccess: () => {
      atualizar()
      toast.success(definindo ? `Prazo final definido: ${fmt.data(prazo)}.` : `Prazo final agora em ${fmt.data(prazo)}.`)
      aoFechar()
    },
    onError: (erro) => {
      fmt.notificarErro(erro)
      if (ehConflitoDeVersao(erro)) {
        atualizar()
        aoFechar()
      }
    },
  })

  const antesDoInicio = !!prazo && !!projeto.data_inicio && prazo < projeto.data_inicio
  const desabilitado =
    salvar.isPending || !prazo || antesDoInicio || prazo === projeto.prazo_final || (!definindo && motivo.trim().length < 3)

  function enviar(e: FormEvent) {
    e.preventDefault()
    if (!desabilitado) salvar.mutate()
  }

  return (
    <Dialog open onOpenChange={(abrir) => !abrir && !salvar.isPending && aoFechar()}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={enviar} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{definindo ? "Definir prazo final" : "Mudar prazo final"}</DialogTitle>
            <DialogDescription>
              {definindo
                ? "Este projeto foi criado antes do prazo final existir. Depois de definido, mudar exige motivo."
                : `Hoje: ${fmt.data(projeto.prazo_final)}. A mudança fica registrada (quem, quando e por quê) e marcada na linha do tempo.`}
            </DialogDescription>
          </DialogHeader>
          <Campo label={definindo ? "Prazo final" : "Novo prazo final"} htmlFor="prazo-data">
            <Input
              id="prazo-data"
              type="date"
              required
              min={projeto.data_inicio ?? undefined}
              value={prazo}
              onChange={(e) => setPrazo(e.target.value)}
            />
          </Campo>
          {antesDoInicio && <p className="text-sm text-destructive">O prazo final não pode ser antes do início ({fmt.data(projeto.data_inicio)}).</p>}
          <Campo label={definindo ? "Observação (opcional)" : "Motivo da mudança"} htmlFor="prazo-motivo">
            <Textarea
              id="prazo-motivo"
              required={!definindo}
              minLength={definindo ? undefined : 3}
              maxLength={1000}
              rows={3}
              placeholder={definindo ? "" : "Ex.: fornecedor atrasou a entrega do módulo fiscal"}
              value={motivo}
              onChange={(e) => setMotivo(e.target.value)}
            />
          </Campo>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar} disabled={salvar.isPending}>
              Cancelar
            </Button>
            <Button type="submit" carregando={salvar.isPending} disabled={desabilitado}>
              {definindo ? "Definir prazo" : "Mudar prazo"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Cada definição e mudança do prazo final: quando, quem, de quanto para quanto e por quê. */
export function HistoricoPrazo({ prazo }: { prazo: PrazoFinal }) {
  if (prazo.alteracoes.length === 0) return null
  return (
    <div className="mt-4 border-t pt-3">
      <h3 className="mb-2 flex items-center gap-1.5 text-sm font-medium">
        <CalendarClock className="size-4 text-[var(--marco-vermelho)]" aria-hidden /> Prazo final
        {prazo.alteracoes.length > 1 && (
          <span className="font-normal text-muted-foreground">
            · mudou {prazo.alteracoes.length - 1} {prazo.alteracoes.length === 2 ? "vez" : "vezes"} (original: {fmt.data(prazo.prazo_original)})
          </span>
        )}
      </h3>
      <ol className="grid gap-1.5 text-sm" aria-label="Mudanças do prazo final">
        {prazo.alteracoes.map((a) => (
          <li key={a.id} className="grid grid-cols-[9rem_1fr] gap-x-3">
            <span className="tabular-nums text-muted-foreground">{fmt.dataHora(a.criado_em)}</span>
            <span>
              {a.prazo_anterior ? (
                <>
                  <span className="text-muted-foreground line-through">{fmt.data(a.prazo_anterior)}</span> → {" "}
                  <span className="font-medium">{fmt.data(a.prazo_novo)}</span>
                  {a.dias !== null && <span className="text-muted-foreground"> ({diasDeMudanca(a.dias)})</span>}
                </>
              ) : (
                <>Prazo definido: <span className="font-medium">{fmt.data(a.prazo_novo)}</span></>
              )}
              {a.alterado_por && <span className="text-muted-foreground"> · {a.alterado_por}</span>}
              {a.motivo && <span className="block text-muted-foreground">Motivo: {a.motivo}</span>}
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}

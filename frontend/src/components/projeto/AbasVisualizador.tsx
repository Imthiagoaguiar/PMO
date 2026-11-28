import { useMutation } from "@tanstack/react-query"
import { Eye, Lock } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { api } from "@/lib/api"
import { useAtualizarProjeto } from "@/lib/consultas"
import * as fmt from "@/lib/formato"
import type { Projeto, SecaoProjeto } from "@/lib/tipos"

const SECOES: { secao: SecaoProjeto; nome: string; detalhe: string }[] = [
  { secao: "pilares", nome: "Pilares", detalhe: "Andamento e farol de cada frente (o financeiro só com o Orçamento liberado)" },
  { secao: "linha_do_tempo", nome: "Linha do tempo", detalhe: "Gantt, marcos e semanas" },
  { secao: "curva_s", nome: "Curva S", detalhe: "Planejado x realizado (a curva em R$ só com o Orçamento liberado)" },
  { secao: "orcamento", nome: "Orçamento", detalhe: "Valores, gastos, projetados e o orçamento aprovado do projeto" },
  { secao: "gargalos", nome: "Gargalos", detalhe: "Atrasos por pessoa, área e fase" },
  { secao: "comentarios", nome: "Comentários", detalhe: "Ver e escrever comentários no projeto e nas tarefas" },
  { secao: "arquivos", nome: "Arquivos", detalhe: "Anexos das tarefas" },
  { secao: "membros", nome: "Membros", detalhe: "Quem participa do projeto e com qual papel" },
  { secao: "historico", nome: "Histórico", detalhe: "Quem alterou o quê no projeto" },
]

/**
 * O que os visualizadores do projeto podem ver. O cronograma é sempre visível; o resto, quem edita decide.
 * A API aplica a mesma regra (a tela só reflete o que ela permite), inclusive nas exportações.
 */
export function AbasVisualizador({ projeto }: { projeto: Projeto }) {
  const atualizar = useAtualizarProjeto(projeto.id)
  const [marcadas, setMarcadas] = useState<Set<SecaoProjeto>>(() => new Set(projeto.abas_visualizador))
  const mudou = SECOES.some(({ secao }) => marcadas.has(secao) !== projeto.abas_visualizador.includes(secao))
  const salvar = useMutation({
    mutationFn: () => api(`/projetos/${projeto.id}/abas-visualizador`, {
      method: "PUT", json: { secoes: SECOES.map((s) => s.secao).filter((s) => marcadas.has(s)) },
    }),
    onSuccess: () => {
      atualizar()
      toast.success("Pronto: os visualizadores passam a ver só o que está marcado.")
    },
    onError: fmt.notificarErro,
  })

  function alternar(secao: SecaoProjeto) {
    setMarcadas((atual) => {
      const proximo = new Set(atual)
      if (proximo.has(secao)) proximo.delete(secao)
      else proximo.add(secao)
      return proximo
    })
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base"><Eye className="size-4" aria-hidden /> O que os visualizadores podem ver</CardTitle>
        <CardDescription>
          O cronograma é sempre visível. As outras partes aparecem para os visualizadores só se estiverem marcadas, também
          no PDF, no PowerPoint e no Excel que eles baixarem. Editores, o dono e administradores sempre veem tudo.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <fieldset className="grid gap-2">
          <legend className="sr-only">Partes liberadas para visualizadores</legend>
          <label className="flex items-start gap-3 rounded-md border bg-muted/40 px-3 py-2 text-sm">
            <input type="checkbox" checked disabled className="mt-0.5" />
            <span><span className="font-medium">Cronograma</span> <span className="text-muted-foreground">— sempre visível</span></span>
          </label>
          {SECOES.map(({ secao, nome, detalhe }) => (
            <label key={secao} className="flex cursor-pointer items-start gap-3 rounded-md border px-3 py-2 text-sm hover:bg-accent">
              <input type="checkbox" className="mt-0.5" checked={marcadas.has(secao)} onChange={() => alternar(secao)} />
              <span>
                <span className="font-medium">{nome}</span>
                <span className="block text-xs text-muted-foreground">{detalhe}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="size-3.5" aria-hidden /> Padrão de projeto novo: cronograma, pilares e linha do tempo.
          </p>
          <Button size="sm" carregando={salvar.isPending} disabled={!mudou || salvar.isPending} onClick={() => salvar.mutate()}>
            {salvar.isPending ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}

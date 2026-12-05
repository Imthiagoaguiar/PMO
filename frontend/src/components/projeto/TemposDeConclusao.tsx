import { Clock, Lock } from "lucide-react"

import { Carregando, ErroCarregar, Vazio } from "@/components/comum"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useTempos } from "@/lib/consultas"
import * as fmt from "@/lib/formato"
import { cn } from "@/lib/utils"
import type { TempoPessoa } from "@/lib/tipos"

const dias = (n: number) => `${String(n).replace(".", ",")} ${n === 1 ? "dia útil" : "dias úteis"}`

/** +15% (levou mais que o planejado) / −8% (menos). Acima de 10% a mais fica em destaque. */
function variacao(v: number | null): string {
  if (v === null) return "—"
  return v > 0 ? `+${v}%` : v < 0 ? `−${-v}%` : "0%"
}

function Numero({ rotulo, valor, ruim, dica }: { rotulo: string; valor: string; ruim?: boolean; dica?: string }) {
  return (
    <div className="rounded-md bg-muted/50 px-2.5 py-1.5" title={dica}>
      <p className="text-[11px] text-muted-foreground">{rotulo}</p>
      <p className={cn("text-sm font-semibold tabular-nums", ruim && "text-destructive")}>{valor}</p>
    </div>
  )
}

function CartaoPessoa({ pessoa }: { pessoa: TempoPessoa }) {
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="text-base">{pessoa.nome}</CardTitle>
        <CardDescription>
          {fmt.pluralizar(pessoa.concluidas, "tarefa concluída", "tarefas concluídas")} · de {dias(pessoa.mais_rapida)} a {dias(pessoa.mais_lenta)}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Numero rotulo="Tempo médio" valor={dias(pessoa.media_dias)} />
          <Numero rotulo="Mediana" valor={dias(pessoa.mediana_dias)} dica="Metade das tarefas levou até isso (não se deixa levar por uma tarefa fora da curva)" />
          <Numero rotulo="Planejado (média)" valor={pessoa.media_planejada === null ? "—" : dias(pessoa.media_planejada)} />
          <Numero rotulo="Real x planejado" valor={variacao(pessoa.variacao_planejado)} ruim={(pessoa.variacao_planejado ?? 0) > 10}
            dica="Soma dos dias reais dividida pela soma dos dias planejados das mesmas tarefas" />
        </div>
        {pessoa.comparacao && <p className="text-sm">{pessoa.comparacao}</p>}
        <details className="group text-sm">
          <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
            Ver as tarefas{pessoa.tarefas.length < pessoa.concluidas ? ` (as ${pessoa.tarefas.length} mais recentes)` : ""}
          </summary>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-muted-foreground">
                <tr>
                  <th className="py-1 pr-2 font-medium">Tarefa</th>
                  <th className="py-1 pr-2 font-medium">Início</th>
                  <th className="py-1 pr-2 font-medium">Concluída</th>
                  <th className="py-1 pr-2 text-right font-medium">Levou</th>
                  <th className="py-1 text-right font-medium">Planejado</th>
                </tr>
              </thead>
              <tbody>
                {pessoa.tarefas.map((t) => (
                  <tr key={t.tarefa_id} className="border-t">
                    <td className="max-w-56 truncate py-1 pr-2" title={t.descricao}>{t.descricao}</td>
                    <td className="py-1 pr-2 whitespace-nowrap">
                      {fmt.data(t.inicio)}
                      {!t.inicio_real && <span className="text-muted-foreground" title="Sem registro de quando começou: usamos o início planejado"> *</span>}
                    </td>
                    <td className="py-1 pr-2 whitespace-nowrap">{fmt.data(t.concluida)}</td>
                    <td className={cn("py-1 pr-2 text-right tabular-nums",
                      t.planejado_dias_uteis !== null && t.dias_uteis > t.planejado_dias_uteis && "text-destructive")}>{t.dias_uteis}</td>
                    <td className="py-1 text-right tabular-nums">{t.planejado_dias_uteis ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </CardContent>
    </Card>
  )
}

/**
 * Quanto tempo cada pessoa levou para concluir as tarefas (dias úteis, do início real até 100%) e a média dela.
 * Dono e admins veem todos; os demais, só os próprios números (a API já filtra).
 */
export function TemposDeConclusao({ projetoId }: { projetoId: number }) {
  const consulta = useTempos(projetoId)
  if (consulta.isPending) return <Carregando texto="Calculando os tempos..." />
  if (consulta.isError) return <ErroCarregar erro={consulta.error} />
  const t = consulta.data
  const foraDasContas = t.sem_inicio + t.sem_data_conclusao
  return (
    <div className="grid gap-4">
      <div className="flex items-start gap-2 rounded-lg border bg-muted/40 px-4 py-3 text-sm">
        <Lock className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
        <p>
          <span className="font-medium">
            {t.so_os_meus ? "Só você vê os seus números." : "Visível só para o dono do projeto e administradores."}
          </span>{" "}
          O tempo vai da primeira vez que a tarefa saiu de 0% até chegar a 100%, em dias úteis. Tarefas têm tamanhos
          diferentes: compare cada pessoa com o <em>planejado</em> das próprias tarefas, não com as outras pessoas.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Numero rotulo="Tarefas concluídas" valor={String(t.concluidas)} />
        <Numero rotulo="Tempo médio do projeto" valor={t.media_dias === null ? "—" : dias(t.media_dias)} />
        <Numero rotulo="Mediana do projeto" valor={t.mediana_dias === null ? "—" : dias(t.mediana_dias)} />
        <Numero rotulo="Real x planejado" valor={variacao(t.variacao_planejado)} ruim={(t.variacao_planejado ?? 0) > 10} />
      </div>
      {(t.com_inicio_planejado > 0 || foraDasContas > 0) && (
        <p className="text-xs text-muted-foreground">
          {t.com_inicio_planejado > 0 && `* ${fmt.pluralizar(t.com_inicio_planejado, "tarefa contada", "tarefas contadas")} a partir do início planejado (não há registro de quando começou). `}
          {foraDasContas > 0 && `${fmt.pluralizar(foraDasContas, "concluída ficou", "concluídas ficaram")} fora das contas, sem data de início ou de conclusão (ex.: importadas já prontas).`}
        </p>
      )}

      {t.pessoas.length === 0 ? (
        <Vazio titulo={t.so_os_meus ? "Você ainda não concluiu tarefas neste projeto" : "Nenhuma tarefa concluída com responsável"}>
          {t.so_os_meus
            ? "Quando uma tarefa sua chegar a 100%, o tempo que ela levou aparece aqui."
            : "Defina o responsável das tarefas e acompanhe o percentual: o tempo de cada pessoa aparece aqui."}
        </Vazio>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {t.pessoas.map((p) => <CartaoPessoa key={p.chave} pessoa={p} />)}
        </div>
      )}
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Clock className="size-3.5" aria-hidden /> A comparação com o planejado só aparece a partir de 3 tarefas concluídas.
      </p>
    </div>
  )
}

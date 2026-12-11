import { useMutation } from "@tanstack/react-query"
import { useState, type FormEvent } from "react"
import { toast } from "sonner"

import { Campo } from "@/components/comum"
import { AnexosDaTarefa } from "@/components/projeto/Anexos"
import { BotoesAndamento } from "@/components/projeto/BotoesAndamento"
import { DependenciasDaTarefa } from "@/components/projeto/Dependencias"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api, ehConflitoDeVersao } from "@/lib/api"
import { useAtualizarProjeto } from "@/lib/consultas"
import { data as formatarData, notificarErro } from "@/lib/formato"
import type { Fase, Membro, PilarResumo, Projeto, Tarefa } from "@/lib/tipos"

const SEM_RESPONSAVEL = "nenhum"
const SEM_PILAR = "sem-pilar"
const TEXTO_LIVRE = "texto"
const SEM_DEPENDENCIA = "nenhuma"

interface Props {
  projetoId: number
  fases: Fase[]
  membros: Membro[]
  pilares: PilarResumo[]
  /** Fase onde a tarefa nova será criada. */
  faseInicial: Fase
  /** Se informada, edita esta tarefa. */
  tarefa?: Tarefa
  /** Para a seção de dependências (só ao editar uma tarefa que já existe). */
  projeto?: Projeto
  aoFechar: () => void
}

export function TarefaDialog({ projetoId, fases, membros, pilares, faseInicial, tarefa, projeto, aoFechar }: Props) {
  const atualizar = useAtualizarProjeto(projetoId)
  const [descricao, setDescricao] = useState(tarefa?.descricao ?? "")
  const [faseId, setFaseId] = useState(String(tarefa?.fase_id ?? faseInicial.id))
  const [dataInicio, setDataInicio] = useState(tarefa?.data_inicio ?? "")
  const [modoFim, setModoFim] = useState<"data" | "duracao">("data")
  const [dataFim, setDataFim] = useState(tarefa?.data_fim ?? "")
  const [duracao, setDuracao] = useState("")
  const [percentual, setPercentual] = useState(String(tarefa?.percentual_conclusao ?? 0))
  const [pilar, setPilar] = useState(tarefa?.pilar_id ? String(tarefa.pilar_id) : SEM_PILAR)
  const [responsavel, setResponsavel] = useState(() => {
    if (tarefa?.responsavel_id) return String(tarefa.responsavel_id)
    return tarefa?.responsavel ? TEXTO_LIVRE : SEM_RESPONSAVEL
  })
  const [responsavelTexto, setResponsavelTexto] = useState(tarefa?.responsavel ?? "")

  // A base do PATCH (o que mudou e a versão). Começa na tarefa aberta e só muda quando ESTE diálogo mexe nela
  // (ligar uma dependência aqui pode preencher o início e sobe a versão): sem isso, o diálogo mostraria as datas
  // velhas e o "Salvar" daria conflito. Mudança de OUTRA pessoa continua dando 409 (nada é sobrescrito).
  const [atual, setAtual] = useState(tarefa)
  function aoReprogramar(mudadas: Tarefa[]) {
    const nova = atual && mudadas.find((t) => t.id === atual.id)
    if (!nova || !atual) return
    // As datas que a pessoa não mexeu acompanham as novas; as que ela mudou ficam como ela deixou.
    if (dataInicio === (atual.data_inicio ?? "")) setDataInicio(nova.data_inicio ?? "")
    if (dataFim === (atual.data_fim ?? "")) setDataFim(nova.data_fim ?? "")
    setAtual(nova)
  }
  // Só na criação: "depende de" (só começa depois dela). O início vem do término dela (no dia útil seguinte).
  const [dependeDe, setDependeDe] = useState(SEM_DEPENDENCIA)
  const outras = tarefa ? [] : (projeto?.fases ?? []).flatMap((f) => f.tarefas.map((t) => ({ tarefa: t, fase: f.titulo })))
  const predecessora = outras.find((o) => String(o.tarefa.id) === dependeDe)?.tarefa

  function corpo(): Record<string, unknown> {
    const dados: Record<string, unknown> = {
      descricao: descricao.trim(),
      data_inicio: dataInicio || null,
      percentual_conclusao: Number(percentual),
      responsavel_id: responsavel !== SEM_RESPONSAVEL && responsavel !== TEXTO_LIVRE ? Number(responsavel) : null,
      responsavel: responsavel === TEXTO_LIVRE ? responsavelTexto.trim() || null : null,
      pilar_id: pilar === SEM_PILAR ? null : Number(pilar),
    }
    if (modoFim === "duracao" && duracao) dados.duracao_dias_uteis = Number(duracao)
    else dados.data_fim = dataFim || null
    if (predecessora) dados.depende_de_id = predecessora.id
    if (atual) {
      dados.fase_id = Number(faseId)
      // PATCH só com o que mudou (o histórico fica limpo).
      const original: Record<string, unknown> = { ...atual }
      for (const campo of Object.keys(dados)) {
        if (campo !== "duracao_dias_uteis" && dados[campo] === original[campo]) delete dados[campo]
      }
      // A versão que estava na tela: se alguém salvou depois, o back responde 409 em vez de sobrescrever.
      dados.versao = atual.versao
    }
    return dados
  }

  const salvar = useMutation({
    mutationFn: () => {
      const dados = corpo()
      if (tarefa) return api<Tarefa>(`/projetos/${projetoId}/tarefas/${tarefa.id}`, { method: "PATCH", json: dados })
      return api<Tarefa>(`/projetos/${projetoId}/fases/${faseId}/tarefas`, { method: "POST", json: dados })
    },
    onSuccess: (salva) => {
      atualizar()
      const avisos = [
        predecessora && salva.data_inicio && salva.data_inicio !== dataInicio
          ? `Começa em ${formatarData(salva.data_inicio)}, depois de “${predecessora.descricao}”.` : null,
        modoFim === "duracao" && salva.data_fim ? `Término calculado: ${formatarData(salva.data_fim)}` : null,
      ].filter(Boolean)
      toast.success(tarefa ? "Tarefa atualizada." : "Tarefa criada.", { description: avisos.join(" ") || undefined })
      aoFechar()
    },
    onError: (erro) => {
      notificarErro(erro)
      if (ehConflitoDeVersao(erro)) {
        atualizar() // traz a versão atual; a pessoa revisa e salva de novo
        aoFechar()
      }
    },
  })

  const datasInvalidas = modoFim === "data" && !!dataInicio && !!dataFim && dataFim < dataInicio
  // Com "depende de" (e a outra com término), o início vem dela: a duração não precisa de início.
  const inicioPelaDependencia = !!predecessora?.data_fim
  const duracaoSemInicio = modoFim === "duracao" && !!duracao && !dataInicio && !inicioPelaDependencia

  function enviar(e: FormEvent) {
    e.preventDefault()
    if (!datasInvalidas && !duracaoSemInicio) salvar.mutate()
  }

  return (
    <Dialog open onOpenChange={(abrir) => !abrir && aoFechar()}>
      <DialogContent className="max-h-[92svh] overflow-y-auto sm:max-w-lg">
        <form onSubmit={enviar} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{tarefa ? "Editar tarefa" : "Nova tarefa"}</DialogTitle>
            <DialogDescription>{tarefa ? "Altere os campos e salve." : `Fase: ${faseInicial.titulo}`}</DialogDescription>
          </DialogHeader>

          <Campo label="Descrição" htmlFor="t-descricao">
            <Input id="t-descricao" required maxLength={500} autoFocus value={descricao} onChange={(e) => setDescricao(e.target.value)} />
          </Campo>

          {pilares.length > 0 && (
            <Campo label="Pilar">
              <Select value={pilar} onValueChange={setPilar}>
                <SelectTrigger className="w-full" aria-label="Pilar">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={SEM_PILAR}>Sem pilar</SelectItem>
                  {pilares.map((p) => (
                    <SelectItem key={p.id} value={String(p.id)}>
                      {p.nome}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Campo>
          )}

          {tarefa && (
            <Campo label="Fase">
              <Select value={faseId} onValueChange={setFaseId}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {fases.map((f) => (
                    <SelectItem key={f.id} value={String(f.id)}>
                      {f.ordem_sequencia}. {f.titulo}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Campo>
          )}

          {!tarefa && outras.length > 0 && (
            <Campo label="Depende de (opcional)">
              <Select value={dependeDe} onValueChange={setDependeDe}>
                <SelectTrigger className="w-full" aria-label="Depende de">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={SEM_DEPENDENCIA}>Nenhuma</SelectItem>
                  {outras.map(({ tarefa: t, fase }) => (
                    <SelectItem key={t.id} value={String(t.id)}>
                      {t.descricao} <span className="text-muted-foreground">({fase})</span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {predecessora && (
                <p className="text-xs text-muted-foreground" role="status">
                  {!predecessora.data_fim
                    ? `Só começa depois que “${predecessora.descricao}” terminar. Ela ainda não tem término: defina o início quando souber.`
                    : dataInicio && dataInicio > predecessora.data_fim
                      ? `“${predecessora.descricao}” termina em ${formatarData(predecessora.data_fim)}; o início que você escolheu já é depois e fica como está.`
                      : `Só começa depois que “${predecessora.descricao}” terminar: o início vai para o dia útil seguinte a ${formatarData(predecessora.data_fim)}.`}
                </p>
              )}
            </Campo>
          )}

          <div className="grid grid-cols-2 gap-4">
            <Campo label="Início" htmlFor="t-inicio">
              <Input
                id="t-inicio"
                type="date"
                value={dataInicio}
                placeholder={inicioPelaDependencia ? "Automático" : undefined}
                onChange={(e) => setDataInicio(e.target.value)}
              />
            </Campo>
            {modoFim === "data" ? (
              <Campo label="Término" htmlFor="t-fim">
                <Input id="t-fim" type="date" aria-invalid={datasInvalidas} value={dataFim} onChange={(e) => setDataFim(e.target.value)} />
              </Campo>
            ) : (
              <Campo label="Duração (dias úteis)" htmlFor="t-duracao">
                <Input id="t-duracao" type="number" min={1} max={1000} value={duracao} onChange={(e) => setDuracao(e.target.value)} />
              </Campo>
            )}
          </div>
          <div className="-mt-2 flex flex-wrap items-center gap-x-3 text-xs">
            <button
              type="button"
              className="text-primary hover:underline"
              onClick={() => setModoFim(modoFim === "data" ? "duracao" : "data")}
            >
              {modoFim === "data" ? "Calcular o término por dias úteis" : "Informar a data de término"}
            </button>
            {modoFim === "duracao" && <span className="text-muted-foreground">Pula fins de semana e feriados nacionais.</span>}
            {datasInvalidas && <span className="text-destructive">O término não pode ser antes do início.</span>}
            {duracaoSemInicio && <span className="text-destructive">Informe o início para calcular.</span>}
          </div>

          <div className="grid gap-4">
            <Campo label="Responsável">
              <Select value={responsavel} onValueChange={setResponsavel}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={SEM_RESPONSAVEL}>Sem responsável</SelectItem>
                  {membros.map((m) => (
                    <SelectItem key={m.id} value={String(m.id)}>
                      {m.nome}
                    </SelectItem>
                  ))}
                  <SelectItem value={TEXTO_LIVRE}>Outra pessoa (sem conta)...</SelectItem>
                </SelectContent>
              </Select>
              {responsavel === TEXTO_LIVRE && (
                <Input
                  aria-label="Nome do responsável"
                  placeholder="Nome ou fornecedor"
                  maxLength={150}
                  value={responsavelTexto}
                  onChange={(e) => setResponsavelTexto(e.target.value)}
                />
              )}
            </Campo>
          </div>

          <Campo label="Andamento">
            <div className="flex flex-wrap items-center gap-3">
              <BotoesAndamento valor={Number(percentual)} aoEscolher={(v) => setPercentual(String(v))} />
              <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                outro valor
                <Input
                  id="t-percentual"
                  aria-label="% concluído"
                  type="number"
                  min={0}
                  max={100}
                  className="h-8 w-20"
                  value={percentual}
                  onChange={(e) => setPercentual(e.target.value)}
                />
                %
              </label>
            </div>
          </Campo>

          {tarefa && projeto ? (
            <>
              <DependenciasDaTarefa projeto={projeto} tarefa={atual ?? tarefa} podeEditar aoReprogramar={aoReprogramar} />
              <AnexosDaTarefa projetoId={projeto.id} tarefa={tarefa} podeEditar />
            </>
          ) : (
            <p className="text-xs text-muted-foreground">Depois de criar a tarefa, você pode anexar arquivos e adicionar outras dependências.</p>
          )}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>
              Cancelar
            </Button>
            <Button carregando={salvar.isPending} type="submit" disabled={salvar.isPending || !descricao.trim()}>
              {salvar.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

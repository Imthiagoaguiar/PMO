import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Eye, LifeBuoy, Plus, ShieldCheck, ShieldOff } from "lucide-react"
import { useState, type FormEvent } from "react"
import { toast } from "sonner"

import { Cabecalho, Campo, Carregando, ErroCarregar, Vazio } from "@/components/comum"
import { ConversaChamado, GravidadeBadge, StatusChamadoBadge } from "@/components/suporte/comum"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { api } from "@/lib/api"
import * as fmt from "@/lib/formato"
import type { Pagina, ProjetoResumo } from "@/lib/tipos"
import { NOMES_GRAVIDADE, type Chamado, type ChamadoResumo, type Gravidade } from "@/lib/tiposSuporte"

const SEM_PROJETO = "nenhum"

function NovoChamado({ aoFechar, aoCriar }: { aoFechar: () => void; aoCriar: (c: Chamado) => void }) {
  const qc = useQueryClient()
  const [titulo, setTitulo] = useState("")
  const [descricao, setDescricao] = useState("")
  const [gravidade, setGravidade] = useState<Gravidade>("media")
  const [projeto, setProjeto] = useState(SEM_PROJETO)
  const [autorizar, setAutorizar] = useState(false)
  const projetos = useQuery({ queryKey: ["projetos", "para-chamado"], queryFn: () => api<Pagina<ProjetoResumo>>("/projetos?limite=100") })
  const criar = useMutation({
    mutationFn: () => api<Chamado>("/suporte/chamados", {
      method: "POST",
      json: { titulo: titulo.trim(), descricao: descricao.trim(), gravidade, projeto_id: projeto === SEM_PROJETO ? null : Number(projeto),
        autorizar_horas: autorizar && projeto !== SEM_PROJETO ? 24 : null },
    }),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["suporte"] })
      toast.success("Chamado aberto. O suporte responde por aqui.")
      aoCriar(c)
    },
    onError: fmt.notificarErro,
  })
  function enviar(e: FormEvent) {
    e.preventDefault()
    criar.mutate()
  }
  return (
    <Dialog open onOpenChange={(abrir) => !abrir && aoFechar()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-lg">
        <form onSubmit={enviar} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Abrir chamado</DialogTitle>
            <DialogDescription>Conte o que aconteceu. Quanto mais detalhe (tela, horário, o que você clicou), mais rápido resolvemos.</DialogDescription>
          </DialogHeader>
          <Campo label="Assunto" htmlFor="ch-titulo">
            <Input id="ch-titulo" required minLength={3} maxLength={150} value={titulo} onChange={(e) => setTitulo(e.target.value)}
              placeholder="Ex.: erro ao exportar o cronograma" />
          </Campo>
          <Campo label="O que aconteceu" htmlFor="ch-descricao">
            <Textarea id="ch-descricao" required maxLength={5000} rows={5} value={descricao} onChange={(e) => setDescricao(e.target.value)} />
          </Campo>
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo label="Urgência">
              <Select value={gravidade} onValueChange={(v) => setGravidade(v as Gravidade)}>
                <SelectTrigger className="w-full" aria-label="Urgência"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {(Object.keys(NOMES_GRAVIDADE) as Gravidade[]).map((g) => <SelectItem key={g} value={g}>{NOMES_GRAVIDADE[g]}</SelectItem>)}
                </SelectContent>
              </Select>
            </Campo>
            <Campo label="Projeto (opcional)">
              <Select value={projeto} onValueChange={(v) => { setProjeto(v); if (v === SEM_PROJETO) setAutorizar(false) }}>
                <SelectTrigger className="w-full" aria-label="Projeto"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={SEM_PROJETO}>Nenhum em especial</SelectItem>
                  {projetos.data?.itens.map((p) => <SelectItem key={p.id} value={String(p.id)}>{p.nome_projeto}</SelectItem>)}
                </SelectContent>
              </Select>
            </Campo>
          </div>
          {projeto !== SEM_PROJETO && (
            <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
              <input type="checkbox" className="mt-0.5" checked={autorizar} onChange={(e) => setAutorizar(e.target.checked)} />
              <span>
                <span className="font-medium">Autorizo o suporte a ver este projeto por 24 horas</span>
                <span className="block text-muted-foreground">
                  Só para ver, sem alterar nada. Você pode cortar antes, e cada entrada do suporte fica no histórico do projeto.
                  Só quem edita o projeto pode autorizar.
                </span>
              </span>
            </label>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" carregando={criar.isPending} disabled={criar.isPending}>Abrir chamado</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Quem edita o projeto decide se o suporte pode vê-lo, e por quanto tempo. */
function AcessoAoProjeto({ chamado }: { chamado: Chamado }) {
  const qc = useQueryClient()
  const atualizar = (c: Chamado) => qc.setQueryData(["suporte", "chamado", c.id], c)
  const autorizar = useMutation({
    mutationFn: (horas: number) => api<Chamado>(`/suporte/chamados/${chamado.id}/autorizar`, {
      method: "POST", json: { projeto_id: chamado.projeto_id, horas } }),
    onSuccess: (c) => { atualizar(c); qc.invalidateQueries({ queryKey: ["suporte", "lista"] }); toast.success("Acesso liberado. Você pode cortar quando quiser.") },
    onError: fmt.notificarErro,
  })
  const encerrar = useMutation({
    mutationFn: (id: number) => api<Chamado>(`/suporte/acessos/${id}/encerrar`, { method: "POST" }),
    onSuccess: (c) => { atualizar(c); qc.invalidateQueries({ queryKey: ["suporte", "lista"] }); toast.success("Acesso do suporte encerrado.") },
    onError: fmt.notificarErro,
  })
  if (!chamado.projeto_id) return null
  const vivo = chamado.acessos.find((a) => a.situacao === "ativo" || a.situacao === "pedido")
  return (
    <div className="grid gap-2 rounded-lg border p-3 text-sm">
      <p className="flex items-center gap-2 font-medium">
        <Eye className="size-4" aria-hidden /> Acesso do suporte ao projeto {chamado.projeto_nome ? `"${chamado.projeto_nome}"` : ""}
      </p>
      {vivo?.situacao === "ativo" ? (
        <p>Liberado para ver (sem alterar) até <strong>{fmt.dataHora(vivo.expira_em!)}</strong>
          {vivo.autorizado_por_nome ? `, por ${vivo.autorizado_por_nome}` : ""}.</p>
      ) : vivo?.situacao === "pedido" ? (
        <p>O suporte pediu para ver o projeto deste chamado, só para entender o problema.</p>
      ) : (
        <p className="text-muted-foreground">O suporte não vê o projeto. Se ajudar a resolver, quem edita o projeto pode liberar por um tempo.</p>
      )}
      {chamado.pode_autorizar && (
        <div className="flex flex-wrap gap-2">
          {vivo?.situacao !== "ativo" && [4, 24, 72].map((h) => (
            <Button key={h} size="sm" variant={h === 24 ? "default" : "outline"} disabled={autorizar.isPending} onClick={() => autorizar.mutate(h)}>
              <ShieldCheck /> Liberar por {h} h
            </Button>
          ))}
          {vivo && (
            <Button size="sm" variant="ghost" disabled={encerrar.isPending} onClick={() => encerrar.mutate(vivo.id)}>
              <ShieldOff /> {vivo.situacao === "pedido" ? "Recusar" : "Cortar o acesso agora"}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

function DetalheChamado({ id, aoFechar }: { id: number; aoFechar: () => void }) {
  const qc = useQueryClient()
  const consulta = useQuery({ queryKey: ["suporte", "chamado", id], queryFn: () => api<Chamado>(`/suporte/chamados/${id}`), refetchInterval: 20_000 })
  const responder = useMutation({
    mutationFn: (texto: string) => api<Chamado>(`/suporte/chamados/${id}/mensagens`, { method: "POST", json: { texto } }),
    onSuccess: (c) => { qc.setQueryData(["suporte", "chamado", id], c); qc.invalidateQueries({ queryKey: ["suporte", "lista"] }) },
    onError: fmt.notificarErro,
  })
  return (
    <Dialog open onOpenChange={(abrir) => !abrir && aoFechar()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-2xl">
        {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroCarregar erro={consulta.error} /> : (
          <>
            <DialogHeader>
              <DialogTitle>{consulta.data.titulo}</DialogTitle>
              <DialogDescription className="flex flex-wrap items-center gap-2">
                <StatusChamadoBadge status={consulta.data.status} /> <GravidadeBadge gravidade={consulta.data.gravidade} />
                <span>Chamado nº {consulta.data.id}</span>
              </DialogDescription>
            </DialogHeader>
            <ConversaChamado chamado={consulta.data} lado="cliente" enviando={responder.isPending}
              aoResponder={(t) => responder.mutateAsync(t)} extra={<AcessoAoProjeto chamado={consulta.data} />} />
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

export function Suporte() {
  const [novo, setNovo] = useState(false)
  const [aberto, setAberto] = useState<number | null>(null)
  const consulta = useQuery({ queryKey: ["suporte", "lista"], queryFn: () => api<ChamadoResumo[]>("/suporte/chamados") })
  return (
    <>
      <Cabecalho titulo="Suporte" descricao="Problemas e dúvidas sobre o KRONO. O suporte nunca vê os seus projetos sem a sua autorização.">
        <Button onClick={() => setNovo(true)}><Plus /> Abrir chamado</Button>
      </Cabecalho>
      {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroCarregar erro={consulta.error} /> : consulta.data.length === 0 ? (
        <Vazio titulo="Nenhum chamado">Se algo não funcionar como deveria, abra um chamado e acompanhe a resposta aqui.</Vazio>
      ) : (
        <div className="grid gap-2">
          {consulta.data.map((c) => (
            <Card key={c.id} className="transition-colors hover:bg-accent/40">
              <CardContent className="p-0">
                <button type="button" onClick={() => setAberto(c.id)} className="flex w-full flex-wrap items-center gap-3 p-4 text-left">
                  <LifeBuoy className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{c.titulo}</span>
                    <span className="block text-xs text-muted-foreground">
                      nº {c.id} · {c.aberto_por?.nome ?? "Registrado pelo suporte"} · atualizado {fmt.dataHora(c.atualizado_em)}
                      {c.acesso_ativo && " · o suporte pode ver o projeto"}
                    </span>
                  </span>
                  <GravidadeBadge gravidade={c.gravidade} />
                  <StatusChamadoBadge status={c.status} />
                </button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
      {novo && <NovoChamado aoFechar={() => setNovo(false)} aoCriar={(c) => { setNovo(false); setAberto(c.id) }} />}
      {aberto !== null && <DetalheChamado id={aberto} aoFechar={() => setAberto(null)} />}
    </>
  )
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  AlertTriangle, ArrowLeft, Brain, Bug as IconeBug, Clipboard, Clock, Globe, Headset, Inbox, LogOut, MapPin, MessageSquarePlus,
  Radio, RefreshCw, Send, Sparkles, Square, Ticket, Trash2, Users,
} from "lucide-react"
import { lazy, Suspense, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react"
import { Link, useNavigate } from "react-router"
import { toast } from "sonner"

import { Campo, Carregando, ErroCarregar, Vazio } from "@/components/comum"
import { Logo } from "@/components/Logo"
import { ConversaChamado, GravidadeBadge, StatusChamadoBadge } from "@/components/suporte/comum"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { api } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import * as fmt from "@/lib/formato"
import type { Empresa } from "@/lib/tipos"
import {
  NOMES_CANAL, NOMES_CATEGORIA, NOMES_GRAVIDADE, NOMES_STATUS_BUG, NOMES_STATUS_CHAMADO, local,
  type Bug, type BugResumo, type Chamado, type ChamadoResumo, type ConversaMente, type ConversaMenteResumo, type Gravidade,
  type IpPublico, type LeituraSac, type MensagemSac, type PessoaCurta, type PessoaOnline, type PontoMapa, type ResumoCentral,
  type StatusBug, type StatusChamado,
} from "@/lib/tiposSuporte"
import { cn } from "@/lib/utils"

// O mapa (Leaflet) só é baixado quando a central abre.
const MapaAoVivo = lazy(() => import("@/components/suporte/MapaAoVivo"))

const AO_VIVO = 10_000

function useCentral<T>(chave: string, caminho: string, intervalo: number | false = AO_VIVO) {
  return useQuery({ queryKey: ["central", chave], queryFn: () => api<T>(caminho), refetchInterval: intervalo })
}

function minutos(valor: number | null): string {
  if (valor === null) return "—"
  if (valor < 60) return `${Math.round(valor)} min`
  return `${Math.floor(valor / 60)} h ${String(Math.round(valor % 60)).padStart(2, "0")} min`
}

function haQuanto(iso: string | null): string {
  if (!iso) return "nunca"
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  if (s < 60) return "agora"
  if (s < 3600) return `há ${Math.floor(s / 60)} min`
  if (s < 86400) return `há ${Math.floor(s / 3600)} h`
  return fmt.dataHora(iso)
}

// ---------- Indicadores ----------

function Indicador({ titulo, valor, detalhe, icone: Icone, alerta }: {
  titulo: string; valor: ReactNode; detalhe?: ReactNode; icone: typeof Users; alerta?: boolean
}) {
  return (
    <Card className={cn("gap-1 py-4", alerta && "border-situacao-erro")}>
      <CardContent className="grid gap-1 px-4">
        <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground"><Icone className="size-3.5" aria-hidden /> {titulo}</p>
        <p className="text-2xl font-bold tabular-nums">{valor}</p>
        {detalhe && <p className="text-xs text-muted-foreground">{detalhe}</p>}
      </CardContent>
    </Card>
  )
}

function Indicadores({ r }: { r: ResumoCentral }) {
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <Indicador titulo="Pessoas online" icone={Users} valor={r.logados_agora} detalhe={`${fmt.pluralizar(r.sessoes_24h, "sessão", "sessões")} em 24 h`} />
      <Indicador titulo="Tempo médio logado" icone={Clock} valor={minutos(r.tempo_medio_minutos_7d)} detalhe="média dos últimos 7 dias" />
      <Indicador titulo="IPs públicos" icone={Globe} valor={r.ips_publicos_24h} detalhe="nas últimas 24 h" />
      <Indicador titulo="Bugs abertos" icone={IconeBug} alerta={r.bugs_novos_24h > 0} valor={r.bugs_abertos}
        detalhe={`${r.bugs_novos_24h} novos em 24 h · ${fmt.pluralizar(r.ocorrencias_24h, "erro", "erros")}`} />
      <Indicador titulo="Chamados abertos" icone={Ticket} alerta={r.chamados_criticos > 0} valor={r.chamados_abertos}
        detalhe={`${r.chamados_esperando_suporte} esperando você${r.chamados_criticos ? ` · ${r.chamados_criticos} críticos` : ""}`} />
      <Indicador titulo="Caixa do SAC" icone={Inbox} alerta={r.sac_na_caixa > 0} valor={r.sac_na_caixa}
        detalhe={`e-mails sem empresa · ${fmt.pluralizar(r.empresas_ativas, "empresa", "empresas")}`} />
    </div>
  )
}

// ---------- Visão geral ----------

function VisaoGeral({ aoAbrirBug }: { aoAbrirBug: (id: number) => void }) {
  const resumo = useCentral<ResumoCentral>("resumo", "/central/resumo")
  const mapa = useCentral<PontoMapa[]>("mapa", "/central/mapa")
  const bugs = useCentral<BugResumo[]>("bugs-aberto", "/central/bugs?situacao=aberto")
  const online = useCentral<PessoaOnline[]>("online", "/central/pessoas-online")
  const [foco, setFoco] = useState<PontoMapa | null>(null)
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card className="gap-3 py-4">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 px-4">
          <CardTitle className="flex items-center gap-2 text-base"><MapPin className="size-4" aria-hidden /> Mapa ao vivo</CardTitle>
          <ul className="flex gap-4 text-xs text-muted-foreground" aria-label="Legenda do mapa">
            <li className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full bg-situacao-pessoas" />Pessoas online</li>
            <li className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full border-2 border-dashed border-situacao-erro" />Onde deu erro (24 h)</li>
          </ul>
        </CardHeader>
        <CardContent className="grid gap-2 px-4">
          {resumo.data && !resumo.data.mapa_disponivel && (
            <p className="rounded-md bg-muted px-3 py-2 text-sm">A base de localização por IP ainda não foi baixada. No servidor ela chega sozinha (serviço de backup); à mão: <code>python -m app.cli baixar-geoip</code>.</p>
          )}
          <div className="h-[460px]">
            {mapa.isError ? <ErroCarregar erro={mapa.error} /> : (
              <Suspense fallback={<Carregando texto="Abrindo o mapa..." />}>
                <MapaAoVivo pontos={mapa.data ?? []} aoEscolher={setFoco} />
              </Suspense>
            )}
          </div>
          <p className="text-xs text-muted-foreground" aria-live="polite">
            {foco ? <>Selecionado: <strong>{foco.tipo === "pessoas" ? `${foco.quantidade} online em ${foco.rotulo}` : `${foco.quantidade} erro(s) em ${foco.rotulo}`}</strong>
              {foco.empresa_nome && ` · ${foco.empresa_nome}`}{foco.detalhe && ` · ${foco.detalhe}`}
              {foco.bug_id && <> · <button type="button" className="underline" onClick={() => aoAbrirBug(foco.bug_id!)}>ver o bug</button></>}</>
              : "Cidades aproximadas pelo IP público (rede interna não aparece). Clique num ponto para ver os detalhes."}
          </p>
        </CardContent>
      </Card>
      <div className="grid content-start gap-4">
        <Card className="gap-2 py-4">
          <CardHeader className="px-4"><CardTitle className="flex items-center gap-2 text-base"><IconeBug className="size-4" aria-hidden /> Bugs recentes</CardTitle></CardHeader>
          <CardContent className="px-4">
            {bugs.isPending ? <Carregando /> : !bugs.data?.length ? <p className="text-sm text-muted-foreground">Nenhum bug em aberto.</p> : (
              <ul className="grid max-h-80 gap-2 overflow-y-auto text-sm">
                {bugs.data.slice(0, 10).map((b) => (
                  <li key={b.id}>
                    <button type="button" onClick={() => aoAbrirBug(b.id)} className="grid w-full gap-0.5 rounded-md border p-2 text-left hover:bg-accent/40">
                      <span className="truncate font-medium">{b.titulo}</span>
                      <span className="text-xs text-muted-foreground">{b.ocorrencias}x · {fmt.pluralizar(b.empresas, "empresa", "empresas")} · {haQuanto(b.ultima_vez)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card className="gap-2 py-4">
          <CardHeader className="px-4"><CardTitle className="flex items-center gap-2 text-base"><Users className="size-4" aria-hidden /> Online agora</CardTitle></CardHeader>
          <CardContent className="px-4">
            {!online.data?.length ? <p className="text-sm text-muted-foreground">Ninguém online.</p> : (
              <ul className="grid max-h-64 gap-1.5 overflow-y-auto text-sm">
                {online.data.map((p) => (
                  <li key={`${p.usuario_id}-${p.ip}`} className="flex justify-between gap-2">
                    <span className="min-w-0 truncate">{p.nome} <span className="text-muted-foreground">· {p.empresa_nome ?? "—"}</span></span>
                    <span className="shrink-0 text-xs text-muted-foreground">{local(p.cidade, p.estado)} · {minutos((Date.parse(p.visto_em) - Date.parse(p.desde)) / 60000)}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

// ---------- Chamados, triagem e SAC ----------

/** Formulário do chamado que o agente do SAC montou (mensagem colada ou da caixa de entrada): o operador confere e cria. */
function ConferirChamado({ leitura, mensagemSacId, aoFechar, aoCriar }: {
  leitura: LeituraSac; mensagemSacId?: number; aoFechar: () => void; aoCriar: (c: Chamado) => void
}) {
  const qc = useQueryClient()
  const empresas = useQuery({ queryKey: ["empresas"], queryFn: () => api<Empresa[]>("/empresas") })
  const [empresa, setEmpresa] = useState(leitura.empresa_id ? String(leitura.empresa_id) : "")
  const [pessoa, setPessoa] = useState(leitura.aberto_por_id ? String(leitura.aberto_por_id) : "ninguem")
  const [canal, setCanal] = useState<string>(leitura.canal)
  const [titulo, setTitulo] = useState(leitura.titulo)
  const [descricao, setDescricao] = useState(leitura.descricao)
  const [gravidade, setGravidade] = useState<Gravidade>(leitura.gravidade)
  const pessoas = useQuery({ queryKey: ["central", "pessoas", empresa], enabled: !!empresa,
    queryFn: () => api<PessoaCurta[]>(`/central/empresas/${empresa}/pessoas`) })
  const criar = useMutation({
    mutationFn: () => api<Chamado>("/central/chamados", { method: "POST", json: {
      empresa_id: Number(empresa), aberto_por_id: pessoa === "ninguem" ? null : Number(pessoa), canal, titulo: titulo.trim(),
      descricao: descricao.trim(), gravidade, mensagem_sac_id: mensagemSacId ?? null } }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ["central"] }); toast.success("Chamado criado. O agente do SAC já está fazendo a triagem."); aoCriar(c) },
    onError: fmt.notificarErro,
  })
  function enviar(e: FormEvent) {
    e.preventDefault()
    if (!empresa) return toast.error("Escolha a empresa.")
    criar.mutate()
  }
  return (
    <Dialog open onOpenChange={(abrir) => !abrir && aoFechar()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-lg">
        <form onSubmit={enviar} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Conferir o chamado</DialogTitle>
            <DialogDescription>
              O agente do SAC ({leitura.feita_por === "regras" ? "regras simples, sem IA" : leitura.feita_por}) montou isto a partir da mensagem.
              Categoria: {NOMES_CATEGORIA[leitura.categoria]}. Confira antes de criar.
            </DialogDescription>
          </DialogHeader>
          {leitura.observacao && <p className="rounded-md border border-situacao-alerta px-3 py-2 text-sm">{leitura.observacao}</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo label="Empresa">
              <Select value={empresa} onValueChange={(v) => { setEmpresa(v); setPessoa("ninguem") }}>
                <SelectTrigger className="w-full" aria-label="Empresa"><SelectValue placeholder="Escolha" /></SelectTrigger>
                <SelectContent>{empresas.data?.map((e) => <SelectItem key={e.id} value={String(e.id)}>{e.nome}</SelectItem>)}</SelectContent>
              </Select>
            </Campo>
            <Campo label="Quem pediu">
              <Select value={pessoa} onValueChange={setPessoa} disabled={!empresa}>
                <SelectTrigger className="w-full" aria-label="Quem pediu"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="ninguem">Não sei / ninguém do sistema</SelectItem>
                  {pessoas.data?.map((p) => <SelectItem key={p.id} value={String(p.id)}>{p.nome} ({p.email})</SelectItem>)}
                </SelectContent>
              </Select>
            </Campo>
            <Campo label="Canal">
              <Select value={canal} onValueChange={setCanal}>
                <SelectTrigger className="w-full" aria-label="Canal"><SelectValue /></SelectTrigger>
                <SelectContent>{["sac", "email", "telefone"].map((c) => <SelectItem key={c} value={c}>{NOMES_CANAL[c]}</SelectItem>)}</SelectContent>
              </Select>
            </Campo>
            <Campo label="Gravidade">
              <Select value={gravidade} onValueChange={(v) => setGravidade(v as Gravidade)}>
                <SelectTrigger className="w-full" aria-label="Gravidade"><SelectValue /></SelectTrigger>
                <SelectContent>{(Object.keys(NOMES_GRAVIDADE) as Gravidade[]).map((g) => <SelectItem key={g} value={g}>{NOMES_GRAVIDADE[g]}</SelectItem>)}</SelectContent>
              </Select>
            </Campo>
          </div>
          <Campo label="Assunto" htmlFor="sac-titulo">
            <Input id="sac-titulo" required minLength={3} maxLength={150} value={titulo} onChange={(e) => setTitulo(e.target.value)} />
          </Campo>
          <Campo label="Descrição" htmlFor="sac-descricao">
            <Textarea id="sac-descricao" required rows={5} maxLength={5000} value={descricao} onChange={(e) => setDescricao(e.target.value)} />
          </Campo>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" carregando={criar.isPending} disabled={criar.isPending}>Criar chamado</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** "Ler mensagem do SAC": cola o que chegou (e-mail, WhatsApp, ligação anotada) e o agente monta o chamado. */
function LerMensagemSac({ aoFechar, aoLer }: { aoFechar: () => void; aoLer: (l: LeituraSac) => void }) {
  const [texto, setTexto] = useState("")
  const [remetente, setRemetente] = useState("")
  const ler = useMutation({
    mutationFn: () => api<LeituraSac>("/central/sac/ler", { method: "POST", json: { texto, remetente: remetente.trim() || null } }),
    onSuccess: aoLer,
    onError: fmt.notificarErro,
  })
  return (
    <Dialog open onOpenChange={(abrir) => !abrir && aoFechar()}>
      <DialogContent className="sm:max-w-lg">
        <form onSubmit={(e) => { e.preventDefault(); ler.mutate() }} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Ler mensagem do SAC</DialogTitle>
            <DialogDescription>Cole a mensagem como chegou. O agente do SAC identifica a empresa, a pessoa, o assunto e a gravidade.</DialogDescription>
          </DialogHeader>
          <Campo label="Remetente (opcional)" htmlFor="sac-remetente" dica="O e-mail de quem mandou ajuda a reconhecer a empresa.">
            <Input id="sac-remetente" value={remetente} maxLength={254} onChange={(e) => setRemetente(e.target.value)} placeholder="pessoa@empresa.com.br" />
          </Campo>
          <Campo label="Mensagem" htmlFor="sac-texto">
            <Textarea id="sac-texto" required minLength={3} rows={8} maxLength={20000} value={texto} onChange={(e) => setTexto(e.target.value)} />
          </Campo>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" carregando={ler.isPending} disabled={ler.isPending || texto.trim().length < 3}><Sparkles /> Ler</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function CaixaDoSac({ aoConferir }: { aoConferir: (l: LeituraSac, mensagemId: number) => void }) {
  const qc = useQueryClient()
  const caixa = useCentral<MensagemSac[]>("sac-caixa", "/central/sac/caixa", 30_000)
  const ler = useMutation({
    mutationFn: (id: number) => api<LeituraSac>(`/central/sac/caixa/${id}/ler`, { method: "POST" }).then((l) => ({ l, id })),
    onSuccess: ({ l, id }) => aoConferir(l, id),
    onError: fmt.notificarErro,
  })
  const descartar = useMutation({
    mutationFn: (id: number) => api(`/central/sac/caixa/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["central"] }),
    onError: fmt.notificarErro,
  })
  if (!caixa.data?.length) return null
  return (
    <Card className="gap-2 py-3">
      <CardHeader className="px-3"><CardTitle className="flex items-center gap-2 text-sm"><Inbox className="size-4" aria-hidden /> Caixa do SAC: e-mails sem empresa reconhecida</CardTitle></CardHeader>
      <CardContent className="grid gap-2 px-3">
        {caixa.data.map((m) => (
          <div key={m.id} className="grid gap-1 rounded-md border p-2 text-sm">
            <p className="truncate font-medium">{m.assunto ?? "(sem assunto)"} <span className="font-normal text-muted-foreground">· {m.remetente} · {haQuanto(m.recebida_em)}</span></p>
            <p className="line-clamp-2 text-muted-foreground">{m.texto}</p>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" disabled={ler.isPending} onClick={() => ler.mutate(m.id)}><Ticket /> Virar chamado</Button>
              <Button size="sm" variant="ghost" disabled={descartar.isPending} onClick={() => descartar.mutate(m.id)}><Trash2 /> Descartar</Button>
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}

function PainelTriagem({ chamado, aoUsarRascunho, aoAbrirBug }: { chamado: Chamado; aoUsarRascunho: (t: string) => void; aoAbrirBug: (id: number) => void }) {
  const qc = useQueryClient()
  const salvar = (c: Chamado) => { qc.setQueryData(["central", "chamado", c.id], c); qc.invalidateQueries({ queryKey: ["central", "chamados"] }) }
  const refazer = useMutation({
    mutationFn: () => api<Chamado>(`/central/chamados/${chamado.id}/triagem`, { method: "POST" }),
    onSuccess: salvar, onError: fmt.notificarErro,
  })
  const aplicar = useMutation({
    mutationFn: (gravidade: Gravidade) => api<Chamado>(`/central/chamados/${chamado.id}`, { method: "PATCH", json: { gravidade } }),
    onSuccess: salvar, onError: fmt.notificarErro,
  })
  const t = chamado.triagem
  return (
    <div className="grid gap-2 rounded-lg border border-marca bg-accent/30 p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 font-medium"><Sparkles className="size-4" aria-hidden /> Triagem do agente do SAC</p>
        <Button size="sm" variant="ghost" disabled={refazer.isPending} onClick={() => refazer.mutate()}><RefreshCw /> Refazer</Button>
      </div>
      {!t ? <p className="text-muted-foreground">Ainda lendo o chamado... (alguns segundos)</p> : (
        <>
          <p>{t.resumo}</p>
          <p className="flex flex-wrap items-center gap-2">
            <Badge variant="outline">{NOMES_CATEGORIA[t.categoria]}</Badge>
            <span>Gravidade sugerida: <strong>{NOMES_GRAVIDADE[t.gravidade_sugerida]}</strong></span>
            {t.gravidade_sugerida !== chamado.gravidade && (
              <Button size="sm" variant="outline" className="h-7" disabled={aplicar.isPending} onClick={() => aplicar.mutate(t.gravidade_sugerida)}>Usar</Button>
            )}
          </p>
          <p className="text-muted-foreground">{t.motivo_gravidade}</p>
          <p><strong>Próxima ação:</strong> {t.proxima_acao}</p>
          {t.bugs_relacionados.length > 0 && (
            <p className="flex flex-wrap items-center gap-2"><strong>Bugs que podem ser a causa:</strong>
              {t.bugs_relacionados.map((id) => <Button key={id} size="sm" variant="outline" className="h-7" onClick={() => aoAbrirBug(id)}><IconeBug /> nº {id}</Button>)}
            </p>
          )}
          <div className="grid gap-1 rounded-md bg-card p-2">
            <p className="text-xs text-muted-foreground">Rascunho de resposta</p>
            <p className="whitespace-pre-wrap">{t.rascunho_resposta}</p>
            <Button size="sm" variant="outline" className="justify-self-start" onClick={() => aoUsarRascunho(t.rascunho_resposta)}>Usar o rascunho</Button>
          </div>
          <p className="text-xs text-muted-foreground">Feita por {t.feita_por === "regras" ? "regras simples (sem IA)" : t.feita_por} · {fmt.dataHora(t.feita_em)}</p>
        </>
      )}
    </div>
  )
}

function DetalheChamadoSuporte({ id, operadorVeTudo, aoAbrirBug }: { id: number; operadorVeTudo: boolean; aoAbrirBug: (id: number) => void }) {
  const qc = useQueryClient()
  const [rascunho, setRascunho] = useState<{ texto: string; n: number } | null>(null)
  const consulta = useQuery({ queryKey: ["central", "chamado", id], queryFn: () => api<Chamado>(`/central/chamados/${id}`),
    refetchInterval: (q) => (q.state.data && !q.state.data.triagem ? 3_000 : 15_000) })
  const salvar = (c: Chamado) => { qc.setQueryData(["central", "chamado", id], c); qc.invalidateQueries({ queryKey: ["central", "chamados"] }) }
  const responder = useMutation({
    mutationFn: (texto: string) => api<Chamado>(`/central/chamados/${id}/mensagens`, { method: "POST", json: { texto } }),
    onSuccess: salvar, onError: fmt.notificarErro,
  })
  const atualizar = useMutation({
    mutationFn: (json: Partial<{ status: StatusChamado; gravidade: Gravidade }>) => api<Chamado>(`/central/chamados/${id}`, { method: "PATCH", json }),
    onSuccess: salvar, onError: fmt.notificarErro,
  })
  const pedir = useMutation({
    mutationFn: (projeto_id: number) => api<Chamado>(`/central/chamados/${id}/pedir-acesso`, { method: "POST", json: { projeto_id } }),
    onSuccess: (c) => { salvar(c); toast.success("Pedido enviado. Quem edita o projeto autoriza no app.") },
    onError: fmt.notificarErro,
  })
  if (consulta.isPending) return <Carregando />
  if (consulta.isError) return <ErroCarregar erro={consulta.error} />
  const c = consulta.data
  const ativo = c.acessos.find((a) => a.situacao === "ativo")
  const pedido = c.acessos.find((a) => a.situacao === "pedido")
  return (
    <div className="grid gap-4">
      <div className="grid gap-2">
        <h2 className="text-lg font-semibold">{c.titulo}</h2>
        <p className="text-sm text-muted-foreground">nº {c.id} · {c.empresa_nome} · {NOMES_CANAL[c.canal] ?? c.canal}{c.aberto_por ? ` · ${c.aberto_por.nome} (${c.aberto_por.email})` : ""}</p>
        <div className="flex flex-wrap gap-2">
          <Select value={c.status} onValueChange={(v) => atualizar.mutate({ status: v as StatusChamado })}>
            <SelectTrigger className="h-8 w-48" aria-label="Status do chamado"><SelectValue /></SelectTrigger>
            <SelectContent>{(Object.keys(NOMES_STATUS_CHAMADO) as StatusChamado[]).map((s) => <SelectItem key={s} value={s}>{NOMES_STATUS_CHAMADO[s]}</SelectItem>)}</SelectContent>
          </Select>
          <Select value={c.gravidade} onValueChange={(v) => atualizar.mutate({ gravidade: v as Gravidade })}>
            <SelectTrigger className="h-8 w-36" aria-label="Gravidade do chamado"><SelectValue /></SelectTrigger>
            <SelectContent>{(Object.keys(NOMES_GRAVIDADE) as Gravidade[]).map((g) => <SelectItem key={g} value={g}>{NOMES_GRAVIDADE[g]}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      </div>
      <ConversaChamado chamado={c} lado="suporte" enviando={responder.isPending} aoResponder={(t) => responder.mutateAsync(t)} sugestao={rascunho}
        extra={
          <>
            <PainelTriagem chamado={c} aoAbrirBug={aoAbrirBug} aoUsarRascunho={(texto) => setRascunho((r) => ({ texto, n: (r?.n ?? 0) + 1 }))} />
            {c.projeto_id && (
              <div className="grid gap-2 rounded-lg border p-3 text-sm">
                <p className="font-medium">Projeto do chamado</p>
                {ativo ? (
                  <>
                    <p>O cliente liberou a visualização de <strong>{c.projeto_nome ?? `projeto nº ${c.projeto_id}`}</strong> até {fmt.dataHora(ativo.expira_em!)}
                      {ativo.autorizado_por_nome ? ` (${ativo.autorizado_por_nome})` : ""}. Só leitura; cada entrada fica no histórico do projeto.</p>
                    <Button asChild size="sm" className="justify-self-start"><Link to={`/projetos/${c.projeto_id}`} target="_blank">Abrir o projeto (só ver)</Link></Button>
                  </>
                ) : pedido ? (
                  <p className="text-muted-foreground">Pedido enviado em {fmt.dataHora(pedido.pedido_em)}. Esperando quem edita o projeto autorizar.</p>
                ) : (
                  <>
                    <p className="text-muted-foreground">
                      {operadorVeTudo ? "Modo de testes: você ainda vê todos os projetos. No lançamento, só com autorização." : "Você não vê o projeto sem a autorização do cliente."}
                    </p>
                    <Button size="sm" variant="outline" className="justify-self-start" disabled={pedir.isPending} onClick={() => pedir.mutate(c.projeto_id!)}>Pedir para ver o projeto</Button>
                  </>
                )}
              </div>
            )}
          </>
        } />
    </div>
  )
}

function Chamados({ operadorVeTudo, aoAbrirBug }: { operadorVeTudo: boolean; aoAbrirBug: (id: number) => void }) {
  const [filtro, setFiltro] = useState("abertos")
  const [escolhido, setEscolhido] = useState<number | null>(null)
  const [lendo, setLendo] = useState(false)
  const [conferindo, setConferindo] = useState<{ leitura: LeituraSac; mensagemId?: number } | null>(null)
  const lista = useCentral<ChamadoResumo[]>(`chamados-${filtro}`, `/central/chamados?situacao=${filtro}`, 20_000)
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
      <div className="grid content-start gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={filtro} onValueChange={setFiltro}>
            <SelectTrigger className="h-9 w-40" aria-label="Quais chamados"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="abertos">Em aberto</SelectItem><SelectItem value="resolvidos">Resolvidos</SelectItem><SelectItem value="todos">Todos</SelectItem></SelectContent>
          </Select>
          <Button size="sm" className="ml-auto" onClick={() => setLendo(true)}><MessageSquarePlus /> Ler mensagem do SAC</Button>
        </div>
        <CaixaDoSac aoConferir={(leitura, mensagemId) => setConferindo({ leitura, mensagemId })} />
        {lista.isPending ? <Carregando /> : lista.isError ? <ErroCarregar erro={lista.error} /> : !lista.data.length ? (
          <Vazio titulo="Nenhum chamado">Os chamados do app (menu Suporte), do e-mail do SAC e os que você registrar aparecem aqui.</Vazio>
        ) : (
          <ul className="grid gap-2">
            {lista.data.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => setEscolhido(c.id)} aria-current={escolhido === c.id}
                  className={cn("grid w-full gap-1 rounded-lg border bg-card p-3 text-left text-sm transition-colors hover:bg-accent/40", escolhido === c.id && "border-foreground")}>
                  <span className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate font-medium">{c.titulo}</span><GravidadeBadge gravidade={c.gravidade} /></span>
                  <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <StatusChamadoBadge status={c.status} /> {c.categoria && <Badge variant="outline">{NOMES_CATEGORIA[c.categoria]}</Badge>}
                    {c.empresa_nome} · {haQuanto(c.atualizado_em)} · {fmt.pluralizar(c.mensagens, "mensagem", "mensagens")}
                    {c.acesso_ativo && <Badge variant="outline">projeto liberado</Badge>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Card className="py-4">
        <CardContent className="px-4">
          {escolhido === null ? <p className="py-10 text-center text-sm text-muted-foreground">Escolha um chamado para ver a triagem e a conversa.</p>
            : <DetalheChamadoSuporte key={escolhido} id={escolhido} operadorVeTudo={operadorVeTudo} aoAbrirBug={aoAbrirBug} />}
        </CardContent>
      </Card>
      {lendo && <LerMensagemSac aoFechar={() => setLendo(false)} aoLer={(leitura) => { setLendo(false); setConferindo({ leitura }) }} />}
      {conferindo && <ConferirChamado leitura={conferindo.leitura} mensagemSacId={conferindo.mensagemId}
        aoFechar={() => setConferindo(null)} aoCriar={(c) => { setConferindo(null); setEscolhido(c.id) }} />}
    </div>
  )
}

// ---------- Bugs ----------

function DetalheBug({ id, aoAnalisar }: { id: number; aoAnalisar: (bug: Bug) => void }) {
  const qc = useQueryClient()
  const consulta = useQuery({ queryKey: ["central", "bug", id], queryFn: () => api<Bug>(`/central/bugs/${id}`), refetchInterval: 20_000 })
  const [nota, setNota] = useState<string | null>(null)
  const atualizar = useMutation({
    mutationFn: (json: { status?: StatusBug; nota?: string }) => api<Bug>(`/central/bugs/${id}`, { method: "PATCH", json }),
    onSuccess: (b) => { qc.setQueryData(["central", "bug", id], b); qc.invalidateQueries({ queryKey: ["central"] }); setNota(null) },
    onError: fmt.notificarErro,
  })
  if (consulta.isPending) return <Carregando />
  if (consulta.isError) return <ErroCarregar erro={consulta.error} />
  const b = consulta.data
  const lista = (titulo: string, itens: string[]) => (
    <div><p className="text-xs font-medium text-muted-foreground">{titulo}</p><p className="text-sm">{itens.join(" · ") || "—"}</p></div>
  )
  return (
    <div className="grid gap-4">
      <div className="grid gap-1">
        <h2 className="text-lg font-semibold break-words">{b.titulo}</h2>
        <p className="text-sm text-muted-foreground">
          nº {b.id} · {b.origem === "servidor" ? "servidor (erro 500)" : "tela do app"} · {b.ocorrencias}x · {fmt.pluralizar(b.empresas, "empresa", "empresas")} ·
          desde {fmt.dataHora(b.primeira_vez)} · último {haQuanto(b.ultima_vez)}
        </p>
        {b.onde && <p className="font-mono text-xs break-all">{b.onde}</p>}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => aoAnalisar(b)}><Brain /> Analisar com a Mente</Button>
        {b.status !== "resolvido" && <Button size="sm" variant="outline" disabled={atualizar.isPending} onClick={() => atualizar.mutate({ status: "resolvido" })}>Marcar como resolvido</Button>}
        {b.status === "aberto" && <Button size="sm" variant="ghost" disabled={atualizar.isPending} onClick={() => atualizar.mutate({ status: "ignorado" })}>Ignorar</Button>}
        {b.status !== "aberto" && <Button size="sm" variant="ghost" disabled={atualizar.isPending} onClick={() => atualizar.mutate({ status: "aberto" })}>Reabrir</Button>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {lista("Telas / rotas", b.rotas)}
        {lista("Versões", b.versoes)}
        {lista("Navegadores", b.navegadores)}
        {lista("Onde (cidades)", b.cidades)}
      </div>
      <div>
        <p className="mb-1 text-xs font-medium text-muted-foreground">Pilha de chamadas (só código)</p>
        <pre className="max-h-72 overflow-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{b.pilha.join("\n") || "(sem pilha)"}</pre>
      </div>
      <div className="grid gap-2">
        <label htmlFor={`nota-${b.id}`} className="text-sm font-medium">Notas (suas e da Mente)</label>
        <Textarea id={`nota-${b.id}`} rows={4} value={nota ?? b.nota ?? ""} onChange={(e) => setNota(e.target.value)} maxLength={5000} />
        {nota !== null && <Button size="sm" className="justify-self-end" disabled={atualizar.isPending} onClick={() => atualizar.mutate({ nota })}>Salvar nota</Button>}
      </div>
    </div>
  )
}

function Bugs({ escolhido, aoEscolher, aoAnalisar }: { escolhido: number | null; aoEscolher: (id: number) => void; aoAnalisar: (b: Bug) => void }) {
  const [filtro, setFiltro] = useState<StatusBug | "todos">("aberto")
  const lista = useCentral<BugResumo[]>(`bugs-${filtro}`, `/central/bugs?situacao=${filtro}`)
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
      <div className="grid content-start gap-3">
        <Select value={filtro} onValueChange={(v) => setFiltro(v as StatusBug | "todos")}>
          <SelectTrigger className="h-9 w-40" aria-label="Quais bugs"><SelectValue /></SelectTrigger>
          <SelectContent>
            {(["aberto", "resolvido", "ignorado"] as StatusBug[]).map((s) => <SelectItem key={s} value={s}>{NOMES_STATUS_BUG[s]}</SelectItem>)}
            <SelectItem value="todos">Todos</SelectItem>
          </SelectContent>
        </Select>
        {lista.isPending ? <Carregando /> : !lista.data?.length ? (
          <Vazio titulo="Nenhum bug">O rastreador registra aqui os erros 500 do servidor e os erros de tela do app, só com o código.</Vazio>
        ) : (
          <ul className="grid gap-2">
            {lista.data.map((b) => (
              <li key={b.id}>
                <button type="button" onClick={() => aoEscolher(b.id)} aria-current={escolhido === b.id}
                  className={cn("grid w-full gap-1 rounded-lg border bg-card p-3 text-left text-sm hover:bg-accent/40", escolhido === b.id && "border-foreground")}>
                  <span className="truncate font-medium">{b.titulo}</span>
                  <span className="text-xs text-muted-foreground">
                    {b.origem === "servidor" ? "Servidor" : "Tela"} · {b.ocorrencias}x · {fmt.pluralizar(b.empresas, "empresa", "empresas")} · {haQuanto(b.ultima_vez)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Card className="py-4">
        <CardContent className="px-4">
          {escolhido === null ? <p className="py-10 text-center text-sm text-muted-foreground">Escolha um bug para ver a pilha e onde aconteceu.</p>
            : <DetalheBug key={escolhido} id={escolhido} aoAnalisar={aoAnalisar} />}
        </CardContent>
      </Card>
    </div>
  )
}

// ---------- Mente pensante ----------

function MensagemDaMente({ m }: { m: ConversaMente["mensagens"][number] }) {
  if (m.papel === "ferramenta") return <li className="text-xs text-muted-foreground">↳ {m.texto}</li>
  if (m.papel === "arquivo") {
    const [nome, ...resto] = m.texto.split("\n")
    const conteudo = resto.join("\n")
    return (
      <li className="grid gap-1">
        <div className="flex items-center justify-between gap-2 text-xs font-medium">
          <span>Arquivo: {nome}</span>
          <Button size="sm" variant="ghost" className="h-7" onClick={() => navigator.clipboard.writeText(conteudo).then(() => toast.success("Copiado."))}><Clipboard /> Copiar</Button>
        </div>
        <pre className="max-h-96 overflow-auto rounded-md bg-muted p-3 font-mono text-xs">{conteudo}</pre>
      </li>
    )
  }
  const meu = m.papel === "operador"
  return (
    <li className={cn("flex max-w-[90%]", meu ? "justify-self-end" : "justify-self-start")}>
      <div className={cn("rounded-lg px-3 py-2 text-sm", meu ? "bg-primary text-primary-foreground" : "border bg-card")}>
        <p className={cn("mb-0.5 text-xs", meu ? "text-primary-foreground/70" : "text-muted-foreground")}>{meu ? "Você" : "Mente"} · {fmt.dataHora(m.criado_em)}</p>
        <p className="whitespace-pre-wrap">{m.texto}</p>
      </div>
    </li>
  )
}

function ConversaDaMente({ id }: { id: number }) {
  const qc = useQueryClient()
  const [texto, setTexto] = useState("")
  const fim = useRef<HTMLDivElement>(null)
  const consulta = useQuery({ queryKey: ["central", "mente", id], queryFn: () => api<ConversaMente>(`/central/mente/conversas/${id}`),
    refetchInterval: (q) => (q.state.data?.situacao === "pensando" ? 3_000 : false) })
  const atualizar = (c: ConversaMente) => { qc.setQueryData(["central", "mente", id], c); qc.invalidateQueries({ queryKey: ["central", "mente-lista"] }) }
  const enviar = useMutation({
    mutationFn: () => api<ConversaMente>(`/central/mente/conversas/${id}/mensagens`, { method: "POST", json: { texto } }),
    onSuccess: (c) => { atualizar(c); setTexto("") }, onError: fmt.notificarErro,
  })
  const parar = useMutation({ mutationFn: () => api(`/central/mente/conversas/${id}/parar`, { method: "POST" }), onError: fmt.notificarErro })
  const retomar = useMutation({ mutationFn: () => api<ConversaMente>(`/central/mente/conversas/${id}/retomar`, { method: "POST" }), onSuccess: atualizar, onError: fmt.notificarErro })
  const quantas = consulta.data?.mensagens.length ?? 0
  useEffect(() => {
    if (quantas > 0) fim.current?.scrollIntoView({ block: "end" })
  }, [quantas])
  if (consulta.isPending) return <Carregando />
  if (consulta.isError) return <ErroCarregar erro={consulta.error} />
  const c = consulta.data
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="min-w-0 flex-1 truncate text-base font-semibold">{c.titulo}</h2>
        {c.situacao === "pensando" && <Button size="sm" variant="outline" disabled={parar.isPending} onClick={() => parar.mutate()}><Square /> Parar</Button>}
        {c.situacao === "erro" && <Button size="sm" variant="outline" disabled={retomar.isPending} onClick={() => retomar.mutate()}><RefreshCw /> Retomar</Button>}
      </div>
      {c.erro && <p className="rounded-md border border-situacao-erro px-3 py-2 text-sm">{c.erro}</p>}
      <ol className="grid max-h-[60svh] gap-2 overflow-y-auto pr-1" aria-label="Conversa com a mente">
        {c.mensagens.map((m) => <MensagemDaMente key={m.id} m={m} />)}
        {c.situacao === "pensando" && <li className="text-sm text-muted-foreground" aria-live="polite">A mente está lendo o código e pensando...</li>}
        <div ref={fim} />
      </ol>
      <form onSubmit={(e) => { e.preventDefault(); if (texto.trim()) enviar.mutate() }} className="grid gap-2">
        <label htmlFor={`mente-${id}`} className="sr-only">Mensagem para a mente</label>
        <Textarea id={`mente-${id}`} rows={3} value={texto} maxLength={20000} onChange={(e) => setTexto(e.target.value)} disabled={c.situacao === "pensando"}
          placeholder={c.situacao === "pensando" ? "Espere a mente terminar (ou pare)..." : "Pergunte, peça um teste, peça para ajustar a correção..."} />
        <Button type="submit" className="justify-self-end" disabled={!texto.trim() || c.situacao === "pensando" || enviar.isPending} carregando={enviar.isPending}><Send /> Enviar</Button>
      </form>
    </div>
  )
}

function Mente({ configurada, escolhida, aoEscolher }: { configurada: boolean; escolhida: number | null; aoEscolher: (id: number | null) => void }) {
  const qc = useQueryClient()
  const lista = useCentral<ConversaMenteResumo[]>("mente-lista", "/central/mente/conversas", 15_000)
  const [texto, setTexto] = useState("")
  const nova = useMutation({
    mutationFn: () => api<ConversaMente>("/central/mente/conversas", { method: "POST", json: { texto } }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ["central", "mente-lista"] }); setTexto(""); aoEscolher(c.id) },
    onError: fmt.notificarErro,
  })
  if (!configurada) {
    return (
      <Card className="py-4"><CardContent className="grid gap-2 px-4 text-sm">
        <p className="flex items-center gap-2 font-medium"><Brain className="size-4" aria-hidden /> A mente pensante (Claude) ainda não está ligada</p>
        <ol className="list-decimal space-y-1 pl-5">
          <li>Crie uma chave na Anthropic e coloque em <code>ANTHROPIC_API_KEY</code> no <code>.env</code>.</li>
          <li>Rode <code>python -m app.cli mente-configurar</code> e copie os ids que ele mostrar para o <code>.env</code>.</li>
          <li>Para ela ler o código: <code>MENTE_REPOSITORIO</code> e um token do GitHub só de leitura em <code>MENTE_GITHUB_TOKEN</code>.</li>
          <li>Reinicie a API (<code>scripts/instalar-servicos.sh</code>).</li>
        </ol>
        <p className="text-muted-foreground">Ela só vê código e os bugs do rastreador: nunca chamados, empresas, IPs ou projetos.</p>
      </CardContent></Card>
    )
  }
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.6fr)]">
      <div className="grid content-start gap-3">
        <Button variant="outline" onClick={() => aoEscolher(null)}><MessageSquarePlus /> Nova conversa</Button>
        {!lista.data?.length ? <p className="text-sm text-muted-foreground">Nenhuma conversa ainda.</p> : (
          <ul className="grid gap-2">
            {lista.data.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => aoEscolher(c.id)} aria-current={escolhida === c.id}
                  className={cn("grid w-full gap-0.5 rounded-lg border bg-card p-3 text-left text-sm hover:bg-accent/40", escolhida === c.id && "border-foreground")}>
                  <span className="truncate font-medium">{c.titulo}</span>
                  <span className="text-xs text-muted-foreground">{c.situacao === "pensando" ? "pensando..." : c.situacao === "erro" ? "parou com erro" : "parada"} · {haQuanto(c.atualizada_em)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Card className="py-4"><CardContent className="px-4">
        {escolhida !== null ? <ConversaDaMente key={escolhida} id={escolhida} /> : (
          <form onSubmit={(e) => { e.preventDefault(); nova.mutate() }} className="grid gap-3">
            <p className="flex items-center gap-2 font-medium"><Brain className="size-4" aria-hidden /> Nova conversa com a mente</p>
            <p className="text-sm text-muted-foreground">Ela lê o código do METVO e os bugs do rastreador, investiga e deixa a correção como um diff para você aplicar. Cada conversa tem um teto de gasto.</p>
            <Textarea rows={5} value={texto} maxLength={20000} onChange={(e) => setTexto(e.target.value)} aria-label="Mensagem para a mente"
              placeholder="Ex.: o bug do exportar está acontecendo para várias empresas desde ontem. Ache a causa e proponha a correção com teste." />
            <Button type="submit" className="justify-self-end" disabled={!texto.trim() || nova.isPending} carregando={nova.isPending}><Send /> Começar</Button>
          </form>
        )}
      </CardContent></Card>
    </div>
  )
}

// ---------- IPs ----------

function Ips() {
  const ips = useCentral<IpPublico[]>("ips", "/central/ips", 30_000)
  if (ips.isPending) return <Carregando />
  if (ips.isError) return <ErroCarregar erro={ips.error} />
  if (!ips.data.length) return <Vazio titulo="Nenhum IP público nas últimas 24 h">Acessos de rede interna (localhost, 192.168...) não entram aqui.</Vazio>
  return (
    <Card className="py-0"><Table>
      <TableHeader><TableRow><TableHead>IP público</TableHead><TableHead>Onde</TableHead><TableHead>Empresas</TableHead>
        <TableHead className="text-right">Online</TableHead><TableHead className="text-right">Pessoas (24 h)</TableHead>
        <TableHead className="text-right">Erros (24 h)</TableHead><TableHead>Último acesso</TableHead></TableRow></TableHeader>
      <TableBody>
        {ips.data.map((i) => (
          <TableRow key={i.ip}>
            <TableCell className="font-mono text-sm">{i.ip}</TableCell>
            <TableCell>{local(i.cidade, i.estado, i.pais)}</TableCell>
            <TableCell>{i.empresas.join(", ") || "—"}</TableCell>
            <TableCell className="text-right tabular-nums">{i.pessoas_agora}</TableCell>
            <TableCell className="text-right tabular-nums">{i.pessoas_24h}</TableCell>
            <TableCell className={cn("text-right tabular-nums", i.erros_24h > 0 && "font-semibold text-situacao-erro")}>{i.erros_24h}</TableCell>
            <TableCell className="text-sm text-muted-foreground">{haQuanto(i.visto_em)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table></Card>
  )
}

// ---------- Página ----------

/** /central: só o operador. Layout próprio, separado do app dos clientes. Atualiza sozinha a cada 10 s. */
export function Central() {
  const { sair } = useAuth()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [aba, setAba] = useState("geral")
  const [bug, setBug] = useState<number | null>(null)
  const [conversa, setConversa] = useState<number | null>(null)
  const resumo = useCentral<ResumoCentral>("resumo", "/central/resumo")
  const atualizadoEm = useMemo(() => (resumo.dataUpdatedAt ? new Date(resumo.dataUpdatedAt) : null), [resumo.dataUpdatedAt])
  const analisar = useMutation({
    mutationFn: (b: Bug) => api<ConversaMente>("/central/mente/conversas", { method: "POST", json: {
      bug_id: b.id, texto: "Investigue este bug: ache a causa no código, proponha a correção mínima com um teste e grave o diff em correcao.patch." } }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ["central", "mente-lista"] }); setConversa(c.id); setAba("mente") },
    onError: fmt.notificarErro,
  })
  const abrirBug = (id: number) => { setBug(id); setAba("bugs") }
  return (
    <div className="min-h-svh bg-background">
      <header className="sticky top-0 z-[1000] bg-primary text-primary-foreground">
        <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-3 px-4">
          {/* No escuro o cabeçalho é Aqua: o bloco Aqua do logo vira Ocean Blue para não sumir. */}
          <Logo className="dark:[--logo-acento:#1f4b5d]" />
          <span className="text-lg font-extrabold tracking-tight">Central METVO</span>
          <span className="hidden items-center gap-1.5 text-xs text-primary-foreground/70 sm:flex" aria-live="polite">
            <Radio className={cn("size-3.5", resumo.isError ? "text-situacao-erro" : "text-marca")} aria-hidden />
            {resumo.isError ? "sem conexão com a API" : atualizadoEm ? `ao vivo · ${atualizadoEm.toLocaleTimeString("pt-BR")}` : "conectando..."}
          </span>
          <span className="flex-1" />
          <Button asChild variant="ghost" size="sm" className="text-primary-foreground hover:bg-primary-foreground/10 hover:text-primary-foreground">
            <Link to="/projetos"><ArrowLeft /> <span className="hidden sm:inline">Voltar ao METVO</span></Link>
          </Button>
          <Button variant="ghost" size="sm" className="text-primary-foreground hover:bg-primary-foreground/10 hover:text-primary-foreground"
            onClick={async () => { await sair(); navigate("/login") }}><LogOut /> <span className="hidden sm:inline">Sair</span></Button>
        </div>
      </header>
      <main className="mx-auto grid max-w-[1600px] gap-4 px-4 py-6">
        {resumo.isPending ? <Carregando /> : resumo.isError ? <ErroCarregar erro={resumo.error} /> : (
          <>
            {resumo.data.operador_ve_conteudo && (
              <p className="flex items-center gap-2 rounded-md border border-situacao-alerta px-3 py-2 text-sm">
                <AlertTriangle className="size-4 text-situacao-alerta" aria-hidden />
                Modo de testes: você ainda vê todos os projetos dos clientes. No lançamento, desligue <code>OPERADOR_VE_CONTEUDO</code> e o acesso passa a ser só com autorização.
              </p>
            )}
            <Indicadores r={resumo.data} />
            <Tabs value={aba} onValueChange={setAba}>
              <TabsList>
                <TabsTrigger value="geral"><MapPin /> Visão geral</TabsTrigger>
                <TabsTrigger value="chamados"><Headset /> Chamados{resumo.data.chamados_abertos ? ` (${resumo.data.chamados_abertos})` : ""}</TabsTrigger>
                <TabsTrigger value="bugs"><IconeBug /> Bugs{resumo.data.bugs_abertos ? ` (${resumo.data.bugs_abertos})` : ""}</TabsTrigger>
                <TabsTrigger value="mente"><Brain /> Mente</TabsTrigger>
                <TabsTrigger value="ips"><Globe /> IPs públicos</TabsTrigger>
              </TabsList>
              <TabsContent value="geral" className="mt-4"><VisaoGeral aoAbrirBug={abrirBug} /></TabsContent>
              <TabsContent value="chamados" className="mt-4"><Chamados operadorVeTudo={resumo.data.operador_ve_conteudo} aoAbrirBug={abrirBug} /></TabsContent>
              <TabsContent value="bugs" className="mt-4">
                <Bugs escolhido={bug} aoEscolher={setBug} aoAnalisar={(b) => (resumo.data.mente_configurada ? analisar.mutate(b) : setAba("mente"))} />
              </TabsContent>
              <TabsContent value="mente" className="mt-4"><Mente configurada={resumo.data.mente_configurada} escolhida={conversa} aoEscolher={setConversa} /></TabsContent>
              <TabsContent value="ips" className="mt-4"><Ips /></TabsContent>
            </Tabs>
          </>
        )}
      </main>
    </div>
  )
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  AlertTriangle, ArrowLeft, Clock, Cpu, Eye, Globe, Headset, KeyRound, LogOut, MapPin, Monitor, Plus, Radio, Ticket, Users,
} from "lucide-react"
import { lazy, Suspense, useMemo, useState, type FormEvent, type ReactNode } from "react"
import { Link, useNavigate } from "react-router"
import { toast } from "sonner"

import { Campo, Carregando, ErroCarregar, Vazio } from "@/components/comum"
import { Logo } from "@/components/Logo"
import { ConversaChamado, GravidadeBadge, Situacao, StatusChamadoBadge } from "@/components/suporte/comum"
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
  NOMES_CANAL, NOMES_GRAVIDADE, NOMES_STATUS_CHAMADO, local,
  type Agente, type Chamado, type ChamadoResumo, type Gravidade, type IpPublico, type Ocorrencia, type PessoaCurta,
  type PessoaOnline, type PontoMapa, type ResumoCentral, type StatusChamado,
} from "@/lib/tiposSuporte"
import { cn } from "@/lib/utils"

// O mapa (Leaflet) só é baixado quando a central abre.
const MapaAoVivo = lazy(() => import("@/components/suporte/MapaAoVivo"))

const AO_VIVO = 10_000

function useCentral<T>(chave: string, caminho: string, intervalo = AO_VIVO) {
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
      <Indicador titulo="Computadores" icone={Monitor} alerta={r.agentes_com_problema > 0}
        valor={<>{r.agentes_online}<span className="text-base font-medium text-muted-foreground">/{r.agentes_total}</span></>}
        detalhe={r.agentes_com_problema ? `${r.agentes_com_problema} com problema · ${r.agentes_desligados} desligados` : `${r.agentes_desligados} desligados`} />
      <Indicador titulo="Chamados abertos" icone={Ticket} alerta={r.chamados_criticos > 0} valor={r.chamados_abertos}
        detalhe={`${r.chamados_esperando_suporte} esperando você${r.chamados_criticos ? ` · ${r.chamados_criticos} críticos` : ""}`} />
      <Indicador titulo="Problemas (24 h)" icone={AlertTriangle} alerta={r.ocorrencias_24h > 0} valor={r.ocorrencias_24h}
        detalhe={`${fmt.pluralizar(r.empresas_ativas, "empresa ativa", "empresas ativas")}`} />
    </div>
  )
}

// ---------- Visão geral ----------

function Legenda() {
  const itens: [string, string][] = [["bg-situacao-ok", "Funcionando"], ["bg-situacao-alerta", "Alerta"], ["bg-situacao-erro", "Erro / problema"],
    ["bg-situacao-desligado", "Desligado"], ["bg-situacao-pessoas", "Pessoas online"]]
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Legenda do mapa">
      {itens.map(([classe, nome]) => <li key={nome} className="flex items-center gap-1.5"><span aria-hidden className={cn("size-2.5 rounded-full", classe)} />{nome}</li>)}
    </ul>
  )
}

function VisaoGeral({ resumo, aoAbrirChamados }: { resumo: ResumoCentral; aoAbrirChamados: () => void }) {
  const mapa = useCentral<PontoMapa[]>("mapa", "/central/mapa")
  const ocorrencias = useCentral<Ocorrencia[]>("ocorrencias", "/central/ocorrencias?limite=50")
  const online = useCentral<PessoaOnline[]>("online", "/central/pessoas-online")
  const [foco, setFoco] = useState<PontoMapa | null>(null)
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card className="gap-3 py-4">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 px-4">
          <CardTitle className="flex items-center gap-2 text-base"><MapPin className="size-4" aria-hidden /> Mapa ao vivo</CardTitle>
          <Legenda />
        </CardHeader>
        <CardContent className="grid gap-2 px-4">
          {!resumo.mapa_disponivel && (
            <p className="rounded-md bg-muted px-3 py-2 text-sm">A base de localização por IP não está instalada: rode <code>scripts/baixar-geoip.sh</code>.</p>
          )}
          <div className="h-[460px]">
            {mapa.isError ? <ErroCarregar erro={mapa.error} /> : (
              <Suspense fallback={<Carregando texto="Abrindo o mapa..." />}>
                <MapaAoVivo pontos={mapa.data ?? []} aoEscolher={setFoco} />
              </Suspense>
            )}
          </div>
          <p className="text-xs text-muted-foreground" aria-live="polite">
            {foco ? <>Selecionado: <strong>{foco.tipo === "pessoas" ? `${foco.quantidade} online em ${foco.rotulo}` : foco.rotulo}</strong>
              {foco.empresa_nome && ` · ${foco.empresa_nome}`}{foco.detalhe && ` · ${foco.detalhe}`}</>
              : "Cidades aproximadas pelo IP público (rede interna não aparece). Clique num ponto para ver os detalhes."}
          </p>
        </CardContent>
      </Card>
      <div className="grid content-start gap-4">
        <Card className="gap-2 py-4">
          <CardHeader className="px-4"><CardTitle className="flex items-center gap-2 text-base"><AlertTriangle className="size-4" aria-hidden /> Precisa de atenção</CardTitle></CardHeader>
          <CardContent className="px-4">
            {ocorrencias.isPending ? <Carregando /> : !ocorrencias.data?.length ? (
              <p className="text-sm text-muted-foreground">Nenhum problema em aberto.</p>
            ) : (
              <ul className="grid max-h-72 gap-2 overflow-y-auto text-sm">
                {ocorrencias.data.slice(0, 12).map((o) => (
                  <li key={o.id} className="rounded-md border p-2">
                    <p className="font-medium">{o.agente_nome ?? o.empresa_nome ?? "Plataforma"} <span className="font-normal text-muted-foreground">· {haQuanto(o.criado_em)}</span></p>
                    <p>{o.mensagem}</p>
                    <p className="text-xs text-muted-foreground">{local(o.cidade, o.estado, o.pais)}{o.ip ? ` · ${o.ip}` : ""}</p>
                  </li>
                ))}
              </ul>
            )}
            {resumo.chamados_esperando_suporte > 0 && (
              <Button variant="outline" size="sm" className="mt-3 w-full" onClick={aoAbrirChamados}>
                <Ticket /> {fmt.pluralizar(resumo.chamados_esperando_suporte, "chamado esperando", "chamados esperando")} você
              </Button>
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

// ---------- Chamados ----------

function RegistrarChamado({ aoFechar, aoCriar }: { aoFechar: () => void; aoCriar: (c: Chamado) => void }) {
  const qc = useQueryClient()
  const empresas = useQuery({ queryKey: ["empresas"], queryFn: () => api<Empresa[]>("/empresas") })
  const [empresa, setEmpresa] = useState("")
  const [pessoa, setPessoa] = useState("ninguem")
  const [canal, setCanal] = useState("sac")
  const [titulo, setTitulo] = useState("")
  const [descricao, setDescricao] = useState("")
  const [gravidade, setGravidade] = useState<Gravidade>("media")
  const pessoas = useQuery({ queryKey: ["central", "pessoas", empresa], enabled: !!empresa,
    queryFn: () => api<PessoaCurta[]>(`/central/empresas/${empresa}/pessoas`) })
  const criar = useMutation({
    mutationFn: () => api<Chamado>("/central/chamados", { method: "POST", json: {
      empresa_id: Number(empresa), aberto_por_id: pessoa === "ninguem" ? null : Number(pessoa), canal, titulo: titulo.trim(),
      descricao: descricao.trim(), gravidade } }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ["central"] }); toast.success("Chamado registrado."); aoCriar(c) },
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
            <DialogTitle>Registrar chamado</DialogTitle>
            <DialogDescription>Para o que chegou pelo SAC, e-mail ou telefone. A pessoa acompanha pelo app, em Suporte.</DialogDescription>
          </DialogHeader>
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
            <Textarea id="sac-descricao" required rows={4} maxLength={5000} value={descricao} onChange={(e) => setDescricao(e.target.value)} />
          </Campo>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" carregando={criar.isPending} disabled={criar.isPending}>Registrar</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function ComputadorDoChamado({ chamado, agentes }: { chamado: Chamado; agentes: Agente[] }) {
  const qc = useQueryClient()
  const daEmpresa = agentes.filter((a) => a.empresa_id === chamado.empresa_id && a.situacao !== "revogado")
  const ligado = daEmpresa.find((a) => a.id === chamado.agente_id)
  const ligar = useMutation({
    mutationFn: (agente_id: number | null) => api<Chamado>(`/central/chamados/${chamado.id}`, { method: "PATCH", json: { agente_id } }),
    onSuccess: (c) => qc.setQueryData(["central", "chamado", c.id], c),
    onError: fmt.notificarErro,
  })
  return (
    <div className="grid gap-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 font-medium"><Monitor className="size-4" aria-hidden /> Computador</p>
        <Select value={chamado.agente_id ? String(chamado.agente_id) : "nenhum"} onValueChange={(v) => ligar.mutate(v === "nenhum" ? null : Number(v))}>
          <SelectTrigger className="h-8 w-56" aria-label="Computador do chamado"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="nenhum">Nenhum ligado ao chamado</SelectItem>
            {daEmpresa.map((a) => <SelectItem key={a.id} value={String(a.id)}>{a.nome}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      {ligado ? (
        <div className="grid gap-1">
          <Situacao situacao={ligado.situacao} />
          <p className="text-muted-foreground">{ligado.sistema} · agente {ligado.versao} · {local(ligado.cidade, ligado.estado, ligado.pais)} · visto {haQuanto(ligado.visto_em)}</p>
          <Metricas agente={ligado} />
          {ligado.ultimo_erro && <p className="text-situacao-erro">{ligado.ultimo_erro}</p>}
        </div>
      ) : daEmpresa.length === 0 ? <p className="text-muted-foreground">A empresa ainda não instalou o agente em nenhum computador.</p> : null}
    </div>
  )
}

function Metricas({ agente }: { agente: Agente }) {
  const m = agente.metricas ?? {}
  const pct = (v?: number) => (v === undefined ? "—" : `${Math.round(v)}%`)
  return (
    <p className="flex flex-wrap gap-x-3 text-xs tabular-nums">
      <span>CPU {pct(m.cpu_pct)}</span><span>Memória {pct(m.memoria_pct)}</span><span>Disco {pct(m.disco_pct)}</span>
      <span>Até o OMPY {m.latencia_ms === undefined ? "—" : `${Math.round(m.latencia_ms)} ms`}</span>
    </p>
  )
}

function DetalheChamadoSuporte({ id, agentes, operadorVeTudo }: { id: number; agentes: Agente[]; operadorVeTudo: boolean }) {
  const qc = useQueryClient()
  const consulta = useQuery({ queryKey: ["central", "chamado", id], queryFn: () => api<Chamado>(`/central/chamados/${id}`), refetchInterval: 15_000 })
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
      <ConversaChamado chamado={c} lado="suporte" enviando={responder.isPending} aoResponder={(t) => responder.mutateAsync(t)} extra={
        <>
          <ComputadorDoChamado chamado={c} agentes={agentes} />
          {c.projeto_id && (
            <div className="grid gap-2 rounded-lg border p-3 text-sm">
              <p className="flex items-center gap-2 font-medium"><Eye className="size-4" aria-hidden /> Projeto do chamado</p>
              {ativo ? (
                <>
                  <p>O cliente liberou a visualização de <strong>{c.projeto_nome ?? `projeto nº ${c.projeto_id}`}</strong> até {fmt.dataHora(ativo.expira_em!)}
                    {ativo.autorizado_por_nome ? ` (${ativo.autorizado_por_nome})` : ""}. Só leitura; cada entrada fica no histórico do projeto.</p>
                  <Button asChild size="sm" className="justify-self-start"><Link to={`/projetos/${c.projeto_id}`} target="_blank"><Eye /> Abrir o projeto (só ver)</Link></Button>
                </>
              ) : pedido ? (
                <p className="text-muted-foreground">Pedido enviado em {fmt.dataHora(pedido.pedido_em)}. Esperando quem edita o projeto autorizar.</p>
              ) : (
                <>
                  <p className="text-muted-foreground">
                    {operadorVeTudo ? "Modo de testes: você ainda vê todos os projetos. No lançamento, só com autorização." : "Você não vê o projeto sem a autorização do cliente."}
                  </p>
                  <Button size="sm" variant="outline" className="justify-self-start" disabled={pedir.isPending} onClick={() => pedir.mutate(c.projeto_id!)}>
                    <KeyRound /> Pedir para ver o projeto
                  </Button>
                </>
              )}
            </div>
          )}
        </>
      } />
    </div>
  )
}

function Chamados({ operadorVeTudo }: { operadorVeTudo: boolean }) {
  const [filtro, setFiltro] = useState("abertos")
  const [escolhido, setEscolhido] = useState<number | null>(null)
  const [registrando, setRegistrando] = useState(false)
  const lista = useCentral<ChamadoResumo[]>(`chamados-${filtro}`, `/central/chamados?situacao=${filtro}`, 20_000)
  const agentes = useCentral<Agente[]>("agentes", "/central/agentes")
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
      <div className="grid content-start gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={filtro} onValueChange={setFiltro}>
            <SelectTrigger className="h-9 w-40" aria-label="Quais chamados"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="abertos">Em aberto</SelectItem><SelectItem value="resolvidos">Resolvidos</SelectItem><SelectItem value="todos">Todos</SelectItem></SelectContent>
          </Select>
          <Button size="sm" className="ml-auto" onClick={() => setRegistrando(true)}><Plus /> Registrar (SAC)</Button>
        </div>
        {lista.isPending ? <Carregando /> : lista.isError ? <ErroCarregar erro={lista.error} /> : !lista.data.length ? (
          <Vazio titulo="Nenhum chamado">Os chamados abertos pelos clientes no app (em Suporte) e os do SAC aparecem aqui.</Vazio>
        ) : (
          <ul className="grid gap-2">
            {lista.data.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => setEscolhido(c.id)} aria-current={escolhido === c.id}
                  className={cn("grid w-full gap-1 rounded-lg border bg-card p-3 text-left text-sm transition-colors hover:bg-accent/40",
                    escolhido === c.id && "border-foreground")}>
                  <span className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate font-medium">{c.titulo}</span><GravidadeBadge gravidade={c.gravidade} /></span>
                  <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <StatusChamadoBadge status={c.status} /> {c.empresa_nome} · {haQuanto(c.atualizado_em)} · {fmt.pluralizar(c.mensagens, "mensagem", "mensagens")}
                    {c.acesso_ativo && <Badge variant="outline"><Eye /> projeto liberado</Badge>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Card className="py-4">
        <CardContent className="px-4">
          {escolhido === null ? <p className="py-10 text-center text-sm text-muted-foreground">Escolha um chamado para ver a conversa.</p>
            : <DetalheChamadoSuporte key={escolhido} id={escolhido} agentes={agentes.data ?? []} operadorVeTudo={operadorVeTudo} />}
        </CardContent>
      </Card>
      {registrando && <RegistrarChamado aoFechar={() => setRegistrando(false)} aoCriar={(c) => { setRegistrando(false); setEscolhido(c.id) }} />}
    </div>
  )
}

// ---------- Computadores, IPs, ocorrências ----------

function CodigoInstalacao() {
  const empresas = useQuery({ queryKey: ["empresas"], queryFn: () => api<Empresa[]>("/empresas") })
  const [empresa, setEmpresa] = useState("")
  const [codigo, setCodigo] = useState<string | null>(null)
  const gerar = useMutation({
    mutationFn: () => api<{ codigo: string }>(`/central/empresas/${empresa}/codigo-agente`, { method: "POST" }),
    onSuccess: (r) => setCodigo(r.codigo),
    onError: fmt.notificarErro,
  })
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select value={empresa} onValueChange={setEmpresa}>
        <SelectTrigger className="h-9 w-56" aria-label="Empresa do código"><SelectValue placeholder="Empresa" /></SelectTrigger>
        <SelectContent>{empresas.data?.map((e) => <SelectItem key={e.id} value={String(e.id)}>{e.nome}</SelectItem>)}</SelectContent>
      </Select>
      <Button size="sm" variant="outline" disabled={!empresa || gerar.isPending}
        onClick={() => window.confirm("Gerar um código novo? O anterior deixa de valer (os computadores já instalados continuam).") && gerar.mutate()}>
        <KeyRound /> Gerar código de instalação
      </Button>
      <Dialog open={codigo !== null} onOpenChange={(abrir) => !abrir && setCodigo(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Código de instalação</DialogTitle>
            <DialogDescription>Só aparece agora. O TI da empresa usa para instalar o agente (agente/README.md).</DialogDescription>
          </DialogHeader>
          <p className="rounded-md bg-muted p-3 text-center font-mono text-lg tracking-wider select-all">{codigo}</p>
        </DialogContent>
      </Dialog>
    </div>
  )
}

function Computadores() {
  const agentes = useCentral<Agente[]>("agentes", "/central/agentes")
  return (
    <div className="grid gap-3">
      <CodigoInstalacao />
      {agentes.isPending ? <Carregando /> : agentes.isError ? <ErroCarregar erro={agentes.error} /> : !agentes.data.length ? (
        <Vazio titulo="Nenhum computador com o agente">Gere o código de instalação de uma empresa e instale o agente (agente/README.md).</Vazio>
      ) : (
        <Card className="py-0"><Table>
          <TableHeader><TableRow>
            <TableHead>Situação</TableHead><TableHead>Computador</TableHead><TableHead>Empresa</TableHead><TableHead>Onde</TableHead>
            <TableHead>Saúde</TableHead><TableHead>Visto</TableHead>
          </TableRow></TableHeader>
          <TableBody>
            {agentes.data.map((a) => (
              <TableRow key={a.id}>
                <TableCell><Situacao situacao={a.situacao} /></TableCell>
                <TableCell><p className="font-medium">{a.nome}</p><p className="text-xs text-muted-foreground">{a.sistema} · agente {a.versao}</p></TableCell>
                <TableCell>{a.empresa_nome}</TableCell>
                <TableCell><p>{local(a.cidade, a.estado, a.pais)}</p><p className="font-mono text-xs text-muted-foreground">{a.ip ?? "—"}</p></TableCell>
                <TableCell className="max-w-72"><Metricas agente={a} />{a.ultimo_erro && a.situacao !== "ok" && <p className="truncate text-xs text-situacao-erro" title={a.ultimo_erro}>{a.ultimo_erro}</p>}</TableCell>
                <TableCell className="text-sm text-muted-foreground">{haQuanto(a.visto_em)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table></Card>
      )}
    </div>
  )
}

function Ips() {
  const ips = useCentral<IpPublico[]>("ips", "/central/ips", 30_000)
  if (ips.isPending) return <Carregando />
  if (ips.isError) return <ErroCarregar erro={ips.error} />
  if (!ips.data.length) return <Vazio titulo="Nenhum IP público nas últimas 24 h">Acessos de rede interna (localhost, 192.168...) não entram aqui.</Vazio>
  return (
    <Card className="py-0"><Table>
      <TableHeader><TableRow><TableHead>IP público</TableHead><TableHead>Onde</TableHead><TableHead>Empresas</TableHead>
        <TableHead className="text-right">Online</TableHead><TableHead className="text-right">Pessoas (24 h)</TableHead>
        <TableHead className="text-right">Computadores</TableHead><TableHead>Último acesso</TableHead></TableRow></TableHeader>
      <TableBody>
        {ips.data.map((i) => (
          <TableRow key={i.ip}>
            <TableCell className="font-mono text-sm">{i.ip}</TableCell>
            <TableCell>{local(i.cidade, i.estado, i.pais)}</TableCell>
            <TableCell>{i.empresas.join(", ") || "—"}</TableCell>
            <TableCell className="text-right tabular-nums">{i.pessoas_agora}</TableCell>
            <TableCell className="text-right tabular-nums">{i.pessoas_24h}</TableCell>
            <TableCell className="text-right tabular-nums">{i.agentes}</TableCell>
            <TableCell className="text-sm text-muted-foreground">{haQuanto(i.visto_em)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table></Card>
  )
}

const NOMES_ORIGEM = { agente: "Computador", servidor: "Servidor", app: "Tela do app" } as const

function Ocorrencias() {
  const qc = useQueryClient()
  const [abertas, setAbertas] = useState(true)
  const lista = useCentral<Ocorrencia[]>(`ocorrencias-${abertas}`, `/central/ocorrencias?abertas=${abertas}&limite=300`)
  const resolver = useMutation({
    mutationFn: (id: number) => api(`/central/ocorrencias/${id}/resolver`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["central"] }),
    onError: fmt.notificarErro,
  })
  return (
    <div className="grid gap-3">
      <Select value={abertas ? "abertas" : "todas"} onValueChange={(v) => setAbertas(v === "abertas")}>
        <SelectTrigger className="h-9 w-40" aria-label="Quais problemas"><SelectValue /></SelectTrigger>
        <SelectContent><SelectItem value="abertas">Em aberto</SelectItem><SelectItem value="todas">Todas</SelectItem></SelectContent>
      </Select>
      {lista.isPending ? <Carregando /> : !lista.data?.length ? <Vazio titulo="Nenhum problema">Erros dos computadores, do servidor e das telas aparecem aqui, com o local.</Vazio> : (
        <Card className="py-0"><Table>
          <TableHeader><TableRow><TableHead>Quando</TableHead><TableHead>Origem</TableHead><TableHead>O que houve</TableHead>
            <TableHead>Quem / onde</TableHead><TableHead /></TableRow></TableHeader>
          <TableBody>
            {lista.data.map((o) => (
              <TableRow key={o.id} className={cn(o.resolvida_em && "opacity-60")}>
                <TableCell className="text-sm whitespace-nowrap">{fmt.dataHora(o.criado_em)}</TableCell>
                <TableCell>{NOMES_ORIGEM[o.origem]}</TableCell>
                <TableCell className="max-w-96"><p className="truncate" title={o.mensagem}>{o.mensagem}</p>{o.rota && <p className="font-mono text-xs text-muted-foreground">{o.rota}</p>}</TableCell>
                <TableCell><p>{o.agente_nome ?? o.empresa_nome ?? "—"}</p><p className="text-xs text-muted-foreground">{local(o.cidade, o.estado, o.pais)}{o.ip ? ` · ${o.ip}` : ""}</p></TableCell>
                <TableCell className="text-right">
                  {!o.resolvida_em && <Button size="sm" variant="ghost" disabled={resolver.isPending} onClick={() => resolver.mutate(o.id)}>Resolvido</Button>}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table></Card>
      )}
    </div>
  )
}

// ---------- Página ----------

/** /central: só o operador. Layout próprio, separado do app dos clientes. Atualiza sozinha a cada 10 s. */
export function Central() {
  const { sair } = useAuth()
  const navigate = useNavigate()
  const [aba, setAba] = useState("geral")
  const resumo = useCentral<ResumoCentral>("resumo", "/central/resumo")
  const atualizadoEm = useMemo(() => (resumo.dataUpdatedAt ? new Date(resumo.dataUpdatedAt) : null), [resumo.dataUpdatedAt])
  return (
    <div className="min-h-svh bg-background">
      <header className="sticky top-0 z-[1000] bg-primary text-primary-foreground">
        <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-3 px-4">
          <Logo />
          <span className="text-lg font-extrabold tracking-tight">Central OMPY</span>
          <span className="hidden items-center gap-1.5 text-xs text-primary-foreground/70 sm:flex" aria-live="polite">
            <Radio className={cn("size-3.5", resumo.isError ? "text-situacao-erro" : "text-marca")} aria-hidden />
            {resumo.isError ? "sem conexão com a API" : atualizadoEm ? `ao vivo · ${atualizadoEm.toLocaleTimeString("pt-BR")}` : "conectando..."}
          </span>
          <span className="flex-1" />
          <Button asChild variant="ghost" size="sm" className="text-primary-foreground hover:bg-primary-foreground/10 hover:text-primary-foreground">
            <Link to="/projetos"><ArrowLeft /> <span className="hidden sm:inline">Voltar ao OMPY</span></Link>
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
                <TabsTrigger value="computadores"><Cpu /> Computadores</TabsTrigger>
                <TabsTrigger value="ips"><Globe /> IPs públicos</TabsTrigger>
                <TabsTrigger value="problemas"><AlertTriangle /> Problemas</TabsTrigger>
              </TabsList>
              <TabsContent value="geral" className="mt-4"><VisaoGeral resumo={resumo.data} aoAbrirChamados={() => setAba("chamados")} /></TabsContent>
              <TabsContent value="chamados" className="mt-4"><Chamados operadorVeTudo={resumo.data.operador_ve_conteudo} /></TabsContent>
              <TabsContent value="computadores" className="mt-4"><Computadores /></TabsContent>
              <TabsContent value="ips" className="mt-4"><Ips /></TabsContent>
              <TabsContent value="problemas" className="mt-4"><Ocorrencias /></TabsContent>
            </Tabs>
          </>
        )}
      </main>
    </div>
  )
}

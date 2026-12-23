import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Check, Pencil, Plus, ShieldCheck, Trash2, UserPlus, X } from "lucide-react"
import { useState, type FormEvent } from "react"
import { toast } from "sonner"

import { SENHA_MIN } from "@/components/AlterarSenha"
import { Cabecalho, Campo, Carregando, ErroCarregar, NOMES_PAPEL_USUARIO, Vazio } from "@/components/comum"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api } from "@/lib/api"
import { useUsuario } from "@/lib/auth"
import * as fmt from "@/lib/formato"
import type { AreaComContagem, PapelNaEmpresa, PessoaEmpresa } from "@/lib/tipos"

const CARGOS: { valor: PapelNaEmpresa; nome: string; detalhe: string }[] = [
  { valor: "membro", nome: "Membro", detalhe: "Vê os projetos das suas áreas e participa dos que for convidado" },
  { valor: "gerente", nome: "PMO", detalhe: "Cria projetos nas suas áreas e convida as pessoas" },
  { valor: "acessos", nome: "TI/RH (acessos)", detalhe: "Aprova contas e cuida das áreas; não vê projetos" },
]

function usePessoas() {
  return useQuery({ queryKey: ["acessos", "pessoas"], queryFn: () => api<PessoaEmpresa[]>("/acessos/pessoas") })
}

function useAreas() {
  return useQuery({ queryKey: ["acessos", "areas"], queryFn: () => api<AreaComContagem[]>("/acessos/areas") })
}

function useAtualizar() {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: ["acessos"] })
}

/** Escolha de cargo e áreas (aprovar, criar e editar pessoa). */
function CargoEAreas({ areas, cargo, setCargo, marcadas, setMarcadas }: {
  areas: AreaComContagem[]
  cargo: PapelNaEmpresa
  setCargo: (c: PapelNaEmpresa) => void
  marcadas: number[]
  setMarcadas: (ids: number[]) => void
}) {
  return (
    <>
      <Campo label="Cargo">
        <Select value={cargo} onValueChange={(v) => setCargo(v as PapelNaEmpresa)}>
          <SelectTrigger className="w-full" aria-label="Cargo"><SelectValue /></SelectTrigger>
          <SelectContent>
            {CARGOS.map((c) => <SelectItem key={c.valor} value={c.valor}>{c.nome}</SelectItem>)}
          </SelectContent>
        </Select>
        <p className="text-xs text-muted-foreground">{CARGOS.find((c) => c.valor === cargo)?.detalhe}</p>
      </Campo>
      <fieldset className="grid gap-1.5">
        <legend className="mb-1 text-sm font-medium">Áreas</legend>
        {areas.length === 0 ? (
          <p className="text-xs text-muted-foreground">Nenhuma área criada ainda (aba Áreas).</p>
        ) : areas.map((a) => (
          <label key={a.id} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={marcadas.includes(a.id)}
              onChange={(e) => setMarcadas(e.target.checked ? [...marcadas, a.id] : marcadas.filter((id) => id !== a.id))} />
            {a.nome}
          </label>
        ))}
      </fieldset>
    </>
  )
}

function Pendentes({ pessoas, areas }: { pessoas: PessoaEmpresa[]; areas: AreaComContagem[] }) {
  const pendentes = pessoas.filter((p) => p.aguardando_aprovacao)
  if (pendentes.length === 0) {
    return <Vazio titulo="Nenhum pedido esperando">Quando alguém criar a conta com o CNPJ da empresa, o pedido aparece aqui.</Vazio>
  }
  return <div className="grid gap-4 md:grid-cols-2">{pendentes.map((p) => <Pedido key={p.id} pessoa={p} areas={areas} />)}</div>
}

function Pedido({ pessoa, areas }: { pessoa: PessoaEmpresa; areas: AreaComContagem[] }) {
  const atualizar = useAtualizar()
  const [cargo, setCargo] = useState<PapelNaEmpresa>("membro")
  const [marcadas, setMarcadas] = useState<number[]>([])
  const aprovar = useMutation({
    mutationFn: () => api(`/acessos/pessoas/${pessoa.id}/aprovar`, { method: "POST", json: { papel: cargo, area_ids: marcadas } }),
    onSuccess: () => {
      atualizar()
      toast.success(`${pessoa.nome} aprovado(a). A pessoa recebe um e-mail avisando.`)
    },
    onError: fmt.notificarErro,
  })
  const recusar = useMutation({
    mutationFn: () => api(`/acessos/pessoas/${pessoa.id}/recusar`, { method: "DELETE" }),
    onSuccess: () => {
      atualizar()
      toast.success("Pedido recusado.")
    },
    onError: fmt.notificarErro,
  })
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{pessoa.nome}</CardTitle>
        <CardDescription>{pessoa.email} · pediu em {fmt.dataHora(pessoa.criado_em)}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <CargoEAreas areas={areas} cargo={cargo} setCargo={setCargo} marcadas={marcadas} setMarcadas={setMarcadas} />
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="outline" size="sm" carregando={recusar.isPending} disabled={aprovar.isPending || recusar.isPending}
            onClick={() => window.confirm(`Recusar o pedido de ${pessoa.nome}? A conta pendente é apagada.`) && recusar.mutate()}>
            <X /> Recusar
          </Button>
          <Button size="sm" carregando={aprovar.isPending} disabled={aprovar.isPending || recusar.isPending} onClick={() => aprovar.mutate()}>
            <Check /> Aprovar
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}

function Pessoas({ pessoas, areas }: { pessoas: PessoaEmpresa[]; areas: AreaComContagem[] }) {
  const [editando, setEditando] = useState<PessoaEmpresa | null>(null)
  const [criando, setCriando] = useState(false)
  const aprovadas = pessoas.filter((p) => !p.aguardando_aprovacao)
  return (
    <Card className="gap-0 py-0">
      <CardHeader className="flex flex-row items-center justify-between border-b py-4">
        <CardTitle className="text-base">Pessoas da empresa</CardTitle>
        <Button size="sm" variant="outline" onClick={() => setCriando(true)}><UserPlus /> Nova conta</Button>
      </CardHeader>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="pl-6">Pessoa</TableHead>
            <TableHead>Cargo</TableHead>
            <TableHead>Áreas</TableHead>
            <TableHead>Situação</TableHead>
            <TableHead className="w-16 pr-6"><span className="sr-only">Ações</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {aprovadas.map((p) => (
            <TableRow key={p.id}>
              <TableCell className="pl-6">{p.nome}<span className="block text-xs text-muted-foreground">{p.email}</span></TableCell>
              <TableCell>{NOMES_PAPEL_USUARIO[p.papel]}</TableCell>
              <TableCell>
                <div className="flex flex-wrap gap-1">
                  {p.areas.length ? p.areas.map((a) => <Badge key={a.id} variant="outline">{a.nome}</Badge>) : <span className="text-muted-foreground">—</span>}
                </div>
              </TableCell>
              <TableCell>{p.ativo ? "Ativa" : <span className="text-destructive">Desativada</span>}</TableCell>
              <TableCell className="pr-6">
                <Button variant="ghost" size="icon-sm" aria-label={`Editar ${p.nome}`} onClick={() => setEditando(p)}><Pencil /></Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {editando && <EditarPessoa pessoa={editando} areas={areas} aoFechar={() => setEditando(null)} />}
      {criando && <NovaConta areas={areas} aoFechar={() => setCriando(false)} />}
    </Card>
  )
}

function EditarPessoa({ pessoa, areas, aoFechar }: { pessoa: PessoaEmpresa; areas: AreaComContagem[]; aoFechar: () => void }) {
  const atualizar = useAtualizar()
  const [cargo, setCargo] = useState<PapelNaEmpresa>(pessoa.papel === "admin" ? "membro" : pessoa.papel)
  const [marcadas, setMarcadas] = useState(pessoa.areas.map((a) => a.id))
  const [ativo, setAtivo] = useState(pessoa.ativo)
  const salvar = useMutation({
    mutationFn: () => api(`/acessos/pessoas/${pessoa.id}`, { method: "PATCH", json: { papel: cargo, area_ids: marcadas, ativo } }),
    onSuccess: () => {
      atualizar()
      toast.success("Acesso atualizado.")
      aoFechar()
    },
    onError: fmt.notificarErro,
  })
  return (
    <Dialog open onOpenChange={(abrir) => !abrir && aoFechar()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{pessoa.nome}</DialogTitle>
          <DialogDescription>{pessoa.email}</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4">
          <CargoEAreas areas={areas} cargo={cargo} setCargo={setCargo} marcadas={marcadas} setMarcadas={setMarcadas} />
          <label className="flex items-start gap-2 rounded-md border px-3 py-2 text-sm">
            <input type="checkbox" className="mt-0.5" checked={!ativo} onChange={(e) => setAtivo(!e.target.checked)} />
            <span>Desativar acesso<span className="block text-xs text-muted-foreground">Saiu da empresa: a pessoa perde o acesso na hora.</span></span>
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={aoFechar}>Cancelar</Button>
          <Button carregando={salvar.isPending} disabled={salvar.isPending} onClick={() => salvar.mutate()}>Salvar</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function NovaConta({ areas, aoFechar }: { areas: AreaComContagem[]; aoFechar: () => void }) {
  const atualizar = useAtualizar()
  const [nome, setNome] = useState("")
  const [email, setEmail] = useState("")
  const [senha, setSenha] = useState("")
  const [cargo, setCargo] = useState<PapelNaEmpresa>("membro")
  const [marcadas, setMarcadas] = useState<number[]>([])
  const criar = useMutation({
    mutationFn: () => api("/acessos/pessoas", {
      method: "POST", json: { nome: nome.trim(), email: email.trim(), senha_provisoria: senha, papel: cargo, area_ids: marcadas },
    }),
    onSuccess: () => {
      atualizar()
      toast.success("Conta criada. Passe a senha provisória à pessoa: ela troca no primeiro acesso.")
      aoFechar()
    },
    onError: fmt.notificarErro,
  })
  function enviar(e: FormEvent) {
    e.preventDefault()
    criar.mutate()
  }
  return (
    <Dialog open onOpenChange={(abrir) => !abrir && aoFechar()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-md">
        <form onSubmit={enviar} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Nova conta</DialogTitle>
            <DialogDescription>Já aprovada, com senha provisória: a pessoa escolhe a própria senha no primeiro acesso.</DialogDescription>
          </DialogHeader>
          <Campo label="Nome" htmlFor="n-nome"><Input id="n-nome" required minLength={2} value={nome} onChange={(e) => setNome(e.target.value)} /></Campo>
          <Campo label="E-mail da empresa" htmlFor="n-email"><Input id="n-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Campo>
          <Campo label="Senha provisória" htmlFor="n-senha" dica={`Mínimo de ${SENHA_MIN} caracteres; evite sequências e palavras comuns.`}>
            <Input id="n-senha" required minLength={SENHA_MIN} value={senha} onChange={(e) => setSenha(e.target.value)} />
          </Campo>
          <CargoEAreas areas={areas} cargo={cargo} setCargo={setCargo} marcadas={marcadas} setMarcadas={setMarcadas} />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" carregando={criar.isPending} disabled={criar.isPending}>Criar conta</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function Areas({ areas }: { areas: AreaComContagem[] }) {
  const atualizar = useAtualizar()
  const [nova, setNova] = useState("")
  const criar = useMutation({
    mutationFn: () => api("/acessos/areas", { method: "POST", json: { nome: nova.trim() } }),
    onSuccess: () => {
      atualizar()
      setNova("")
      toast.success("Área criada.")
    },
    onError: fmt.notificarErro,
  })
  const renomear = useMutation({
    mutationFn: ({ id, nome }: { id: number; nome: string }) => api(`/acessos/areas/${id}`, { method: "PATCH", json: { nome } }),
    onSuccess: () => {
      atualizar()
      toast.success("Área renomeada.")
    },
    onError: fmt.notificarErro,
  })
  const excluir = useMutation({
    mutationFn: (id: number) => api(`/acessos/areas/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      atualizar()
      toast.success("Área excluída.")
    },
    onError: fmt.notificarErro,
  })
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Áreas da empresa</CardTitle>
        <CardDescription>
          Cada área (ex.: PMO de TI, PMO de ADM) só enxerga os próprios projetos. Para ver um projeto de outra área, a pessoa
          precisa ser convidada para ele.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (nova.trim().length >= 2) criar.mutate() }}>
          <Input aria-label="Nome da nova área" placeholder="Ex.: PMO de TI" value={nova} maxLength={100} onChange={(e) => setNova(e.target.value)} />
          <Button type="submit" variant="outline" carregando={criar.isPending} disabled={nova.trim().length < 2 || criar.isPending}><Plus /> Área</Button>
        </form>
        {areas.length === 0 ? <p className="text-sm text-muted-foreground">Nenhuma área ainda.</p> : (
          <ul className="grid gap-2">
            {areas.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                <span>
                  <span className="font-medium">{a.nome}</span>
                  <span className="block text-xs text-muted-foreground">
                    {fmt.pluralizar(a.pessoas, "pessoa", "pessoas")} · {fmt.pluralizar(a.projetos, "projeto", "projetos")}
                  </span>
                </span>
                <span className="flex gap-1">
                  <Button variant="ghost" size="icon-sm" aria-label={`Renomear ${a.nome}`}
                    onClick={() => { const nome = window.prompt("Novo nome da área", a.nome)?.trim(); if (nome && nome !== a.nome) renomear.mutate({ id: a.id, nome }) }}>
                    <Pencil />
                  </Button>
                  <Button variant="ghost" size="icon-sm" aria-label={`Excluir ${a.nome}`} disabled={a.projetos > 0}
                    title={a.projetos > 0 ? "Tem projetos: não dá para excluir" : undefined}
                    onClick={() => window.confirm(`Excluir a área “${a.nome}”? As pessoas saem dela.`) && excluir.mutate(a.id)}>
                    <Trash2 />
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

/**
 * Portal de acessos do TI/RH da empresa: aprova as contas, cuida das áreas e de quem é PMO, e desativa quem sai.
 * Daqui não se vê nenhum projeto (só nomes de áreas e quantidades).
 */
/** Plano da empresa e quantas vagas ainda há (conta ativa e aprovada ocupa vaga; pedido pendente, não). */
function UsoDoPlano({ pessoas }: { pessoas: PessoaEmpresa[] }) {
  const { empresa } = useUsuario()
  if (!empresa) return null
  const ativas = pessoas.filter((p) => p.ativo && !p.aguardando_aprovacao).length
  const limite = empresa.limite_pessoas
  const cheio = limite !== null && ativas >= limite
  return (
    <p className={`mb-4 rounded-lg border px-4 py-3 text-sm ${cheio ? "border-amber-500/50 bg-amber-500/10" : "bg-muted/40"}`}>
      <span className="font-medium">Plano {empresa.plano_nome}</span>
      {": "}
      {limite === null
        ? `${fmt.pluralizar(ativas, "pessoa", "pessoas")} com acesso, sem limite.`
        : `${ativas} de ${limite} pessoas com acesso.`}
      {cheio && " O plano está cheio: para aprovar alguém, desative quem saiu ou fale com o METVO para mudar de plano."}
    </p>
  )
}

export function Acessos() {
  const pessoas = usePessoas()
  const areas = useAreas()
  if (pessoas.isPending || areas.isPending) return <Carregando />
  if (pessoas.isError) return <ErroCarregar erro={pessoas.error} />
  if (areas.isError) return <ErroCarregar erro={areas.error} />
  const pendentes = pessoas.data.filter((p) => p.aguardando_aprovacao).length
  return (
    <>
      <Cabecalho titulo="Acessos" descricao="Quem entra no METVO da empresa, em quais áreas e com qual cargo. Daqui não se vê nenhum projeto." />
      <p className="mb-4 flex items-center gap-2 rounded-lg border bg-muted/40 px-4 py-3 text-sm">
        <ShieldCheck className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        Só aprove quem você reconhece como funcionário da empresa. Quando alguém sair, desative o acesso na aba Pessoas.
      </p>
      <UsoDoPlano pessoas={pessoas.data} />
      <Tabs defaultValue={pendentes ? "pendentes" : "pessoas"}>
        <TabsList className="mb-4">
          <TabsTrigger value="pendentes">Pedidos pendentes{pendentes ? ` (${pendentes})` : ""}</TabsTrigger>
          <TabsTrigger value="pessoas">Pessoas</TabsTrigger>
          <TabsTrigger value="areas">Áreas</TabsTrigger>
        </TabsList>
        <TabsContent value="pendentes"><Pendentes pessoas={pessoas.data} areas={areas.data} /></TabsContent>
        <TabsContent value="pessoas"><Pessoas pessoas={pessoas.data} areas={areas.data} /></TabsContent>
        <TabsContent value="areas" className="max-w-2xl"><Areas areas={areas.data} /></TabsContent>
      </Tabs>
    </>
  )
}

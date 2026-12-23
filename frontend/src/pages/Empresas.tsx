import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Building2, CheckCircle2, Plus, UserPlus } from "lucide-react"
import { useState, type FormEvent } from "react"
import { toast } from "sonner"

import { SENHA_MIN } from "@/components/AlterarSenha"
import { Cabecalho, Campo, Carregando, ErroCarregar, Vazio } from "@/components/comum"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { api } from "@/lib/api"
import * as fmt from "@/lib/formato"
import type { CodigoPlano, Empresa, PapelNaEmpresa, Plano } from "@/lib/tipos"

/** Planos vêm da API (app/planos.py): nomes e limites num lugar só. */
function usePlanos() {
  return useQuery({ queryKey: ["planos"], queryFn: () => api<Plano[]>("/auth/planos"), staleTime: Infinity })
}

function textoDoLimite(limite: number | null) {
  return limite === null ? "sem limite de pessoas" : `até ${limite} pessoas`
}

function cnpjFormatado(c: string | null) {
  return c && c.length === 14 ? `${c.slice(0, 2)}.${c.slice(2, 5)}.${c.slice(5, 8)}/${c.slice(8, 12)}-${c.slice(12)}` : "—"
}

const lista = (texto: string) => texto.split(/[\n,;]+/).map((t) => t.trim()).filter(Boolean)

function NovaEmpresa({ aoFechar }: { aoFechar: () => void }) {
  const qc = useQueryClient()
  const [nome, setNome] = useState("")
  const [cnpj, setCnpj] = useState("")
  const [dominios, setDominios] = useState("")
  const [areas, setAreas] = useState("")
  const [plano, setPlano] = useState<CodigoPlano>("empresarial")
  const planos = usePlanos()
  const criar = useMutation({
    mutationFn: () => api("/empresas", { method: "POST", json: { nome: nome.trim(), cnpj, dominios: lista(dominios), areas: lista(areas), plano } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["empresas"] })
      toast.success("Empresa cadastrada. Agora crie a conta do TI/RH dela.")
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
      <DialogContent className="sm:max-w-md">
        <form onSubmit={enviar} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Nova empresa</DialogTitle>
            <DialogDescription>Os dados que a empresa passou. O CNPJ é o que as pessoas usam para criar a conta.</DialogDescription>
          </DialogHeader>
          <Campo label="Nome" htmlFor="e-nome"><Input id="e-nome" required minLength={2} value={nome} onChange={(e) => setNome(e.target.value)} /></Campo>
          <Campo label="CNPJ" htmlFor="e-cnpj"><Input id="e-cnpj" required inputMode="numeric" placeholder="00.000.000/0000-00" value={cnpj} onChange={(e) => setCnpj(e.target.value)} /></Campo>
          <Campo label="Domínios de e-mail" htmlFor="e-dominios" dica="Separe por vírgula. Só e-mails desses domínios criam conta.">
            <Input id="e-dominios" required placeholder="empresa.com.br" value={dominios} onChange={(e) => setDominios(e.target.value)} />
          </Campo>
          <Campo label="Plano">
            <Select value={plano} onValueChange={(v) => setPlano(v as CodigoPlano)}>
              <SelectTrigger className="w-full" aria-label="Plano"><SelectValue /></SelectTrigger>
              <SelectContent>
                {(planos.data ?? []).map((p) => (
                  <SelectItem key={p.codigo} value={p.codigo}>{p.nome} ({textoDoLimite(p.limite_pessoas)})</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Campo>
          <Campo label="Áreas iniciais (opcional)" htmlFor="e-areas" dica="Uma por linha (ex.: PMO de TI). O TI/RH da empresa cria outras depois.">
            <Textarea id="e-areas" value={areas} onChange={(e) => setAreas(e.target.value)} />
          </Campo>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" carregando={criar.isPending} disabled={criar.isPending}>Cadastrar</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function NovaPessoa({ empresa, aoFechar }: { empresa: Empresa; aoFechar: () => void }) {
  const qc = useQueryClient()
  const [nome, setNome] = useState("")
  const [email, setEmail] = useState("")
  const [senha, setSenha] = useState("")
  const [cargo, setCargo] = useState<PapelNaEmpresa>("acessos")
  const [areas, setAreas] = useState<number[]>([])
  const criar = useMutation({
    mutationFn: () => api(`/empresas/${empresa.id}/pessoas`, {
      method: "POST", json: { nome: nome.trim(), email: email.trim(), senha_provisoria: senha, papel: cargo, area_ids: areas },
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["empresas"] })
      toast.success("Conta criada. Passe o e-mail e a senha provisória à pessoa: ela troca no primeiro acesso.")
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
            <DialogTitle>Conta em {empresa.nome}</DialogTitle>
            <DialogDescription>Normalmente o TI/RH: daí em diante, ele aprova e cria as contas da empresa.</DialogDescription>
          </DialogHeader>
          <Campo label="Nome" htmlFor="p-nome"><Input id="p-nome" required minLength={2} value={nome} onChange={(e) => setNome(e.target.value)} /></Campo>
          <Campo label="E-mail" htmlFor="p-email" dica={`Do domínio da empresa: ${empresa.dominios.map((d) => `@${d}`).join(", ")}`}>
            <Input id="p-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Campo>
          <Campo label="Senha provisória" htmlFor="p-senha" dica={`Mínimo de ${SENHA_MIN} caracteres. A pessoa troca no primeiro acesso.`}>
            <Input id="p-senha" required minLength={SENHA_MIN} value={senha} onChange={(e) => setSenha(e.target.value)} />
          </Campo>
          <Campo label="Cargo">
            <Select value={cargo} onValueChange={(v) => setCargo(v as PapelNaEmpresa)}>
              <SelectTrigger className="w-full" aria-label="Cargo"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="acessos">TI/RH (acessos)</SelectItem>
                <SelectItem value="gerente">PMO</SelectItem>
                <SelectItem value="membro">Membro</SelectItem>
              </SelectContent>
            </Select>
          </Campo>
          {empresa.areas.length > 0 && cargo !== "acessos" && (
            <fieldset className="grid gap-1.5">
              <legend className="mb-1 text-sm font-medium">Áreas</legend>
              {empresa.areas.map((a) => (
                <label key={a.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={areas.includes(a.id)}
                    onChange={(e) => setAreas(e.target.checked ? [...areas, a.id] : areas.filter((id) => id !== a.id))} />
                  {a.nome}
                </label>
              ))}
            </fieldset>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={aoFechar}>Cancelar</Button>
            <Button type="submit" carregando={criar.isPending} disabled={criar.isPending}>Criar conta</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Painel do operador da plataforma: empresas clientes e as primeiras contas de cada uma. Nunca o conteúdo dos projetos. */
export function Empresas() {
  const qc = useQueryClient()
  const consulta = useQuery({ queryKey: ["empresas"], queryFn: () => api<Empresa[]>("/empresas") })
  const [nova, setNova] = useState(false)
  const [conta, setConta] = useState<Empresa | null>(null)
  const planos = usePlanos()
  const alterar = useMutation({
    mutationFn: ({ empresa, json }: { empresa: Empresa; json: { ativa?: boolean; plano?: CodigoPlano } }) =>
      api(`/empresas/${empresa.id}`, { method: "PATCH", json }),
    onSuccess: (_, { empresa, json }) => {
      qc.invalidateQueries({ queryKey: ["empresas"] })
      if (json.ativa && empresa.aguardando_ativacao) toast.success(`${empresa.nome} ativada. O TI/RH dela recebe um e-mail e já pode entrar.`)
    },
    onError: fmt.notificarErro,
  })
  // Quem se cadastrou pelo site e espera a ativação aparece primeiro.
  const empresas = [...(consulta.data ?? [])].sort((a, b) => Number(b.aguardando_ativacao) - Number(a.aguardando_ativacao))
  return (
    <>
      <Cabecalho titulo="Empresas" descricao="Clientes do METVO. Aqui só aparecem dados de cadastro e quantidades, nunca os projetos.">
        <Button onClick={() => setNova(true)}><Plus /> Nova empresa</Button>
      </Cabecalho>
      {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroCarregar erro={consulta.error} /> : empresas.length === 0 ? (
        <Vazio titulo="Nenhuma empresa ainda">Cadastre a primeira com o nome, o CNPJ e o domínio de e-mail dela.</Vazio>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {empresas.map((e) => (
            <Card key={e.id} className={e.aguardando_ativacao ? "border-amber-500/60" : e.ativa ? undefined : "opacity-70"}>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Building2 className="size-4" aria-hidden /> {e.nome}
                  {e.aguardando_ativacao ? (
                    <Badge className="bg-amber-500/15 text-amber-800 dark:text-amber-300">Aguardando ativação</Badge>
                  ) : !e.ativa && <Badge variant="outline">Suspensa</Badge>}
                </CardTitle>
                <CardDescription>
                  CNPJ {cnpjFormatado(e.cnpj)} · {e.dominios.map((d) => `@${d}`).join(", ") || "sem domínio"}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3 text-sm">
                <p>
                  {e.limite_pessoas === null
                    ? `${fmt.pluralizar(e.pessoas_ativas, "pessoa", "pessoas")} com acesso`
                    : `${e.pessoas_ativas} de ${e.limite_pessoas} pessoas com acesso`}
                  {e.pendentes > 0 && <span className="text-muted-foreground"> · {e.pendentes} esperando o TI/RH</span>}
                </p>
                <div className="flex items-center gap-2">
                  <span className="text-muted-foreground">Plano</span>
                  <Select value={e.plano} disabled={alterar.isPending}
                    onValueChange={(v) => alterar.mutate({ empresa: e, json: { plano: v as CodigoPlano } })}>
                    <SelectTrigger size="sm" className="w-auto" aria-label={`Plano de ${e.nome}`}><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {(planos.data ?? []).map((p) => (
                        <SelectItem key={p.codigo} value={p.codigo}>{p.nome} ({textoDoLimite(p.limite_pessoas)})</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex flex-wrap gap-1">
                  {e.areas.length ? e.areas.map((a) => <Badge key={a.id} variant="outline">{a.nome}</Badge>) : <span className="text-muted-foreground">Sem áreas</span>}
                </div>
                <div className="flex flex-wrap gap-2">
                  {e.aguardando_ativacao ? (
                    <Button size="sm" disabled={alterar.isPending}
                      onClick={() => window.confirm(`Ativar ${e.nome}? Confira antes o CNPJ e o domínio. O TI/RH dela recebe um e-mail e já pode entrar.`)
                        && alterar.mutate({ empresa: e, json: { ativa: true } })}>
                      <CheckCircle2 /> Ativar empresa
                    </Button>
                  ) : (
                    <>
                      <Button size="sm" variant="outline" onClick={() => setConta(e)}><UserPlus /> Criar conta</Button>
                      <Button size="sm" variant="ghost" disabled={alterar.isPending}
                        onClick={() => window.confirm(e.ativa ? `Suspender ${e.nome}? Todo mundo de lá sai na hora e ninguém entra até reativar.` : `Reativar ${e.nome}?`)
                          && alterar.mutate({ empresa: e, json: { ativa: !e.ativa } })}>
                        {e.ativa ? "Suspender acesso" : "Reativar"}
                      </Button>
                    </>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
      {nova && <NovaEmpresa aoFechar={() => setNova(false)} />}
      {conta && <NovaPessoa empresa={conta} aoFechar={() => setConta(null)} />}
    </>
  )
}

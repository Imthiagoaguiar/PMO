import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Building2, Plus, UserPlus } from "lucide-react"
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
import type { Empresa, PapelNaEmpresa } from "@/lib/tipos"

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
  const criar = useMutation({
    mutationFn: () => api("/empresas", { method: "POST", json: { nome: nome.trim(), cnpj, dominios: lista(dominios), areas: lista(areas) } }),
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
  const ativar = useMutation({
    mutationFn: (e: Empresa) => api(`/empresas/${e.id}`, { method: "PATCH", json: { ativa: !e.ativa } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["empresas"] }),
    onError: fmt.notificarErro,
  })
  return (
    <>
      <Cabecalho titulo="Empresas" descricao="Clientes do KRONO. Aqui só aparecem dados de cadastro e quantidades, nunca os projetos.">
        <Button onClick={() => setNova(true)}><Plus /> Nova empresa</Button>
      </Cabecalho>
      {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroCarregar erro={consulta.error} /> : consulta.data.length === 0 ? (
        <Vazio titulo="Nenhuma empresa ainda">Cadastre a primeira com o nome, o CNPJ e o domínio de e-mail dela.</Vazio>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {consulta.data.map((e) => (
            <Card key={e.id} className={e.ativa ? undefined : "opacity-70"}>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Building2 className="size-4" aria-hidden /> {e.nome}
                  {!e.ativa && <Badge variant="outline">Suspensa</Badge>}
                </CardTitle>
                <CardDescription>
                  CNPJ {cnpjFormatado(e.cnpj)} · {e.dominios.map((d) => `@${d}`).join(", ") || "sem domínio"}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3 text-sm">
                <p>
                  {fmt.pluralizar(e.pessoas, "pessoa", "pessoas")}
                  {e.pendentes > 0 && <span className="text-muted-foreground"> · {e.pendentes} esperando o TI/RH</span>}
                </p>
                <div className="flex flex-wrap gap-1">
                  {e.areas.length ? e.areas.map((a) => <Badge key={a.id} variant="outline">{a.nome}</Badge>) : <span className="text-muted-foreground">Sem áreas</span>}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" onClick={() => setConta(e)}><UserPlus /> Criar conta</Button>
                  <Button size="sm" variant="ghost" disabled={ativar.isPending}
                    onClick={() => window.confirm(e.ativa ? `Suspender ${e.nome}? Ninguém de lá consegue criar conta nova.` : `Reativar ${e.nome}?`) && ativar.mutate(e)}>
                    {e.ativa ? "Suspender cadastro" : "Reativar"}
                  </Button>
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

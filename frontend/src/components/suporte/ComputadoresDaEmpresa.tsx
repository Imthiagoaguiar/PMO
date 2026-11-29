import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { KeyRound, MonitorX } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"

import { Carregando, ErroCarregar, Vazio } from "@/components/comum"
import { Situacao } from "@/components/suporte/comum"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import * as fmt from "@/lib/formato"
import { local, type Agente } from "@/lib/tiposSuporte"

/** Aba do TI/RH: código de instalação do agente e os computadores da empresa (só dados técnicos). */
export function ComputadoresDaEmpresa() {
  const qc = useQueryClient()
  const agentes = useQuery({ queryKey: ["acessos", "agentes"], queryFn: () => api<Agente[]>("/acessos/agentes"), refetchInterval: 30_000 })
  const info = useQuery({ queryKey: ["acessos", "codigo-agente"], queryFn: () => api<{ existe: boolean; criado_em: string | null }>("/acessos/agentes/codigo") })
  const [codigo, setCodigo] = useState<string | null>(null)
  const gerar = useMutation({
    mutationFn: () => api<{ codigo: string }>("/acessos/agentes/codigo", { method: "POST" }),
    onSuccess: (r) => { setCodigo(r.codigo); qc.invalidateQueries({ queryKey: ["acessos", "codigo-agente"] }) },
    onError: fmt.notificarErro,
  })
  const desligar = useMutation({
    mutationFn: (id: number) => api(`/acessos/agentes/${id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["acessos", "agentes"] }); toast.success("Computador removido: o agente dele parou de valer.") },
    onError: fmt.notificarErro,
  })
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3 rounded-lg border p-4 text-sm">
        <p className="min-w-0 flex-1">
          O agente de monitoramento avisa o suporte do OMPY quando um computador tem problema para usar o sistema. Ele manda só dados
          técnicos (CPU, memória, disco, conexão), nunca arquivos nem projetos.
          {info.data?.existe && info.data.criado_em && <span className="block text-muted-foreground">Código atual gerado em {fmt.dataHora(info.data.criado_em)}.</span>}
        </p>
        <Button variant="outline" disabled={gerar.isPending}
          onClick={() => (!info.data?.existe || window.confirm("Gerar um código novo? O anterior deixa de valer (os computadores já instalados continuam).")) && gerar.mutate()}>
          <KeyRound /> {info.data?.existe ? "Gerar código novo" : "Gerar código de instalação"}
        </Button>
      </div>
      {agentes.isPending ? <Carregando /> : agentes.isError ? <ErroCarregar erro={agentes.error} /> : !agentes.data.length ? (
        <Vazio titulo="Nenhum computador ainda">Gere o código e instale o agente em cada computador (instruções em agente/README.md).</Vazio>
      ) : (
        <Card className="py-0"><Table>
          <TableHeader><TableRow><TableHead>Situação</TableHead><TableHead>Computador</TableHead><TableHead>Onde</TableHead>
            <TableHead>Visto</TableHead><TableHead /></TableRow></TableHeader>
          <TableBody>
            {agentes.data.map((a) => (
              <TableRow key={a.id}>
                <TableCell><Situacao situacao={a.situacao} /></TableCell>
                <TableCell><p className="font-medium">{a.nome}</p><p className="text-xs text-muted-foreground">{a.sistema}</p></TableCell>
                <TableCell>{local(a.cidade, a.estado, a.pais)}</TableCell>
                <TableCell className="text-sm text-muted-foreground">{a.visto_em ? fmt.dataHora(a.visto_em) : "—"}</TableCell>
                <TableCell className="text-right">
                  {a.situacao !== "revogado" && (
                    <Button size="sm" variant="ghost" disabled={desligar.isPending}
                      onClick={() => window.confirm(`Remover ${a.nome}? O agente dele para de valer na hora.`) && desligar.mutate(a.id)}>
                      <MonitorX /> Remover
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table></Card>
      )}
      <Dialog open={codigo !== null} onOpenChange={(abrir) => !abrir && setCodigo(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Código de instalação</DialogTitle>
            <DialogDescription>Anote agora: ele não aparece de novo. Use na instalação do agente em cada computador da empresa.</DialogDescription>
          </DialogHeader>
          <p className="rounded-md bg-muted p-3 text-center font-mono text-lg tracking-wider select-all">{codigo}</p>
        </DialogContent>
      </Dialog>
    </div>
  )
}

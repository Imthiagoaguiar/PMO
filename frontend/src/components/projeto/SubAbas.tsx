import type { ReactNode } from "react"

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cn } from "@/lib/utils"

export interface ParteDaAba {
  valor: string
  rotulo: string
  conteudo: ReactNode
  className?: string
}

/**
 * Partes de uma aba combinada (ex.: Linha do tempo = Gantt e marcos + Curva S), com sublinhado amarelo na ativa.
 * Com uma parte só (ex.: Comentários para quem não vê o Feedback), mostra o conteúdo direto, sem o seletor.
 */
export function SubAbas({ rotulo, partes, valor, aoMudar }: {
  rotulo: string
  partes: ParteDaAba[]
  valor: string | null
  aoMudar: (valor: string) => void
}) {
  if (partes.length === 1) return <div className={partes[0].className}>{partes[0].conteudo}</div>
  const atual = partes.some((p) => p.valor === valor) ? valor! : partes[0].valor
  return (
    <Tabs value={atual} onValueChange={aoMudar} className="gap-4">
      <TabsList variant="line" aria-label={rotulo} className="h-auto gap-4 border-b pb-1">
        {partes.map((p) => (
          <TabsTrigger key={p.valor} value={p.valor} className="flex-none px-1 after:h-[3px] after:bg-primary">
            {p.rotulo}
          </TabsTrigger>
        ))}
      </TabsList>
      {partes.map((p) => (
        <TabsContent key={p.valor} value={p.valor} className={cn(p.className)}>
          {p.conteudo}
        </TabsContent>
      ))}
    </Tabs>
  )
}

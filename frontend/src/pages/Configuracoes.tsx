import { Clock, Moon, Sun } from "lucide-react"
import { useState } from "react"

import { Cabecalho, Campo } from "@/components/comum"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { useTema, type Horario, type Tema } from "@/lib/tema"

const OPCOES: { valor: Tema; titulo: string; detalhe: string; icone: typeof Sun }[] = [
  { valor: "automatico", titulo: "Automático (pelo horário)", detalhe: "Escuro à noite e claro de dia, pelo relógio deste computador.", icone: Clock },
  { valor: "claro", titulo: "Claro", detalhe: "Sempre claro.", icone: Sun },
  { valor: "escuro", titulo: "Escuro", detalhe: "Sempre escuro.", icone: Moon },
]

/** Horas da troca: só grava quando as duas são válidas e diferentes. */
function HorarioAutomatico({ horario, aoMudar }: { horario: Horario; aoMudar: (h: Horario) => boolean }) {
  const [rascunho, setRascunho] = useState(horario)
  const iguais = rascunho.escurece === rascunho.clareia

  function mudar(campo: keyof Horario, valor: string) {
    const novo = { ...rascunho, [campo]: valor }
    setRascunho(novo)
    if (valor && novo.escurece !== novo.clareia) aoMudar(novo) // salva na hora
  }

  return (
    <div className="grid gap-2 rounded-md border bg-muted/40 p-3">
      <div className="grid max-w-sm grid-cols-2 gap-3">
        <Campo label="Escurece às" htmlFor="tema-escurece">
          <Input id="tema-escurece" type="time" required value={rascunho.escurece} onChange={(e) => mudar("escurece", e.target.value)} />
        </Campo>
        <Campo label="Clareia às" htmlFor="tema-clareia">
          <Input id="tema-clareia" type="time" required value={rascunho.clareia} onChange={(e) => mudar("clareia", e.target.value)} />
        </Campo>
      </div>
      {iguais && <p className="text-sm text-destructive">Escolha horas diferentes para escurecer e clarear.</p>}
    </div>
  )
}

/** /configuracoes: preferências de quem está usando. O tema fica guardado neste navegador. */
export function Configuracoes() {
  const { tema, horario, efetivo, mudar, mudarHorario } = useTema()
  return (
    <div className="max-w-3xl">
      <Cabecalho titulo="Configurações" descricao="Suas preferências neste navegador." />
      <Card>
        <CardHeader>
          <CardTitle>Aparência</CardTitle>
          <CardDescription>
            Agora: modo {efetivo}
            {tema === "automatico" && ` (escuro das ${horario.escurece} às ${horario.clareia}, no horário deste computador)`}.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <fieldset className="grid gap-2">
            <legend className="sr-only">Tema</legend>
            {OPCOES.map(({ valor, titulo, detalhe, icone: Icone }) => (
              <div key={valor} className="grid gap-2">
                <label className="flex cursor-pointer items-start gap-3 rounded-md border p-3 text-sm has-[:checked]:border-primary">
                  <input type="radio" name="tema" className="mt-1" checked={tema === valor} onChange={() => mudar(valor)} />
                  <Icone className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span>
                    <span className="font-medium">{titulo}</span>
                    <span className="block text-muted-foreground">{detalhe}</span>
                  </span>
                </label>
                {valor === "automatico" && tema === "automatico" && (
                  <HorarioAutomatico horario={horario} aoMudar={mudarHorario} />
                )}
              </div>
            ))}
          </fieldset>
        </CardContent>
      </Card>
    </div>
  )
}

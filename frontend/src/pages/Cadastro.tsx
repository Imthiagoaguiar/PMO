import { Building2, MailCheck } from "lucide-react"
import { useState, type FormEvent } from "react"
import { Link } from "react-router"

import { DICA_SENHA, SENHA_MIN } from "@/components/AlterarSenha"
import { Campo } from "@/components/comum"
import { TelaDaMarca } from "@/components/Logo"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { ApiError, api } from "@/lib/api"

/** 00.000.000/0000-00 enquanto digita. */
function mascaraCnpj(texto: string) {
  const d = texto.replace(/\D/g, "").slice(0, 14)
  return [d.slice(0, 2), d.slice(2, 5) && `.${d.slice(2, 5)}`, d.slice(5, 8) && `.${d.slice(5, 8)}`,
    d.slice(8, 12) && `/${d.slice(8, 12)}`, d.slice(12, 14) && `-${d.slice(12, 14)}`].join("")
}

/**
 * /cadastro: a pessoa informa o CNPJ da empresa, o e-mail da empresa e uma senha. A conta fica pendente até o
 * TI/RH da empresa aprovar (a pessoa recebe um e-mail quando for liberada).
 */
export function Cadastro() {
  const [cnpj, setCnpj] = useState("")
  const [nome, setNome] = useState("")
  const [email, setEmail] = useState("")
  const [senha, setSenha] = useState("")
  const [confirmacao, setConfirmacao] = useState("")
  const [erro, setErro] = useState<string | null>(null)
  const [enviado, setEnviado] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)
  const senhasDiferentes = confirmacao !== "" && senha !== confirmacao

  async function enviar(e: FormEvent) {
    e.preventDefault()
    if (senhasDiferentes) return
    setErro(null)
    setEnviando(true)
    try {
      const r = await api<{ mensagem: string }>("/auth/cadastro", {
        method: "POST", json: { cnpj, nome: nome.trim(), email: email.trim(), senha }, semRenovar: true,
      })
      setEnviado(r.mensagem)
    } catch (err) {
      setErro(err instanceof ApiError ? err.message : "Não foi possível enviar o pedido.")
    } finally {
      setEnviando(false)
    }
  }

  return (
    <TelaDaMarca>
      <Card className="w-full max-w-md">
        <CardHeader>
          <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-marca text-marca-foreground">
            {enviado ? <MailCheck className="size-5" /> : <Building2 className="size-5" />}
          </div>
          <CardTitle className="text-xl">{enviado ? "Pedido enviado" : "Criar conta"}</CardTitle>
          <CardDescription>
            {enviado ?? "Use o CNPJ da sua empresa e o seu e-mail da empresa. O TI/RH confere e libera o seu acesso."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {enviado ? (
            <Link to="/login" className="text-sm font-medium hover:underline">Voltar para o login</Link>
          ) : (
            <form onSubmit={enviar} className="grid gap-4">
              <Campo label="CNPJ da empresa" htmlFor="c-cnpj">
                <Input id="c-cnpj" inputMode="numeric" required placeholder="00.000.000/0000-00" autoFocus value={cnpj}
                  onChange={(e) => setCnpj(mascaraCnpj(e.target.value))} />
              </Campo>
              <Campo label="Seu nome" htmlFor="c-nome">
                <Input id="c-nome" required minLength={2} maxLength={150} autoComplete="name" value={nome} onChange={(e) => setNome(e.target.value)} />
              </Campo>
              <Campo label="E-mail da empresa" htmlFor="c-email" dica="O mesmo domínio da empresa (ex.: voce@suaempresa.com.br).">
                <Input id="c-email" type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
              </Campo>
              <Campo label="Senha" htmlFor="c-senha" dica={DICA_SENHA}>
                <Input id="c-senha" type="password" required minLength={SENHA_MIN} autoComplete="new-password" value={senha}
                  onChange={(e) => setSenha(e.target.value)} />
              </Campo>
              <Campo label="Confirme a senha" htmlFor="c-confirmacao">
                <Input id="c-confirmacao" type="password" required autoComplete="new-password" value={confirmacao}
                  aria-invalid={senhasDiferentes} onChange={(e) => setConfirmacao(e.target.value)} />
                {senhasDiferentes && <p className="text-xs text-destructive">As senhas não conferem.</p>}
              </Campo>
              {erro && <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{erro}</p>}
              <Button type="submit" carregando={enviando} disabled={enviando || senhasDiferentes}>
                {enviando ? "Enviando..." : "Pedir acesso"}
              </Button>
              <p className="text-center text-xs text-muted-foreground">
                Ao pedir acesso você concorda com os <Link to="/termos" className="underline">termos de uso e privacidade</Link>.
              </p>
              <Link to="/login" className="text-center text-sm text-muted-foreground hover:underline">Já tenho conta</Link>
            </form>
          )}
        </CardContent>
      </Card>
    </TelaDaMarca>
  )
}

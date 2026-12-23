import { ShieldCheck } from "lucide-react"
import { useEffect, useRef, useState, type FormEvent } from "react"
import { Link, Navigate, useLocation, useNavigate } from "react-router"

import { Campo } from "@/components/comum"
import { TelaDaMarca } from "@/components/Logo"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { ApiError, TentativaCancelada, comNovaTentativa } from "@/lib/api"
import { useAuth } from "@/lib/auth"

// Site de divulgação (onde a empresa se cadastra e escolhe o plano). Sem VITE_SITE_URL, em dev usa o local.
const SITE = ((import.meta.env.VITE_SITE_URL as string | undefined) ?? (import.meta.env.DEV ? "http://localhost:5190" : "")).replace(/\/$/, "")

function mensagem(err: unknown) {
  return err instanceof ApiError ? err.message : "Não foi possível entrar."
}

export function Login() {
  const { usuario, entrar, entrarComCodigo } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const destino = (location.state as { de?: string } | null)?.de ?? "/projetos"

  const [email, setEmail] = useState("")
  const [senha, setSenha] = useState("")
  const [desafio, setDesafio] = useState<string | null>(null)
  const [codigo, setCodigo] = useState("")
  const [usandoRecuperacao, setUsandoRecuperacao] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)
  // Pico de logins (servidor cheio): a tela tenta de novo sozinha e mostra um aviso calmo, não um erro.
  const [aguardandoVaga, setAguardandoVaga] = useState(false)
  const cancelamento = useRef<AbortController | null>(null)
  useEffect(() => () => cancelamento.current?.abort(), [])

  if (usuario) return <Navigate to={destino} replace />

  /** Roda a ação repetindo sozinha enquanto o servidor estiver cheio; o botão "Cancelar" interrompe a espera. */
  function tentando<T>(acao: () => Promise<T>, limiteMs: number) {
    cancelamento.current?.abort()
    const controle = new AbortController()
    cancelamento.current = controle
    return comNovaTentativa(acao, { sinal: controle.signal, limiteMs, aoEsperar: () => setAguardandoVaga(true) }).finally(() => {
      if (cancelamento.current === controle) cancelamento.current = null
      setAguardandoVaga(false)
    })
  }

  async function enviarSenha(e: FormEvent) {
    e.preventDefault()
    setErro(null)
    setEnviando(true)
    const emailDigitado = email.trim()
    const senhaDigitada = senha
    try {
      const resultado = await tentando(() => entrar(emailDigitado, senhaDigitada), 120_000)
      if (resultado.requer2fa) setDesafio(resultado.desafio)
      else navigate(destino, { replace: true })
    } catch (err) {
      if (!(err instanceof TentativaCancelada)) setErro(mensagem(err))
    } finally {
      setSenha("") // não fica na memória da tela
      setEnviando(false)
    }
  }

  async function enviarCodigo(e: FormEvent) {
    e.preventDefault()
    if (!desafio) return
    setErro(null)
    setEnviando(true)
    const codigoDigitado = codigo.trim()
    try {
      // O código do app vale ~30 s: repete por no máximo 45 s.
      await tentando(() => entrarComCodigo(desafio, codigoDigitado), 45_000)
      navigate(destino, { replace: true })
    } catch (err) {
      setCodigo("")
      if (err instanceof TentativaCancelada) return
      if (err instanceof ApiError && err.message.includes("Entre novamente")) recomecar(err.message)
      else setErro(mensagem(err))
    } finally {
      setEnviando(false)
    }
  }

  function recomecar(aviso: string | null = null) {
    setDesafio(null)
    setCodigo("")
    setUsandoRecuperacao(false)
    setErro(aviso)
  }

  const alerta = aguardandoVaga ? (
    <div role="status" aria-live="polite" className="grid gap-1 rounded-md bg-muted px-3 py-2 text-sm">
      <p>Muita gente entrando agora. Já estamos tentando de novo para você, não precisa clicar de novo.</p>
      <button type="button" className="justify-self-start text-muted-foreground underline-offset-4 hover:underline" onClick={() => cancelamento.current?.abort()}>
        Cancelar
      </button>
    </div>
  ) : (
    erro && (
      <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
        {erro}
      </p>
    )
  )

  return (
    <TelaDaMarca>
      <Card className="w-full max-w-sm">
        {!desafio ? (
          <>
            <CardHeader>
              <CardTitle className="text-xl">Entrar</CardTitle>
              <CardDescription>Use seu e-mail e senha do METVO.</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={enviarSenha} className="grid gap-4">
                <Campo label="E-mail" htmlFor="email">
                  <Input id="email" type="email" autoComplete="username" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} />
                </Campo>
                <Campo label="Senha" htmlFor="senha">
                  <Input id="senha" type="password" autoComplete="current-password" required value={senha} onChange={(e) => setSenha(e.target.value)} />
                  <Link to="/esqueci-senha" state={{ email: email.trim() }} className="justify-self-end text-sm text-primary hover:underline">
                    Esqueci minha senha
                  </Link>
                </Campo>
                {alerta}
                <Button carregando={enviando} type="submit" disabled={enviando}>
                  {enviando ? "Entrando..." : "Entrar"}
                </Button>
                <p className="text-center text-sm text-muted-foreground">
                  Primeiro acesso? <Link to="/cadastro" className="font-medium text-foreground underline-offset-4 hover:underline">Criar conta</Link>
                </p>
                {SITE && (
                  <p className="text-center text-sm text-muted-foreground">
                    Empresa nova?{" "}
                    <a href={`${SITE}/cadastro.html`} className="font-medium text-foreground underline-offset-4 hover:underline">
                      Cadastre no site
                    </a>
                  </p>
                )}
                <Link to="/termos" className="text-center text-xs text-muted-foreground hover:underline">Termos de uso e privacidade</Link>
              </form>
            </CardContent>
          </>
        ) : (
          <>
            <CardHeader>
              <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-marca text-marca-foreground">
                <ShieldCheck className="size-5" />
              </div>
              <CardTitle className="text-xl">Verificação em duas etapas</CardTitle>
              <CardDescription>
                {usandoRecuperacao
                  ? "Digite um dos seus códigos de recuperação. Cada um vale uma única vez."
                  : "Digite o código de 6 dígitos do seu app autenticador."}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={enviarCodigo} className="grid gap-4">
                {usandoRecuperacao ? (
                  <Campo label="Código de recuperação" htmlFor="codigo">
                    <Input
                      id="codigo"
                      autoComplete="off"
                      autoFocus
                      placeholder="XXXXX-XXXXX"
                      maxLength={20}
                      className="font-mono tracking-wider uppercase"
                      value={codigo}
                      onChange={(e) => setCodigo(e.target.value)}
                    />
                  </Campo>
                ) : (
                  <Campo label="Código" htmlFor="codigo">
                    <Input
                      id="codigo"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      autoFocus
                      placeholder="000000"
                      maxLength={6}
                      className="text-center font-mono text-lg tracking-[0.5em]"
                      value={codigo}
                      onChange={(e) => setCodigo(e.target.value.replace(/\D/g, ""))}
                    />
                  </Campo>
                )}
                {alerta}
                <Button carregando={enviando} type="submit" disabled={enviando || (usandoRecuperacao ? codigo.trim().length < 10 : codigo.length !== 6)}>
                  {enviando ? "Verificando..." : "Verificar"}
                </Button>
                <div className="flex justify-between text-sm">
                  <button
                    type="button"
                    className="text-primary hover:underline"
                    onClick={() => {
                      setUsandoRecuperacao(!usandoRecuperacao)
                      setCodigo("")
                      setErro(null)
                    }}
                  >
                    {usandoRecuperacao ? "Usar o app autenticador" : "Perdi o celular"}
                  </button>
                  <button type="button" className="text-muted-foreground hover:underline" onClick={() => recomecar()}>
                    Voltar
                  </button>
                </div>
              </form>
            </CardContent>
          </>
        )}
      </Card>
    </TelaDaMarca>
  )
}

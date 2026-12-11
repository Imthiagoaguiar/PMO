import { lazy, Suspense, type ReactNode } from "react"
import { createBrowserRouter, Navigate, RouterProvider, useLocation } from "react-router"

import { TrocaObrigatoria } from "@/components/AlterarSenha"
import { Carregando } from "@/components/comum"
import { DoisFatoresObrigatorio } from "@/components/DoisFatores"
import { ErroDeTela } from "@/components/ErroDeTela"
import { Layout } from "@/components/Layout"
import { useAuth } from "@/lib/auth"
import type { PapelUsuario } from "@/lib/tipos"
import { Login } from "@/pages/Login"
import { EsqueciSenha, RedefinirSenha } from "@/pages/RecuperarSenha"

// Cada página é baixada só quando é aberta (o login não carrega o código do cronograma, do PDF...).
const Auditoria = lazy(() => import("@/pages/Auditoria").then((m) => ({ default: m.Auditoria })))
const Vigia = lazy(() => import("@/pages/Vigia").then((m) => ({ default: m.Vigia })))
const MinhasTarefas = lazy(() => import("@/pages/MinhasTarefas").then((m) => ({ default: m.MinhasTarefas })))
const ProjetoDetalhe = lazy(() => import("@/pages/ProjetoDetalhe").then((m) => ({ default: m.ProjetoDetalhe })))
const Projetos = lazy(() => import("@/pages/Projetos").then((m) => ({ default: m.Projetos })))
const Usuarios = lazy(() => import("@/pages/Usuarios").then((m) => ({ default: m.Usuarios })))
const Acessos = lazy(() => import("@/pages/Acessos").then((m) => ({ default: m.Acessos })))
const Empresas = lazy(() => import("@/pages/Empresas").then((m) => ({ default: m.Empresas })))
const Suporte = lazy(() => import("@/pages/Suporte").then((m) => ({ default: m.Suporte })))
const Central = lazy(() => import("@/pages/Central").then((m) => ({ default: m.Central })))
const Termos = lazy(() => import("@/pages/Termos").then((m) => ({ default: m.Termos })))
const Configuracoes = lazy(() => import("@/pages/Configuracoes").then((m) => ({ default: m.Configuracoes })))
const Cadastro = lazy(() => import("@/pages/Cadastro").then((m) => ({ default: m.Cadastro })))

function Pagina({ children }: { children: ReactNode }) {
  return <Suspense fallback={<Carregando />}>{children}</Suspense>
}

/** Só renderiza com sessão; senão manda para o login lembrando de onde veio. */
function ComSessao({ children }: { children: ReactNode }) {
  const { usuario, carregando } = useAuth()
  const location = useLocation()
  if (carregando) return <Carregando texto="Verificando sua sessão..." />
  if (!usuario) return <Navigate to="/login" replace state={{ de: location.pathname + location.search }} />
  if (usuario.trocar_senha) return <TrocaObrigatoria />
  if (usuario.exige_configurar_2fa) return <DoisFatoresObrigatorio />
  return children
}

/** Esconde telas de outros papéis. A API recusa de qualquer forma: isto é só navegação. */
/** A API também barra (404): isto só evita mostrar uma página vazia a quem não pode ver. */
function SomenteVigia({ children }: { children: ReactNode }) {
  const { usuario } = useAuth()
  return usuario?.pode_ver_vigia ? children : <Navigate to="/projetos" replace />
}

function SomentePapel({ papeis, children }: { papeis: PapelUsuario[]; children: ReactNode }) {
  const { usuario } = useAuth()
  if (!usuario || !papeis.includes(usuario.papel)) return <Navigate to={inicio(usuario?.papel)} replace />
  return children
}

/** TI/RH não usa projetos: a casa dele é o portal de acessos. */
function inicio(papel: PapelUsuario | undefined) {
  return papel === "acessos" ? "/acessos" : "/projetos"
}

function Inicio() {
  const { usuario } = useAuth()
  return <Navigate to={inicio(usuario?.papel)} replace />
}

const QUEM_USA_PROJETOS: PapelUsuario[] = ["admin", "gerente", "membro"]

export const rotas = [
  { path: "/login", element: <Login />, errorElement: <ErroDeTela /> },
  // Abertas sem sessão: quem esqueceu a senha não consegue entrar.
  { path: "/esqueci-senha", element: <EsqueciSenha />, errorElement: <ErroDeTela /> },
  { path: "/redefinir-senha", element: <RedefinirSenha />, errorElement: <ErroDeTela /> },
  // Conta nova com o CNPJ da empresa: fica pendente até o TI/RH aprovar.
  { path: "/cadastro", element: <Pagina><Cadastro /></Pagina>, errorElement: <ErroDeTela /> },
  { path: "/termos", element: <Pagina><Termos /></Pagina>, errorElement: <ErroDeTela /> },
  // Central de suporte do operador: tela cheia, fora do layout dos clientes.
  {
    path: "/central",
    element: <ComSessao><SomentePapel papeis={["admin"]}><Pagina><Central /></Pagina></SomentePapel></ComSessao>,
    errorElement: <ErroDeTela />,
  },
  {
    element: (
      <ComSessao>
        <Layout />
      </ComSessao>
    ),
    errorElement: <ErroDeTela />, // se o próprio layout quebrar: a tela de erro ocupa a página
    children: [
      {
        // Erro numa tela: aparece DENTRO do layout, com o menu para sair dali.
        errorElement: <ErroDeTela />,
        children: [
          { index: true, element: <Inicio /> },
          { path: "/projetos", element: <SomentePapel papeis={QUEM_USA_PROJETOS}><Pagina><Projetos /></Pagina></SomentePapel> },
          { path: "/projetos/:id", element: <SomentePapel papeis={QUEM_USA_PROJETOS}><Pagina><ProjetoDetalhe /></Pagina></SomentePapel> },
          { path: "/minhas-tarefas", element: <SomentePapel papeis={QUEM_USA_PROJETOS}><Pagina><MinhasTarefas /></Pagina></SomentePapel> },
          { path: "/acessos", element: <SomentePapel papeis={["acessos"]}><Pagina><Acessos /></Pagina></SomentePapel> },
          { path: "/empresas", element: <SomentePapel papeis={["admin"]}><Pagina><Empresas /></Pagina></SomentePapel> },
          { path: "/usuarios", element: <SomentePapel papeis={["admin"]}><Pagina><Usuarios /></Pagina></SomentePapel> },
          { path: "/auditoria", element: <SomentePapel papeis={["admin"]}><Pagina><Auditoria /></Pagina></SomentePapel> },
          { path: "/suporte", element: <Pagina><Suporte /></Pagina> },
          { path: "/configuracoes", element: <Pagina><Configuracoes /></Pagina> },
          { path: "/vigia", element: <SomenteVigia><Pagina><Vigia /></Pagina></SomenteVigia> },
          { path: "*", element: <Inicio /> },
        ],
      },
    ],
  },
]

const router = createBrowserRouter(rotas)

export function App() {
  return <RouterProvider router={router} />
}

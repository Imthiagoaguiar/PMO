import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { ArrowLeftRight, Search } from "lucide-react"
import { useEffect, useRef, useState, type KeyboardEvent } from "react"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"
import { cn } from "@/lib/utils"
import type { Pagina, ProjetoResumo } from "@/lib/tipos"

const MAXIMO = 7 // bolhas no leque; com mais projetos, aparece a busca no topo
const PASSO = 50 // distância vertical entre as bolhas (px)

function iniciais(nome: string) {
  const partes = nome.trim().split(/\s+/).filter((p) => p.length > 2 || /^[A-Z0-9]/.test(p))
  return ((partes[0]?.[0] ?? "") + (partes[1]?.[0] ?? "")).toUpperCase() || "?"
}

/**
 * Speed dial para trocar de projeto: os projetos saem do botão em leque (uma curva para a direita), cada um com
 * as iniciais, o nome e o andamento. Abre o outro projeto na MESMA aba (?aba= da URL). Fecha com Esc ou clique fora;
 * setas para cima/baixo andam entre os projetos.
 */
export function TrocarProjeto({ atual, aba }: { atual: number; aba: string }) {
  const [aberto, setAberto] = useState(false)
  const [busca, setBusca] = useState("")
  const raiz = useRef<HTMLDivElement>(null)
  const botao = useRef<HTMLButtonElement>(null)
  const parametros = new URLSearchParams({ limite: String(MAXIMO) })
  if (busca.trim()) parametros.set("busca", busca.trim())
  const lista = useQuery({
    queryKey: ["projetos", "speed-dial", parametros.toString()],
    queryFn: () => api<Pagina<ProjetoResumo>>(`/projetos?${parametros}`),
    enabled: aberto,
    placeholderData: keepPreviousData,
  })

  function fechar(devolverFoco = false) {
    setAberto(false)
    setBusca("")
    if (devolverFoco) botao.current?.focus()
  }

  useEffect(() => {
    if (!aberto) return
    const foraDoMenu = (e: MouseEvent) => {
      if (raiz.current?.contains(e.target as Node)) return
      setAberto(false)
      setBusca("")
    }
    document.addEventListener("mousedown", foraDoMenu)
    return () => document.removeEventListener("mousedown", foraDoMenu)
  }, [aberto])

  // Com a lista carregada, o foco vai para o 1º item (a busca, se houver, ou o 1º projeto).
  const carregou = !!lista.data
  useEffect(() => {
    if (aberto && carregou) raiz.current?.querySelector<HTMLElement>("[data-item]")?.focus()
  }, [aberto, carregou])

  function teclas(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Escape") {
      e.preventDefault()
      fechar(true)
      return
    }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return
    const itens = Array.from(raiz.current?.querySelectorAll<HTMLElement>("[data-item]") ?? [])
    const i = itens.indexOf(document.activeElement as HTMLElement)
    const proximo = itens[(i + (e.key === "ArrowDown" ? 1 : -1) + itens.length) % itens.length]
    if (proximo) {
      e.preventDefault()
      proximo.focus()
    }
  }

  const projetos = lista.data?.itens ?? []
  const comBusca = busca !== "" || (lista.data?.total ?? 0) > MAXIMO
  // Posição de cada bolha: desce em passos iguais e abre para a direita numa curva (o "leque").
  const posicao = (i: number) => ({ x: Math.round(i * i * 3.5), y: i * PASSO })

  return (
    <div ref={raiz} className="relative" onKeyDown={teclas}>
      <Button ref={botao} variant="outline" size="sm" aria-haspopup="menu" aria-expanded={aberto}
        onClick={() => (aberto ? fechar() : setAberto(true))}
        className={cn(aberto && "border-foreground bg-foreground text-background hover:bg-foreground/90 hover:text-background")}>
        <ArrowLeftRight className={cn("transition-transform duration-300", aberto && "rotate-180")} /> Trocar de projeto
      </Button>

      {aberto && (
        <div role="menu" aria-label="Trocar de projeto" className="absolute top-full left-2 z-40 mt-3">
          {comBusca && (
            <div className="absolute top-0 left-0 flex w-72 animate-in items-center gap-2 rounded-full border bg-card px-3 py-2 shadow-lg fade-in zoom-in-90 slide-in-from-top-3">
              <Search className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <input data-item aria-label="Buscar projeto" placeholder="Buscar projeto pelo nome" value={busca}
                onChange={(e) => setBusca(e.target.value)} className="min-w-0 flex-1 bg-transparent text-sm outline-none" />
            </div>
          )}
          {lista.isPending && <p className="absolute top-0 left-0 w-56 rounded-full border bg-card px-4 py-2 text-sm shadow-lg">Carregando...</p>}
          {lista.isError && <p className="absolute top-0 left-0 w-64 rounded-full border bg-card px-4 py-2 text-sm text-destructive shadow-lg">Não foi possível carregar.</p>}
          {lista.data && projetos.length === 0 && (
            <p className="absolute left-0 w-56 rounded-full border bg-card px-4 py-2 text-sm text-muted-foreground shadow-lg" style={{ top: comBusca ? PASSO : 0 }}>
              Nenhum projeto com esse nome.
            </p>
          )}
          {projetos.map((p, indice) => {
            const i = indice + (comBusca ? 1 : 0)
            const { x, y } = posicao(i)
            const ehAtual = p.id === atual
            const pct = Math.round(p.percentual_conclusao ?? 0)
            return (
              <Link
                key={p.id}
                data-item
                role="menuitem"
                to={`/projetos/${p.id}?aba=${encodeURIComponent(aba)}`}
                aria-current={ehAtual ? "page" : undefined}
                aria-label={`${p.nome_projeto}, ${pct}% concluído${ehAtual ? " (projeto atual)" : ""}`}
                onClick={() => fechar()}
                className={cn(
                  "absolute top-0 left-0 flex w-72 animate-in items-center gap-2.5 rounded-full border bg-card py-1.5 pr-4 pl-1.5 text-sm shadow-lg outline-none fade-in zoom-in-75 slide-in-from-top-8",
                  "transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-foreground",
                  ehAtual && "border-foreground/30 bg-accent",
                )}
                style={{ transform: `translate(${x}px, ${y}px)`, animationDelay: `${i * 40}ms`, animationDuration: "260ms", animationFillMode: "backwards" }}
              >
                <span className={cn(
                  "grid size-8 shrink-0 place-items-center rounded-full text-[11px] font-bold",
                  ehAtual ? "bg-marca text-marca-foreground" : "bg-foreground text-background",
                )} aria-hidden>
                  {iniciais(p.nome_projeto)}
                </span>
                <span className="grid min-w-0 flex-1 gap-1">
                  <span className="truncate font-medium leading-none">{p.nome_projeto}</span>
                  <span className="flex items-center gap-2" aria-hidden>
                    <span className="h-1 flex-1 overflow-hidden rounded-full bg-muted">
                      <span className="block h-full rounded-full bg-foreground" style={{ width: `${pct}%` }} />
                    </span>
                    <span className="w-8 text-right text-[11px] tabular-nums text-muted-foreground">{pct}%</span>
                  </span>
                </span>
              </Link>
            )
          })}
        </div>
      )}
    </div>
  )
}

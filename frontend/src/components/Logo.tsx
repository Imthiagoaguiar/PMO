import { cn } from "@/lib/utils"

/**
 * Logo METVO: dois blocos. "Medida" (na cor do texto) sobe do rodapé; "Estratégia" (Aqua) desce do topo.
 * A animação e as cores ficam no index.css (.logo-metvo); o site tem a mesma regra em site/src/style.css.
 * - O bloco "Medida" usa currentColor: Charcoal no claro, Soft White no escuro e nas telas da marca.
 * - O Aqua pode ser trocado por fundo com a variável --logo-acento (ex.: no cabeçalho Aqua da Central).
 * - Quem desliga as animações no computador (prefers-reduced-motion) vê o logo parado.
 */
export function Logo({
  variante = "simbolo",
  tamanho = 28,
  subtitulo = false,
  animada = true,
  rotulo,
  className,
}: {
  /** "completa": símbolo + nome; "simbolo": só os dois blocos. */
  variante?: "completa" | "simbolo"
  /** Altura do símbolo em px; o resto escala junto. */
  tamanho?: number
  /** Mostra "PMO SYSTEM" embaixo do nome. */
  subtitulo?: boolean
  animada?: boolean
  /** Nome lido pelo leitor de tela. Sem ele o logo é decorativo (o link em volta já diz o que é). */
  rotulo?: string
  className?: string
}) {
  const completa = variante === "completa"
  return (
    <span
      className={cn("logo-metvo inline-flex shrink-0 select-none items-center", animada && "logo-animada", className)}
      style={{ gap: completa ? Math.round(tamanho * 0.34) : 0 }}
      {...(rotulo ? { role: "img", "aria-label": rotulo } : { "aria-hidden": true })}
    >
      <svg width={Math.round((tamanho * 76) / 108)} height={tamanho} viewBox="0 0 76 108" overflow="visible" aria-hidden>
        <g className="logo-metvo-medida">
          <rect x="0" y="26" width="34" height="82" />
        </g>
        <g className="logo-metvo-estrategia">
          <rect x="42" y="0" width="34" height="82" />
        </g>
      </svg>
      {completa && (
        <span className="logo-metvo-nome flex flex-col justify-center leading-none" aria-hidden>
          <span className="font-bold tracking-[0.03em]" style={{ fontSize: Math.round(tamanho * 0.62) }}>
            METVO
          </span>
          {subtitulo && (
            <span
              className="font-medium tracking-[0.28em] opacity-70"
              style={{ fontSize: Math.max(9, Math.round(tamanho * 0.21)), marginTop: Math.round(tamanho * 0.12) }}
            >
              PMO SYSTEM
            </span>
          )}
        </span>
      )}
    </span>
  )
}

/**
 * Fundo Charcoal com a marca, para as telas fora do sistema (entrar, recuperar senha, 2FA, troca obrigatória).
 * Sempre escura, mesmo no tema claro (classe "dark": o formulário vira cartão escuro em vez de um bloco branco
 * no meio do preto, pedido de 23/12/2026).
 */
export function TelaDaMarca({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("dark flex min-h-svh flex-col items-center justify-center gap-6 bg-[#1f1e19] px-4 py-8 text-foreground", className)}>
      <div className="flex flex-col items-center gap-3 text-[#fafafa]">
        <Logo variante="completa" tamanho={52} subtitulo rotulo="METVO PMO System" />
        <p className="text-sm text-white/70">
          Gestão de projetos, <span className="text-marca">da ideia à entrega</span>
        </p>
      </div>
      {children}
    </div>
  )
}

import "leaflet/dist/leaflet.css"

import type { LatLngBoundsExpression } from "leaflet"
import { useEffect, useMemo } from "react"
import { CircleMarker, MapContainer, Popup, TileLayer, useMap } from "react-leaflet"

import * as fmt from "@/lib/formato"
import { NOMES_SITUACAO_AGENTE, type PontoMapa, type SituacaoAgente } from "@/lib/tiposSuporte"

const BRASIL: LatLngBoundsExpression = [[-33.8, -73.99], [5.3, -34.8]]

function cor(nome: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--situacao-${nome}`).trim() || "#64748b"
}

function corDoPonto(p: PontoMapa): string {
  if (p.tipo === "pessoas") return cor("pessoas")
  if (p.tipo === "ocorrencia") return cor("erro")
  return cor(p.situacao === "revogado" ? "desligado" : (p.situacao ?? "desligado"))
}

/** Enquadra os pontos na primeira carga (depois o operador mexe à vontade). */
function Enquadrar({ pontos }: { pontos: PontoMapa[] }) {
  const mapa = useMap()
  const chave = pontos.length > 0
  useEffect(() => {
    if (!chave) return
    const lats = pontos.map((p) => p.latitude)
    const lons = pontos.map((p) => p.longitude)
    const sulOeste: [number, number] = [Math.min(...lats), Math.min(...lons)]
    const norteLeste: [number, number] = [Math.max(...lats), Math.max(...lons)]
    mapa.fitBounds([sulOeste, norteLeste], { padding: [40, 40], maxZoom: 8 })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- só na primeira vez que há pontos
  }, [chave, mapa])
  return null
}

const ORDEM = { pessoas: 0, agente: 1, ocorrencia: 2 } as const

/** Mapa ao vivo da central: computadores (cor = situação), pessoas online por cidade e problemas das últimas 24 h. */
export default function MapaAoVivo({ pontos, aoEscolher }: { pontos: PontoMapa[]; aoEscolher?: (p: PontoMapa) => void }) {
  // Pessoas por baixo, problemas por cima (o que precisa de atenção nunca fica escondido).
  const ordenados = useMemo(() => [...pontos].sort((a, b) => ORDEM[a.tipo] - ORDEM[b.tipo]), [pontos])
  return (
    <MapContainer bounds={BRASIL} scrollWheelZoom className="h-full min-h-80 w-full rounded-lg" aria-label="Mapa ao vivo">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · <a href="https://db-ip.com">IP Geolocation by DB-IP</a>'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <Enquadrar pontos={pontos} />
      {ordenados.map((p) => {
        const c = corDoPonto(p)
        const raio = p.tipo === "pessoas" ? Math.min(6 + Math.sqrt(p.quantidade) * 3, 24) : p.tipo === "ocorrencia" ? 9 : 7
        return (
          <CircleMarker key={p.id} center={[p.latitude, p.longitude]} radius={raio}
            pathOptions={{ color: p.tipo === "ocorrencia" ? c : "#ffffff", weight: 2, fillColor: c,
              fillOpacity: p.tipo === "ocorrencia" ? 0.25 : 0.85, dashArray: p.tipo === "ocorrencia" ? "4 3" : undefined }}
            eventHandlers={{ click: () => aoEscolher?.(p) }}>
            <Popup>
              <div className="grid gap-0.5 text-sm">
                <strong>{p.tipo === "pessoas" ? fmt.pluralizar(p.quantidade, "pessoa online", "pessoas online") : p.rotulo}</strong>
                {p.empresa_nome && <span>{p.empresa_nome}</span>}
                {p.tipo === "pessoas" && <span>{p.rotulo}</span>}
                {p.tipo === "agente" && p.situacao && <span>{NOMES_SITUACAO_AGENTE[p.situacao as SituacaoAgente]}</span>}
                {p.detalhe && <span className="text-muted-foreground">{p.detalhe}</span>}
                {p.quando && <span className="text-xs text-muted-foreground">{fmt.dataHora(p.quando)}</span>}
              </div>
            </Popup>
          </CircleMarker>
        )
      })}
    </MapContainer>
  )
}

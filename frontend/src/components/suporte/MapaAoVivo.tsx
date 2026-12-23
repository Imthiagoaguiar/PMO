import "leaflet/dist/leaflet.css"

import type { LatLngBoundsExpression } from "leaflet"
import { useEffect, useMemo } from "react"
import { CircleMarker, MapContainer, Popup, TileLayer, useMap } from "react-leaflet"

import * as fmt from "@/lib/formato"
import type { PontoMapa } from "@/lib/tiposSuporte"

const BRASIL: LatLngBoundsExpression = [[-33.8, -73.99], [5.3, -34.8]]

function cor(nome: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--situacao-${nome}`).trim() || "#64748b"
}

/** Enquadra os pontos na primeira carga (depois o operador mexe à vontade). */
function Enquadrar({ pontos }: { pontos: PontoMapa[] }) {
  const mapa = useMap()
  const temPontos = pontos.length > 0
  useEffect(() => {
    if (!temPontos) return
    const lats = pontos.map((p) => p.latitude)
    const lons = pontos.map((p) => p.longitude)
    mapa.fitBounds([[Math.min(...lats), Math.min(...lons)], [Math.max(...lats), Math.max(...lons)]], { padding: [40, 40], maxZoom: 8 })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- só na primeira vez que há pontos
  }, [temPontos, mapa])
  return null
}

/** Mapa ao vivo da central: pessoas online por cidade (azul) e onde os bugs aconteceram nas últimas 24 h (vermelho). */
export default function MapaAoVivo({ pontos, aoEscolher }: { pontos: PontoMapa[]; aoEscolher?: (p: PontoMapa) => void }) {
  // Pessoas por baixo, bugs por cima (o que precisa de atenção nunca fica escondido).
  const ordenados = useMemo(() => [...pontos].sort((a, b) => (a.tipo === b.tipo ? 0 : a.tipo === "pessoas" ? -1 : 1)), [pontos])
  return (
    <MapContainer bounds={BRASIL} scrollWheelZoom className="h-full min-h-80 w-full rounded-lg" aria-label="Mapa ao vivo">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · <a href="https://db-ip.com">IP Geolocation by DB-IP</a>'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        // O sistema manda "no-referrer" em tudo; o OpenStreetMap recusa (403) imagem sem Referer. Aqui vai só a
        // origem (https://app.metvo.com.br/), nunca o caminho da página.
        referrerPolicy="strict-origin"
      />
      <Enquadrar pontos={pontos} />
      {ordenados.map((p) => {
        const bug = p.tipo === "ocorrencia"
        const c = cor(bug ? "erro" : "pessoas")
        return (
          <CircleMarker key={p.id} center={[p.latitude, p.longitude]} radius={Math.min(6 + Math.sqrt(p.quantidade) * 3, 24)}
            pathOptions={{ color: bug ? c : "#ffffff", weight: 2, fillColor: c, fillOpacity: bug ? 0.3 : 0.85, dashArray: bug ? "4 3" : undefined }}
            eventHandlers={{ click: () => aoEscolher?.(p) }}>
            <Popup>
              <div className="grid gap-0.5 text-sm">
                <strong>{bug ? `${fmt.pluralizar(p.quantidade, "erro", "erros")} em ${p.rotulo}` : fmt.pluralizar(p.quantidade, "pessoa online", "pessoas online")}</strong>
                {p.empresa_nome && <span>{p.empresa_nome}</span>}
                {!bug && <span>{p.rotulo}</span>}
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

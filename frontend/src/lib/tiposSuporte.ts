/** Tipos da central de suporte (operador), dos chamados (cliente) e dos agentes. Espelham app/schemas_suporte.py. */

export type Gravidade = "baixa" | "media" | "alta" | "critica"
export type StatusChamado = "aberto" | "em_atendimento" | "aguardando_cliente" | "resolvido"
export type SituacaoAgente = "ok" | "alerta" | "erro" | "desligado" | "revogado"
export type SituacaoAcesso = "pedido" | "ativo" | "expirado" | "encerrado"

export interface PessoaCurta {
  id: number
  nome: string
  email: string
}

export interface MensagemChamado {
  id: number
  texto: string
  do_suporte: boolean
  autor_nome: string | null
  criado_em: string
}

export interface AcessoSuporte {
  id: number
  projeto_id: number
  projeto_nome: string | null
  situacao: SituacaoAcesso
  pedido_em: string
  autorizado_em: string | null
  autorizado_por_nome: string | null
  expira_em: string | null
  encerrado_em: string | null
}

export interface ChamadoResumo {
  id: number
  empresa_id: number
  empresa_nome: string
  aberto_por: PessoaCurta | null
  canal: string
  titulo: string
  gravidade: Gravidade
  status: StatusChamado
  projeto_id: number | null
  agente_id: number | null
  criado_em: string
  atualizado_em: string
  resolvido_em: string | null
  mensagens: number
  acesso_ativo: boolean
}

export interface Chamado extends ChamadoResumo {
  descricao: string
  projeto_nome: string | null
  historico: MensagemChamado[]
  acessos: AcessoSuporte[]
  pode_autorizar: boolean
}

export interface Agente {
  id: number
  empresa_id: number
  empresa_nome: string
  nome: string
  sistema: string
  versao: string
  registrado_em: string
  visto_em: string | null
  situacao: SituacaoAgente
  ip: string | null
  cidade: string | null
  estado: string | null
  pais: string | null
  latitude: number | null
  longitude: number | null
  metricas: { cpu_pct?: number; memoria_pct?: number; disco_pct?: number; latencia_ms?: number; ligado_ha_horas?: number } | null
  ultimo_erro: string | null
}

export interface Ocorrencia {
  id: number
  empresa_id: number | null
  empresa_nome: string | null
  agente_id: number | null
  agente_nome: string | null
  origem: "agente" | "servidor" | "app"
  tipo: string
  mensagem: string
  rota: string | null
  ip: string | null
  cidade: string | null
  estado: string | null
  pais: string | null
  latitude: number | null
  longitude: number | null
  criado_em: string
  resolvida_em: string | null
}

export interface ResumoCentral {
  logados_agora: number
  sessoes_24h: number
  tempo_medio_minutos_7d: number | null
  ips_publicos_24h: number
  agentes_total: number
  agentes_online: number
  agentes_com_problema: number
  agentes_desligados: number
  chamados_abertos: number
  chamados_criticos: number
  chamados_esperando_suporte: number
  ocorrencias_24h: number
  empresas_ativas: number
  mapa_disponivel: boolean
  operador_ve_conteudo: boolean
}

export interface PontoMapa {
  tipo: "agente" | "pessoas" | "ocorrencia"
  id: string
  latitude: number
  longitude: number
  rotulo: string
  detalhe: string | null
  situacao: string | null
  quantidade: number
  empresa_nome: string | null
  quando: string | null
}

export interface IpPublico {
  ip: string
  cidade: string | null
  estado: string | null
  pais: string | null
  empresas: string[]
  pessoas_agora: number
  pessoas_24h: number
  agentes: number
  visto_em: string
}

export interface PessoaOnline {
  usuario_id: number
  nome: string
  empresa_nome: string | null
  ip: string | null
  cidade: string | null
  estado: string | null
  desde: string
  visto_em: string
}

export const NOMES_GRAVIDADE: Record<Gravidade, string> = { baixa: "Baixa", media: "Média", alta: "Alta", critica: "Crítica" }
export const NOMES_STATUS_CHAMADO: Record<StatusChamado, string> = {
  aberto: "Aberto",
  em_atendimento: "Em atendimento",
  aguardando_cliente: "Aguardando o cliente",
  resolvido: "Resolvido",
}
export const NOMES_SITUACAO_AGENTE: Record<SituacaoAgente, string> = {
  ok: "Funcionando",
  alerta: "Alerta",
  erro: "Com erro",
  desligado: "Desligado",
  revogado: "Removido",
}
export const NOMES_CANAL: Record<string, string> = { app: "Pelo app", sac: "SAC", email: "E-mail", telefone: "Telefone" }

export function local(cidade: string | null, estado: string | null, pais?: string | null): string {
  const partes = [cidade, estado].filter(Boolean)
  if (pais && pais !== "BR") partes.push(pais)
  return partes.join(", ") || "Local desconhecido"
}

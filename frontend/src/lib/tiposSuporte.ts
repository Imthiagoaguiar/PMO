/** Tipos da central de suporte (operador), dos chamados (cliente), do rastreador e dos agentes. Espelham app/schemas_suporte.py. */

export type Gravidade = "baixa" | "media" | "alta" | "critica"
export type StatusChamado = "aberto" | "em_atendimento" | "aguardando_cliente" | "resolvido"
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
  categoria: Categoria | null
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
  triagem: Triagem | null
}

export type Categoria = "bug" | "duvida" | "acesso" | "lentidao" | "melhoria" | "cobranca" | "outro"

export interface Triagem {
  resumo: string
  categoria: Categoria
  gravidade_sugerida: Gravidade
  motivo_gravidade: string
  proxima_acao: string
  rascunho_resposta: string
  bugs_relacionados: number[]
  feita_por: string
  feita_em: string
}

export interface LeituraSac {
  empresa_id: number | null
  empresa_nome: string | null
  aberto_por_id: number | null
  aberto_por_nome: string | null
  canal: "sac" | "email" | "telefone"
  titulo: string
  descricao: string
  gravidade: Gravidade
  categoria: Categoria
  observacao: string | null
  feita_por: string
}

export interface MensagemSac {
  id: number
  canal: string
  remetente: string
  assunto: string | null
  texto: string
  recebida_em: string
  empresa_id: number | null
  empresa_nome: string | null
  chamado_id: number | null
}

export type StatusBug = "aberto" | "resolvido" | "ignorado"

export interface BugResumo {
  id: number
  origem: "servidor" | "app"
  tipo: string
  titulo: string
  onde: string | null
  status: StatusBug
  ocorrencias: number
  empresas: number
  primeira_vez: string
  ultima_vez: string
  ultima_versao: string | null
}

export interface Bug extends BugResumo {
  pilha: string[]
  nota: string | null
  rotas: string[]
  navegadores: string[]
  versoes: string[]
  cidades: string[]
  resolvido_em: string | null
}

export interface MensagemMente {
  id: number
  papel: "operador" | "mente" | "ferramenta" | "arquivo"
  texto: string
  criado_em: string
}

export interface ConversaMenteResumo {
  id: number
  titulo: string
  situacao: "parada" | "pensando" | "erro" | "encerrada"
  bug_id: number | null
  erro: string | null
  criada_em: string
  atualizada_em: string
}

export interface ConversaMente extends ConversaMenteResumo {
  mensagens: MensagemMente[]
}

export interface Ocorrencia {
  id: number
  empresa_id: number | null
  empresa_nome: string | null
  bug_id: number | null
  origem: "servidor" | "app"
  tipo: string
  mensagem: string
  rota: string | null
  versao: string | null
  navegador: string | null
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
  bugs_abertos: number
  bugs_novos_24h: number
  chamados_abertos: number
  chamados_criticos: number
  chamados_esperando_suporte: number
  sac_na_caixa: number
  ocorrencias_24h: number
  empresas_ativas: number
  mapa_disponivel: boolean
  operador_ve_conteudo: boolean
  sac_com_ia: boolean
  mente_configurada: boolean
}

export interface PontoMapa {
  tipo: "pessoas" | "ocorrencia"
  id: string
  latitude: number
  longitude: number
  rotulo: string
  detalhe: string | null
  situacao: string | null
  quantidade: number
  empresa_nome: string | null
  quando: string | null
  bug_id?: number | null
}

export interface IpPublico {
  ip: string
  cidade: string | null
  estado: string | null
  pais: string | null
  empresas: string[]
  pessoas_agora: number
  pessoas_24h: number
  erros_24h: number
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
export const NOMES_CANAL: Record<string, string> = { app: "Pelo app", sac: "SAC", email: "E-mail", telefone: "Telefone" }

export const NOMES_CATEGORIA: Record<Categoria, string> = {
  bug: "Bug", duvida: "Dúvida", acesso: "Acesso/login", lentidao: "Lentidão", melhoria: "Melhoria", cobranca: "Cobrança", outro: "Outro",
}
export const NOMES_STATUS_BUG: Record<StatusBug, string> = { aberto: "Aberto", resolvido: "Resolvido", ignorado: "Ignorado" }

export function local(cidade: string | null, estado: string | null, pais?: string | null): string {
  const partes = [cidade, estado].filter(Boolean)
  if (pais && pais !== "BR") partes.push(pais)
  return partes.join(", ") || "Local desconhecido"
}

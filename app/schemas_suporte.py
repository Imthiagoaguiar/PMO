"""Esquemas da central de suporte: chamados, acesso com consentimento, agente do SAC, bugs, mente pensante e indicadores."""

from datetime import datetime
from typing import Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import GravidadeChamado, StatusChamado
from app.schemas import IdBanco


def _limpo(v: Any) -> Any:
    return v.strip() if isinstance(v, str) else v


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- Chamados ----------


class ChamadoNovo(_Entrada):
    titulo: str = Field(..., min_length=3, max_length=150)
    descricao: str = Field(..., min_length=1, max_length=5000)
    gravidade: GravidadeChamado = GravidadeChamado.MEDIA
    projeto_id: Optional[IdBanco] = Field(None, description="Projeto em que o problema aparece (opcional)")
    autorizar_horas: Optional[Literal[4, 24, 72]] = Field(
        None, description="Já autoriza o suporte a VER o projeto por estas horas (só quem edita o projeto)")

    @field_validator("titulo", "descricao", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _limpo(v)


class ChamadoDoSac(_Entrada):
    """Chamado que chegou pelo atendimento (SAC, e-mail, telefone) e o operador registra na central."""

    empresa_id: IdBanco
    aberto_por_id: Optional[IdBanco] = Field(None, description="Quem pediu (uma pessoa da empresa), se souber")
    canal: Literal["sac", "email", "telefone"] = "sac"
    titulo: str = Field(..., min_length=3, max_length=150)
    descricao: str = Field(..., min_length=1, max_length=5000)
    gravidade: GravidadeChamado = GravidadeChamado.MEDIA
    mensagem_sac_id: Optional[IdBanco] = Field(None, description="Mensagem da caixa de entrada do SAC que virou este chamado")

    @field_validator("titulo", "descricao", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _limpo(v)


class MensagemNova(_Entrada):
    texto: str = Field(..., min_length=1, max_length=5000)

    @field_validator("texto", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _limpo(v)


class AtualizarChamado(_Entrada):
    status: Optional[StatusChamado] = None
    gravidade: Optional[GravidadeChamado] = None


class Autorizacao(_Entrada):
    projeto_id: IdBanco
    horas: Literal[4, 24, 72] = 24


class PedidoDeAcesso(_Entrada):
    projeto_id: IdBanco


class PessoaCurta(BaseModel):
    id: int
    nome: str
    email: str


class MensagemRead(BaseModel):
    id: int
    texto: str
    do_suporte: bool
    autor_nome: Optional[str]
    criado_em: datetime


class AcessoRead(BaseModel):
    id: int
    projeto_id: int
    projeto_nome: Optional[str] = Field(None, description="Só para quem vê o projeto")
    situacao: Literal["pedido", "ativo", "expirado", "encerrado"]
    pedido_em: datetime
    autorizado_em: Optional[datetime]
    autorizado_por_nome: Optional[str]
    expira_em: Optional[datetime]
    encerrado_em: Optional[datetime]


class ChamadoResumo(BaseModel):
    id: int
    empresa_id: int
    empresa_nome: str
    aberto_por: Optional[PessoaCurta]
    canal: str
    titulo: str
    gravidade: GravidadeChamado
    status: StatusChamado
    projeto_id: Optional[int]
    categoria: Optional[str] = Field(None, description="Da triagem do agente do SAC")
    criado_em: datetime
    atualizado_em: datetime
    resolvido_em: Optional[datetime]
    mensagens: int
    acesso_ativo: bool


class ChamadoRead(ChamadoResumo):
    descricao: str
    projeto_nome: Optional[str]
    historico: List[MensagemRead]
    acessos: List[AcessoRead]
    pode_autorizar: bool = Field(False, description="Quem lê pode autorizar o acesso ao projeto do chamado")
    triagem: Optional["Triagem"] = Field(None, description="Só para o operador")


# ---------- Agente do SAC (triagem) ----------

CATEGORIAS = ("bug", "duvida", "acesso", "lentidao", "melhoria", "cobranca", "outro")
Categoria = Literal["bug", "duvida", "acesso", "lentidao", "melhoria", "cobranca", "outro"]


class Triagem(BaseModel):
    """O que o agente do SAC entendeu do chamado. Sugestão: quem decide é o operador."""

    resumo: str
    categoria: Categoria
    gravidade_sugerida: GravidadeChamado
    motivo_gravidade: str
    proxima_acao: str
    rascunho_resposta: str
    bugs_relacionados: List[int] = Field(default_factory=list)
    feita_por: str = Field(..., description="Modelo usado, ou 'regras' quando a IA não está configurada")
    feita_em: datetime


class LerMensagemSac(_Entrada):
    texto: str = Field(..., min_length=3, max_length=20000, description="A mensagem como chegou (e-mail, WhatsApp, ligação anotada)")
    remetente: Optional[str] = Field(None, max_length=254)


class LeituraSac(BaseModel):
    """Rascunho de chamado que o agente montou a partir da mensagem: o operador confere e cria."""

    empresa_id: Optional[int]
    empresa_nome: Optional[str]
    aberto_por_id: Optional[int]
    aberto_por_nome: Optional[str]
    canal: Literal["sac", "email", "telefone"]
    titulo: str
    descricao: str
    gravidade: GravidadeChamado
    categoria: Categoria
    observacao: Optional[str] = Field(None, description="Ex.: remetente não reconhecido")
    feita_por: str


class EmailSac(BaseModel):
    """Webhook do e-mail do SAC (encaminhador de e-mails). Formato simples; veja o README para mapear o seu provedor."""

    model_config = ConfigDict(extra="ignore")

    de: str = Field(..., min_length=3, max_length=320)
    assunto: Optional[str] = Field(None, max_length=500)
    texto: str = Field(..., min_length=1, max_length=50000)


class MensagemSacRead(BaseModel):
    id: int
    canal: str
    remetente: str
    assunto: Optional[str]
    texto: str
    recebida_em: datetime
    empresa_id: Optional[int]
    empresa_nome: Optional[str]
    chamado_id: Optional[int]


# ---------- Bugs (rastreador) ----------


class ErroRastreado(BaseModel):
    """O que o rastreador do app manda quando algo quebra: só o código (a API limpa de novo ao receber)."""

    model_config = ConfigDict(extra="ignore")

    tipo: str = Field("Error", max_length=120)
    mensagem: str = Field(..., min_length=1, max_length=1000)
    pilha: List[str] = Field(default_factory=list, max_length=60)
    rota: Optional[str] = Field(None, max_length=500)
    versao: Optional[str] = Field(None, max_length=40)
    navegador: Optional[str] = Field(None, max_length=60)

    @field_validator("pilha")
    @classmethod
    def _cortar(cls, v: List[str]) -> List[str]:
        return [str(q)[:300] for q in v[:60]]


class BugResumo(BaseModel):
    id: int
    origem: str
    tipo: str
    titulo: str
    onde: Optional[str]
    status: str
    ocorrencias: int
    empresas: int
    primeira_vez: datetime
    ultima_vez: datetime
    ultima_versao: Optional[str]


class BugRead(BugResumo):
    pilha: List[str]
    nota: Optional[str]
    rotas: List[str]
    navegadores: List[str]
    versoes: List[str]
    cidades: List[str]
    resolvido_em: Optional[datetime]


class AtualizarBug(_Entrada):
    status: Optional[Literal["aberto", "resolvido", "ignorado"]] = None
    nota: Optional[str] = Field(None, max_length=5000)


# ---------- Mente pensante (Claude) ----------


class NovaConversaMente(_Entrada):
    texto: str = Field(..., min_length=1, max_length=20000)
    bug_id: Optional[IdBanco] = Field(None, description="Começa a conversa já com este bug em mãos")


class MensagemMenteRead(BaseModel):
    id: int
    papel: str
    texto: str
    criado_em: datetime


class ConversaMenteResumo(BaseModel):
    id: int
    titulo: str
    situacao: str
    bug_id: Optional[int]
    erro: Optional[str]
    criada_em: datetime
    atualizada_em: datetime


class ConversaMenteRead(ConversaMenteResumo):
    mensagens: List[MensagemMenteRead]


# ---------- Central ----------


class OcorrenciaRead(BaseModel):
    id: int
    empresa_id: Optional[int]
    empresa_nome: Optional[str]
    bug_id: Optional[int]
    origem: str
    tipo: str
    mensagem: str
    rota: Optional[str]
    versao: Optional[str]
    navegador: Optional[str]
    ip: Optional[str]
    cidade: Optional[str]
    estado: Optional[str]
    pais: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    criado_em: datetime
    resolvida_em: Optional[datetime]


class ResumoCentral(BaseModel):
    logados_agora: int
    sessoes_24h: int
    tempo_medio_minutos_7d: Optional[float]
    ips_publicos_24h: int
    bugs_abertos: int
    bugs_novos_24h: int
    chamados_abertos: int
    chamados_criticos: int
    chamados_esperando_suporte: int
    sac_na_caixa: int
    ocorrencias_24h: int
    empresas_ativas: int
    mapa_disponivel: bool = Field(..., description="A base de localização por IP está instalada")
    operador_ve_conteudo: bool
    sac_com_ia: bool
    mente_configurada: bool


class PontoMapa(BaseModel):
    tipo: Literal["pessoas", "ocorrencia"]
    id: str
    latitude: float
    longitude: float
    rotulo: str
    detalhe: Optional[str]
    situacao: Optional[str]
    quantidade: int = 1
    empresa_nome: Optional[str]
    quando: Optional[datetime]
    bug_id: Optional[int] = None


class IpPublico(BaseModel):
    ip: str
    cidade: Optional[str]
    estado: Optional[str]
    pais: Optional[str]
    empresas: List[str]
    pessoas_agora: int
    pessoas_24h: int
    erros_24h: int
    visto_em: datetime


class PessoaOnline(BaseModel):
    usuario_id: int
    nome: str
    empresa_nome: Optional[str]
    ip: Optional[str]
    cidade: Optional[str]
    estado: Optional[str]
    desde: datetime
    visto_em: datetime


ChamadoRead.model_rebuild()

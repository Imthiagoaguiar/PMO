"""Esquemas da central de suporte: chamados, acesso de suporte com consentimento, agentes e indicadores."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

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
    agente_id: Optional[IdBanco] = None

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
    agente_id: Optional[IdBanco] = None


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
    agente_id: Optional[int]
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


# ---------- Agentes ----------


class RegistroAgente(_Entrada):
    codigo: str = Field(..., min_length=8, max_length=40, description="Código de instalação da empresa (TI/RH)")
    nome: str = Field(..., min_length=1, max_length=100, description="Nome do computador")
    sistema: str = Field(..., min_length=1, max_length=100)
    versao: str = Field(..., min_length=1, max_length=30)


class AgenteRegistrado(BaseModel):
    agente_id: int
    token: str = Field(..., description="Guarde: é a identidade do agente (só aparece agora)")
    intervalo_segundos: int


class Metricas(_Entrada):
    cpu_pct: Optional[float] = Field(None, ge=0, le=100)
    memoria_pct: Optional[float] = Field(None, ge=0, le=100)
    disco_pct: Optional[float] = Field(None, ge=0, le=100)
    latencia_ms: Optional[float] = Field(None, ge=0, le=600_000)
    ligado_ha_horas: Optional[float] = Field(None, ge=0, le=1_000_000)


class StatusDoAgente(_Entrada):
    versao: Optional[str] = Field(None, max_length=30)
    metricas: Metricas = Field(default_factory=Metricas)
    api_ok: bool = True
    erros: List[str] = Field(default_factory=list, max_length=20)

    @field_validator("erros")
    @classmethod
    def _cortar(cls, v: List[str]) -> List[str]:
        return [e.strip()[:500] for e in v if e and e.strip()]


class RespostaStatus(BaseModel):
    intervalo_segundos: int
    situacao: str


class AgenteRead(BaseModel):
    id: int
    empresa_id: int
    empresa_nome: str
    nome: str
    sistema: str
    versao: str
    registrado_em: datetime
    visto_em: Optional[datetime]
    situacao: Literal["ok", "alerta", "erro", "desligado", "revogado"]
    ip: Optional[str]
    cidade: Optional[str]
    estado: Optional[str]
    pais: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    metricas: Optional[Dict[str, Any]]
    ultimo_erro: Optional[str]


class CodigoAgente(BaseModel):
    codigo: str = Field(..., description="Só aparece agora: anote para instalar o agente nos computadores")
    criado_em: datetime


class InfoCodigoAgente(BaseModel):
    existe: bool
    criado_em: Optional[datetime]


# ---------- Central ----------


class OcorrenciaRead(BaseModel):
    id: int
    empresa_id: Optional[int]
    empresa_nome: Optional[str]
    agente_id: Optional[int]
    agente_nome: Optional[str]
    origem: str
    tipo: str
    mensagem: str
    rota: Optional[str]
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
    agentes_total: int
    agentes_online: int
    agentes_com_problema: int
    agentes_desligados: int
    chamados_abertos: int
    chamados_criticos: int
    chamados_esperando_suporte: int
    ocorrencias_24h: int
    empresas_ativas: int
    mapa_disponivel: bool = Field(..., description="A base de localização por IP está instalada")
    operador_ve_conteudo: bool


class PontoMapa(BaseModel):
    tipo: Literal["agente", "pessoas", "ocorrencia"]
    id: str
    latitude: float
    longitude: float
    rotulo: str
    detalhe: Optional[str]
    situacao: Optional[str]
    quantidade: int = 1
    empresa_nome: Optional[str]
    quando: Optional[datetime]


class IpPublico(BaseModel):
    ip: str
    cidade: Optional[str]
    estado: Optional[str]
    pais: Optional[str]
    empresas: List[str]
    pessoas_agora: int
    pessoas_24h: int
    agentes: int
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


class ErroDoApp(_Entrada):
    """Erro de tela que o próprio OMPY manda (sem dados do projeto: só a mensagem técnica e a tela)."""

    mensagem: str = Field(..., min_length=1, max_length=500)
    rota: Optional[str] = Field(None, max_length=200)

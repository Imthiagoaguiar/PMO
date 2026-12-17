import math
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Any, Dict, Generic, List, Literal, Optional, TypeVar

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models import FASES_WATERFALL, MAX_FASES, CategoriaOrcamento, CorMarco, FarolPilar, FormaMarco, TipoDependencia, chave_da_fase, GravidadeAchado, StatusImportacao, PapelProjeto, PapelUsuario, ProvedorAuth, StatusProjeto
from app.security import ID_MAXIMO
from app.texto import normalizar

# NIST 800-63B: comprimento importa mais que regras de "caractere especial".
# Limite máximo evita DoS com senhas gigantes no Argon2.
SENHA_MIN, SENHA_MAX = 12, 128

T = TypeVar("T")

# ID enviado no corpo (responsável, pilar, fase, membro...): de 1 a 2^31-1, o INTEGER do Postgres.
IdBanco = Annotated[int, Field(ge=1, le=ID_MAXIMO)]


class Pagina(BaseModel, Generic[T]):
    itens: List[T]
    total: int
    limite: int
    offset: int

# Datas fora daqui são erro de digitação (ex.: 2062 em vez de 2026) e, perto do ano 9999,
# somar dias úteis estoura o calendário do Python.
DATA_MINIMA, DATA_MAXIMA = date(1900, 1, 1), date(2199, 12, 31)


_DATA_CIVIL = re.compile(r"\d{4}-\d{2}-\d{2}")


def _so_data_civil(v: Any) -> Any:
    """
    Datas do cronograma são datas CIVIS (o "dia 15" em São Paulo), sem hora e sem fuso.
    Recusamos "2026-03-14T23:30:00-03:00", "...Z" e timestamps: para virar um dia, alguém teria de
    escolher um fuso, e é aí que o dia 14 vira 15. O front manda o valor do <input type="date">.
    """
    if isinstance(v, datetime):  # (datetime é subclasse de date)
        raise ValueError("envie só a data, no formato AAAA-MM-DD (sem hora nem fuso)")
    if isinstance(v, date):
        return v
    if isinstance(v, str) and _DATA_CIVIL.fullmatch(v.strip()):
        return v.strip()
    raise ValueError("envie só a data, no formato AAAA-MM-DD (sem hora nem fuso)")


def _data_no_intervalo(v: date) -> date:
    if not DATA_MINIMA <= v <= DATA_MAXIMA:
        raise ValueError(f"data fora do intervalo aceito ({DATA_MINIMA.year} a {DATA_MAXIMA.year})")
    return v


DataProjeto = Annotated[date, BeforeValidator(_so_data_civil), AfterValidator(_data_no_intervalo)]


def _em_utc(v: datetime) -> datetime:
    # SQLite devolve sem fuso (gravamos em UTC); Postgres devolve no fuso da sessão. Saída: sempre UTC.
    return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v.astimezone(timezone.utc)


# Instante (não data civil): sai sempre com "+00:00", para o navegador converter para a hora local.
InstanteUTC = Annotated[datetime, AfterValidator(_em_utc)]

# Formatos de data aceitos nas células de texto da planilha (CSV ou Excel com texto).
FORMATOS_DATA = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%Y-%m-%d %H:%M:%S")


# ---------- Entrada ----------


MAX_TAREFAS_NA_CRIACAO = 300
_FASE_POR_NOME = {normalizar(f): f for f in FASES_WATERFALL}


class TarefaNova(BaseModel):
    descricao: str = Field(..., min_length=1, max_length=500)
    duracao_dias_uteis: Optional[int] = Field(None, ge=1, le=1000)
    responsavel: Optional[str] = Field(None, max_length=150)

    @field_validator("descricao", "responsavel", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)


class FaseNova(BaseModel):
    fase: str = Field(
        ..., min_length=1, max_length=50,
        description="Nome da fase: uma do Waterfall (aceita sem acento/maiúsculas) ou uma fase própria",
    )
    tarefas: List[TarefaNova] = Field(default_factory=list, max_length=100)

    @field_validator("fase", mode="before")
    @classmethod
    def _nome(cls, v: Any) -> Any:
        if not isinstance(v, str):
            return v
        v = " ".join(v.split())
        # "execucao" vira "Execução": as fases do Waterfall ficam com o nome oficial.
        return _FASE_POR_NOME.get(normalizar(v), v)


class ProjetoManualCreate(BaseModel):
    nome_projeto: str = Field(..., min_length=3, max_length=200)
    orcamento_aprovado: Optional[Decimal] = Field(None, ge=0, max_digits=14, decimal_places=2)
    data_inicio: Optional[DataProjeto] = Field(None, description="Também é o início do cronograma encadeado")
    prazo_final: DataProjeto = Field(..., description="Prazo final comprometido (obrigatório). Mudar depois exige motivo")
    area_id: Optional[IdBanco] = Field(None, description="Área do projeto (obrigatória para quem está em mais de uma)")
    modelo_fases: Literal["waterfall", "em_branco"] = Field(
        "waterfall",
        description='"waterfall": nasce com as 5 fases (Iniciação... Encerramento); "em_branco": só com as fases de `fases`',
    )
    fases: List[FaseNova] = Field(
        default_factory=list, max_length=MAX_FASES,
        description="Opcional: tarefas iniciais (o mesmo formato que POST /projetos/ia devolve)",
    )

    @field_validator("nome_projeto", mode="before")
    @classmethod
    def _strip_nome(cls, v: Any) -> Any:
        if isinstance(v, str) and "\x00" in v:  # formulário multipart da importação (o JSON o middleware barra)
            raise ValueError("caractere inválido (NUL) no nome")
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _cronograma(self) -> "ProjetoManualCreate":
        if self.data_inicio and self.prazo_final < self.data_inicio:
            raise ValueError("o prazo final não pode ser antes da data de início")
        nomes = [chave_da_fase(f.fase) for f in self.fases]
        if len(nomes) != len(set(nomes)):
            raise ValueError("cada fase só pode aparecer uma vez em 'fases'")
        if not all(nomes):
            raise ValueError("nome de fase vazio")
        padrao = {chave_da_fase(t) for t in FASES_WATERFALL} if self.modelo_fases == "waterfall" else set()
        if len(padrao | set(nomes)) > MAX_FASES:
            raise ValueError(f"no máximo {MAX_FASES} fases por projeto")
        tarefas = [t for f in self.fases for t in f.tarefas]
        if len(tarefas) > MAX_TAREFAS_NA_CRIACAO:
            raise ValueError(f"no máximo {MAX_TAREFAS_NA_CRIACAO} tarefas por projeto na criação")
        if self.data_inicio is None and any(t.duracao_dias_uteis for t in tarefas):
            raise ValueError("informe data_inicio para calcular as datas das tarefas com duração")
        return self


class TarefaPlanilha(BaseModel):
    """Valida uma linha da planilha antes de virar uma Tarefa."""

    fase: str = Field(..., min_length=1)
    descricao: str = Field(..., min_length=1, max_length=500)
    data_inicio: Optional[DataProjeto] = None
    data_fim: Optional[DataProjeto] = None
    responsavel: Optional[str] = Field(None, max_length=150)
    percentual_conclusao: int = Field(0, ge=0, le=100)
    pilar: Optional[str] = Field(None, max_length=60)

    @field_validator("fase", "descricao", "responsavel", "pilar", mode="before")
    @classmethod
    def _texto(cls, v: Any) -> Optional[str]:
        # Excel pode entregar números em colunas de texto; normaliza tudo para str.
        if v is None:
            return None
        texto = str(v).replace("\x00", "").strip()  # lixo de exportação de outros sistemas
        return texto or None

    @field_validator("data_inicio", "data_fim", mode="before")
    @classmethod
    def _data(cls, v: Any) -> Optional[date]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, datetime):  # inclui pandas.Timestamp
            return v.date()
        if isinstance(v, date):
            return v
        texto = str(v).strip()
        for formato in FORMATOS_DATA:
            try:
                return datetime.strptime(texto, formato).date()
            except ValueError:
                continue
        raise ValueError(f"data inválida '{texto}' (use DD/MM/AAAA)")

    @field_validator("percentual_conclusao", mode="before")
    @classmethod
    def _percentual(cls, v: Any) -> int:
        if v is None or (isinstance(v, str) and not v.strip()):
            return 0
        if isinstance(v, str):
            v = v.replace("%", "").replace(",", ".").strip()
        try:
            numero = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"percentual inválido '{v}'")
        if not math.isfinite(numero):  # "inf", "nan", "1e400"
            raise ValueError(f"percentual inválido '{v}'")
        return math.floor(numero + 0.5)  # 50,5 -> 51 (round() do Python daria 50)

    @model_validator(mode="after")
    def _datas_coerentes(self) -> "TarefaPlanilha":
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            raise ValueError("data_fim não pode ser anterior à data_inicio")
        return self


# ---------- Saída ----------


def _proibir_nulos(modelo: BaseModel, campos: tuple) -> None:
    """Em PATCH, omitir um campo = não alterar; enviar null em campo obrigatório = erro."""
    nulos = [c for c in campos if c in modelo.model_fields_set and getattr(modelo, c) is None]
    if nulos:
        raise ValueError(f"Os campos {', '.join(nulos)} não podem ser nulos.")


def _strip_ou_none(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


class ProjetoUpdate(BaseModel):
    nome_projeto: Optional[str] = Field(None, min_length=3, max_length=200)
    orcamento_aprovado: Optional[Decimal] = Field(None, ge=0, max_digits=14, decimal_places=2)
    data_inicio: Optional[DataProjeto] = None
    status: Optional[StatusProjeto] = None
    seguir_ordem_fases: Optional[bool] = Field(
        None, description="true: a fase atual é a primeira, na ordem, com pendência; false: fases em paralelo",
    )
    versao: Optional[int] = Field(
        None, ge=1, le=ID_MAXIMO,
        description="Versão que você leu/editou. Se alguém salvou depois dela, a resposta é 409 (nada é sobrescrito).",
    )

    @field_validator("nome_projeto", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _obrigatorios(self) -> "ProjetoUpdate":
        _proibir_nulos(self, ("nome_projeto", "status", "seguir_ordem_fases"))
        return self


class TarefaCreate(BaseModel):
    descricao: str = Field(..., min_length=1, max_length=500)
    data_inicio: Optional[DataProjeto] = None
    data_fim: Optional[DataProjeto] = None
    responsavel: Optional[str] = Field(None, max_length=150, description="Nome livre (pessoa sem conta)")
    responsavel_id: Optional[IdBanco] = Field(None, description="Usuário membro do projeto")
    pilar_id: Optional[IdBanco] = Field(None, description="Pilar (frente de trabalho) deste projeto")
    percentual_conclusao: int = Field(0, ge=0, le=100)
    duracao_dias_uteis: Optional[int] = Field(
        None, ge=1, le=1000,
        description="Calcula a data_fim a partir da data_inicio, pulando fins de semana e feriados nacionais",
    )
    depende_de_id: Optional[IdBanco] = Field(
        None,
        description="Tarefa que precisa terminar antes (só começa depois dela): sem data_inicio, o início vira o dia "
                    "útil seguinte ao término dela; com data_inicio antes disso, é empurrado para lá",
    )

    @field_validator("descricao", "responsavel", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _datas(self) -> "TarefaCreate":
        if self.data_inicio and self.data_fim and self.data_fim < self.data_inicio:
            raise ValueError("data_fim não pode ser anterior à data_inicio")
        if self.duracao_dias_uteis is not None:
            if self.data_fim is not None:
                raise ValueError("informe data_fim OU duracao_dias_uteis, não os dois")
            if self.data_inicio is None and self.depende_de_id is None:
                raise ValueError("duracao_dias_uteis exige data_inicio (ou depende_de_id)")
        return self


class TarefaUpdate(BaseModel):
    fase_id: Optional[IdBanco] = Field(None, description="Move a tarefa para outra fase do mesmo projeto")
    descricao: Optional[str] = Field(None, min_length=1, max_length=500)
    data_inicio: Optional[DataProjeto] = None
    data_fim: Optional[DataProjeto] = None
    responsavel: Optional[str] = Field(None, max_length=150)
    responsavel_id: Optional[IdBanco] = Field(None, description="null remove o responsável")
    pilar_id: Optional[IdBanco] = Field(None, description="null tira a tarefa do pilar")
    percentual_conclusao: Optional[int] = Field(None, ge=0, le=100)
    duracao_dias_uteis: Optional[int] = Field(
        None, ge=1, le=1000,
        description="Calcula a data_fim a partir da data_inicio, pulando fins de semana e feriados nacionais",
    )
    versao: Optional[int] = Field(
        None, ge=1, le=ID_MAXIMO,
        description="Versão que você leu/editou. Se alguém salvou depois dela, a resposta é 409 (nada é sobrescrito).",
    )

    @field_validator("descricao", "responsavel", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _obrigatorios(self) -> "TarefaUpdate":
        _proibir_nulos(self, ("fase_id", "descricao", "percentual_conclusao", "duracao_dias_uteis"))
        if "duracao_dias_uteis" in self.model_fields_set and "data_fim" in self.model_fields_set:
            raise ValueError("informe data_fim OU duracao_dias_uteis, não os dois")
        return self


class TarefaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fase_id: int
    descricao: str
    data_inicio: Optional[date]
    data_fim: Optional[date]
    responsavel: Optional[str]
    responsavel_id: Optional[int]
    pilar_id: Optional[int] = None
    percentual_conclusao: int
    concluida_em: Optional[InstanteUTC] = Field(None, description="Quando chegou a 100% (nulo se aberta)")
    versao: int = Field(..., description="Envie de volta no PATCH (bloqueio otimista)")


# ---------- Dependências ----------


class DependenciaCreate(BaseModel):
    predecessora_id: IdBanco = Field(..., description="A: a tarefa que precisa terminar antes")
    sucessora_id: IdBanco = Field(..., description="B: a tarefa que depende de A")
    tipo: TipoDependencia = Field(
        TipoDependencia.INICIO_APOS_FIM,
        description="inicio_apos_fim: B só começa depois que A terminar; fim_apos_fim: B só termina depois de A",
    )
    ajustar_datas: bool = Field(True, description="Empurra as datas de B (e de quem depende de B) para depois de A")


class DependenciaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    predecessora_id: int
    sucessora_id: int
    tipo: TipoDependencia


class DependenciaCriada(BaseModel):
    dependencia: DependenciaRead
    reprogramadas: List["TarefaRead"] = Field(default_factory=list, description="Tarefas cujas datas foram empurradas")


class Reprogramacao(BaseModel):
    reprogramadas: List["TarefaRead"]


# ---------- Marcos da linha do tempo ----------


class MarcoBase(BaseModel):
    @field_validator("titulo", "descricao", mode="before", check_fields=False)
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)


class MarcoCreate(MarcoBase):
    titulo: str = Field(..., min_length=1, max_length=80, description="Ex.: Pré-entrega, Go-live, Auditoria")
    descricao: Optional[str] = Field(None, max_length=500)
    data: DataProjeto
    data_fim: Optional[DataProjeto] = Field(None, description="Só na forma 'faixa' (um período)")
    forma: FormaMarco = FormaMarco.BANDEIRA
    cor: CorMarco = CorMarco.AZUL

    @model_validator(mode="after")
    def _periodo(self) -> "MarcoCreate":
        conferir_periodo_do_marco(self.forma, self.data, self.data_fim)
        return self


class MarcoUpdate(MarcoBase):
    titulo: Optional[str] = Field(None, min_length=1, max_length=80)
    descricao: Optional[str] = Field(None, max_length=500)
    data: Optional[DataProjeto] = None
    data_fim: Optional[DataProjeto] = None
    forma: Optional[FormaMarco] = None
    cor: Optional[CorMarco] = None
    versao: Optional[int] = Field(None, ge=1, le=ID_MAXIMO, description="Bloqueio otimista (409 se alguém salvou antes)")

    @model_validator(mode="after")
    def _obrigatorios(self) -> "MarcoUpdate":
        _proibir_nulos(self, ("titulo", "data", "forma", "cor"))
        return self


def conferir_periodo_do_marco(forma: FormaMarco, data: date, data_fim: Optional[date]) -> None:
    if forma == FormaMarco.FAIXA:
        if data_fim is None:
            raise ValueError("a faixa precisa de data_fim (o fim do período)")
        if data_fim < data:
            raise ValueError("data_fim não pode ser anterior à data")
    elif data_fim is not None:
        raise ValueError("só a forma 'faixa' tem data_fim; os outros marcos são um dia só")


class MarcoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    titulo: str
    descricao: Optional[str]
    data: date
    data_fim: Optional[date]
    forma: FormaMarco
    cor: CorMarco
    versao: int


# ---------- Orçamento ----------

# Aceita negativo (estorno); o Dinheiro dos pilares, mais abaixo, não.
ValorMonetario = Annotated[Decimal, Field(max_digits=14, decimal_places=2)]


MAX_MESES_ITEM = 120
Justificativa = Annotated[Optional[str], Field(None, max_length=1000, description="Por que o gasto está estourando o item")]


class MesOrcamento(BaseModel):
    """Valor orçado de um item num mês."""

    mes: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="AAAA-MM", examples=["2026-03"])
    valor: ValorMonetario = Field(..., ge=0)

    @field_validator("mes")
    @classmethod
    def _ano_valido(cls, v: str) -> str:
        if not 2000 <= int(v[:4]) <= 2100:
            raise ValueError("ano fora do intervalo aceito (2000 a 2100)")
        return v


def _meses_sem_repetir(meses: Optional[List[MesOrcamento]]) -> None:
    if meses and len({m.mes for m in meses}) != len(meses):
        raise ValueError("cada mês só pode aparecer uma vez no item")


class ItemOrcamentoCreate(BaseModel):
    descricao: str = Field(..., min_length=1, max_length=150)
    categoria: CategoriaOrcamento = CategoriaOrcamento.OPEX
    pilar_id: Optional[IdBanco] = Field(None, description="Pilar deste projeto (o financeiro do pilar passa a vir daqui)")
    valor_orcado: Optional[ValorMonetario] = Field(None, ge=0, description="Total. Com `meses`, é a soma deles (este campo é ignorado)")
    meses: Optional[List[MesOrcamento]] = Field(None, max_length=MAX_MESES_ITEM, description="Orçado mês a mês")

    @field_validator("descricao", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _valor_ou_meses(self) -> "ItemOrcamentoCreate":
        _meses_sem_repetir(self.meses)
        if self.valor_orcado is None and not self.meses:
            raise ValueError("informe o valor orçado ou os valores por mês")
        return self


class ItemOrcamentoUpdate(BaseModel):
    descricao: Optional[str] = Field(None, min_length=1, max_length=150)
    categoria: Optional[CategoriaOrcamento] = None
    pilar_id: Optional[IdBanco] = Field(None, description="null tira o item do pilar")
    valor_orcado: Optional[ValorMonetario] = Field(None, ge=0, description="Ignorado quando o item tem valores por mês")
    meses: Optional[List[MesOrcamento]] = Field(
        None, max_length=MAX_MESES_ITEM, description="Orçado mês a mês; [] volta ao valor total único (o atual)",
    )
    valor_realizado: Optional[ValorMonetario] = Field(
        None, ge=0, description="Novo valor GASTO do item: o sistema lança um ajuste com a diferença (fica no histórico)",
    )
    justificativa: Justificativa
    versao: Optional[int] = Field(None, ge=1, le=ID_MAXIMO, description="Bloqueio otimista (409 se alguém salvou antes)")

    @field_validator("descricao", "justificativa", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _obrigatorios(self) -> "ItemOrcamentoUpdate":
        _proibir_nulos(self, ("descricao", "categoria", "valor_orcado", "meses", "valor_realizado"))
        _meses_sem_repetir(self.meses)
        return self


class LancamentoCreate(BaseModel):
    item_id: IdBanco
    data: DataProjeto
    descricao: str = Field(..., min_length=1, max_length=200)
    documento: Optional[str] = Field(None, max_length=60, description="Nota fiscal, pedido de compra...")
    valor: ValorMonetario = Field(..., description="Gasto (positivo) ou estorno (negativo); zero não")
    projetado: bool = Field(False, description="Gasto futuro previsto: fica fora do realizado e entra na previsão final")
    justificativa: Justificativa

    @field_validator("descricao", "documento", "justificativa", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @field_validator("valor")
    @classmethod
    def _nao_zero(cls, v: Decimal) -> Decimal:
        if v == 0:
            raise ValueError("o valor não pode ser zero")
        return v


class LancamentoUpdate(BaseModel):
    item_id: Optional[IdBanco] = None
    data: Optional[DataProjeto] = None
    descricao: Optional[str] = Field(None, min_length=1, max_length=200)
    documento: Optional[str] = Field(None, max_length=60)
    valor: Optional[ValorMonetario] = None
    justificativa: Justificativa

    @field_validator("descricao", "documento", "justificativa", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _obrigatorios(self) -> "LancamentoUpdate":
        _proibir_nulos(self, ("item_id", "data", "descricao", "valor"))
        if self.valor == 0:
            raise ValueError("o valor não pode ser zero")
        return self


class LancamentoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    data: date
    descricao: str
    documento: Optional[str]
    valor: Decimal
    projetado: bool
    justificativa: Optional[str]
    criado_por: Optional["UsuarioResumo"] = None
    criado_em: InstanteUTC


class ConfirmarProjetado(BaseModel):
    """O gasto projetado aconteceu: vira realizado (com a data e o valor reais)."""

    data: Optional[DataProjeto] = Field(None, description="Quando aconteceu (padrão: hoje)")
    valor: Optional[ValorMonetario] = Field(None, description="Valor real, se diferente do projetado")
    justificativa: Justificativa

    @field_validator("justificativa", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @field_validator("valor")
    @classmethod
    def _nao_zero(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        if v == 0:
            raise ValueError("o valor não pode ser zero")
        return v


class ItemOrcamentoRead(BaseModel):
    id: int
    descricao: str
    categoria: CategoriaOrcamento
    pilar_id: Optional[int]
    pilar_nome: Optional[str]
    valor_orcado: Decimal
    valor_realizado: Decimal
    valor_projetado: Decimal = Field(..., description="Soma dos lançamentos projetados (futuros)")
    previsao: Decimal = Field(..., description="Realizado + projetado")
    saldo: Decimal = Field(..., description="Orçado - realizado (negativo = estourou)")
    execucao: Optional[float] = Field(None, description="Realizado / orçado, em %")
    estourado: bool
    justificativa: Optional[str] = Field(None, description="A justificativa de estouro mais recente do item")
    meses: List[MesOrcamento] = Field(default_factory=list, description="Orçado mês a mês (vazio = valor total único)")
    lancamentos: int = Field(..., description="Quantos lançamentos (realizados e projetados) o item tem")
    versao: int


class TotalOrcamento(BaseModel):
    chave: str = Field(..., description="Categoria (capex/opex) ou id do pilar")
    nome: str
    orcado: Decimal
    realizado: Decimal
    projetado: Decimal = Decimal("0")


class PontoCurva(BaseModel):
    mes: str = Field(..., description="AAAA-MM")
    realizado_no_mes: Decimal
    realizado_acumulado: Decimal
    planejado_no_mes: Optional[Decimal] = Field(None, description="Orçado previsto para o mês")
    planejado_acumulado: Optional[Decimal] = Field(
        None, description="Orçado acumulado: os valores por mês dos itens; itens sem meses, distribuídos por igual no período",
    )
    projetado_no_mes: Decimal = Decimal("0")
    previsto_acumulado: Optional[Decimal] = Field(None, description="Realizado + projetado acumulados (só com projetados)")


class AlertaOrcamento(BaseModel):
    nivel: Literal["alto", "medio", "info"]
    mensagem: str


class ResumoOrcamento(BaseModel):
    orcamento_aprovado: Optional[Decimal] = Field(None, description="O valor aprovado do projeto (cadastro)")
    total_orcado: Decimal = Field(..., description="Soma dos itens")
    total_realizado: Decimal
    total_projetado: Decimal = Field(..., description="Gastos futuros previstos (lançamentos projetados)")
    saldo: Decimal
    execucao: Optional[float] = Field(None, description="Realizado / orçado, em %")
    avanco_fisico: float = Field(..., description="% concluído do cronograma")
    previsao_final: Decimal = Field(..., description="Custo previsto ao final: realizado + projetado")
    previsao_ritmo: Optional[Decimal] = Field(
        None, description="Referência: custo ao final no ritmo atual, realizado / avanço físico (EAC). Só a partir de 10% de avanço",
    )
    itens: List[ItemOrcamentoRead]
    por_categoria: List[TotalOrcamento]
    por_pilar: List[TotalOrcamento]
    curva: List[PontoCurva]
    alertas: List[AlertaOrcamento]


# ---------- Anexos ----------


class AnexoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tarefa_id: Optional[int] = Field(None, description="Nulo se a tarefa foi excluída (o arquivo continua no histórico)")
    tarefa_descricao: str
    nome_original: str
    tamanho: int = Field(..., description="Bytes")
    tipo_mime: str
    sha256: str
    enviado_por: Optional["UsuarioResumo"] = None
    enviado_em: InstanteUTC


# ---------- Gargalos ----------


class GrupoGargalo(BaseModel):
    nome: str
    tarefas_com_prazo: int
    entregues_no_prazo: int
    entregues_atrasadas: int
    abertas_atrasadas: int
    dias_atraso_entregues: int = Field(..., description="Soma dos dias de atraso das tarefas entregues depois do prazo")
    dias_atraso_abertas: int = Field(..., description="Soma dos dias de atraso das tarefas ainda abertas e vencidas")
    atraso_medio: Optional[float] = Field(None, description="Dias, entre as tarefas atrasadas (entregues ou abertas)")
    pior_atraso: int
    pontualidade: Optional[float] = Field(None, description="% das entregues (com data conhecida) que saíram no prazo")


class TarefaGargalo(BaseModel):
    tarefa_id: int
    descricao: str
    fase: str
    pilar: Optional[str]
    responsavel: Optional[str]
    prazo: date
    dias_atraso: int
    situacao: Literal["entregue_atrasada", "aberta_atrasada"]


class Gargalos(BaseModel):
    """Dias corridos. Entregue = chegou a 100% (data registrada desde 20/11/2026 ou recuperada do histórico)."""

    dias_atraso_total: int
    pontualidade: Optional[float]
    entregues_sem_data: int = Field(..., description="Concluídas sem data de conclusão conhecida (fora das contas de atraso)")
    por_fase: List[GrupoGargalo]
    por_pilar: List[GrupoGargalo]
    por_responsavel: List[GrupoGargalo]
    piores: List[TarefaGargalo] = Field(..., description="As 10 tarefas com mais dias de atraso")


# ---------- Curva S ----------


class PontoCurvaS(BaseModel):
    data: date
    planejado_pct: float = Field(..., description="% do cronograma que deveria estar feito (ponderado pela duração)")
    realizado_pct: Optional[float] = Field(None, description="% feito de fato naquele dia (nulo no futuro)")
    planejado_rs: Optional[Decimal] = Field(None, description="Orçado distribuído pela curva física planejada")
    realizado_rs: Optional[Decimal] = Field(None, description="Lançamentos acumulados até a data")


class CurvaS(BaseModel):
    pontos: List[PontoCurvaS]
    tarefas_sem_datas: int = Field(..., description="Fora da curva: sem início ou término")
    com_orcamento: bool
    planejado_hoje: Optional[float] = None
    realizado_hoje: Optional[float] = None
    desvio_pp: Optional[float] = Field(None, description="Realizado - planejado hoje, em pontos percentuais")
    idp: Optional[float] = Field(None, description="Índice de desempenho de prazo: realizado / planejado (< 1 = atrasado)")
    planejado_rs_hoje: Optional[Decimal] = None
    realizado_rs_hoje: Optional[Decimal] = None


# ---------- Feedback de áreas e pessoas ----------


class NumerosFeedback(BaseModel):
    tarefas: int
    entregues: int
    no_prazo: int
    antecipadas: int
    entregues_atrasadas: int
    atraso_medio: Optional[float] = Field(None, description="Dias, entre as entregues com atraso")
    pontualidade: Optional[int] = Field(None, description="% das entregues que saíram no prazo")
    abertas: int
    abertas_vencidas: int
    maior_atraso_aberto: int = Field(..., description="Dias da tarefa em aberto mais atrasada")
    reaberturas: int = Field(..., description="Vezes que uma tarefa saiu de 100% (retrabalho)")
    sem_prazo: int


class FeedbackEntidade(BaseModel):
    chave: str = Field(..., description="Para pedir o texto da IA")
    nome: str
    numeros: NumerosFeedback
    pontos_fortes: List[str]
    pontos_a_melhorar: List[str]
    observacao: Optional[str] = None


class Feedback(BaseModel):
    """Visível só para o dono do projeto e administradores."""

    pessoas: List[FeedbackEntidade]
    areas: List[FeedbackEntidade]
    pontualidade_projeto: Optional[int] = None
    atraso_medio_projeto: Optional[float] = None


# ---------- Tempo de conclusão ----------


class TarefaTempo(BaseModel):
    tarefa_id: int
    descricao: str
    inicio: date
    inicio_real: bool = Field(..., description="True: saiu de 0% nessa data (histórico). False: usou o início planejado")
    concluida: date
    dias_uteis: int = Field(..., description="Do início à conclusão, os dois dias inclusive, sem fins de semana e feriados")
    planejado_dias_uteis: Optional[int] = Field(None, description="Do início ao prazo planejados (nulo sem as duas datas)")


class TempoPessoa(BaseModel):
    chave: str
    nome: str
    concluidas: int
    media_dias: float
    mediana_dias: float
    media_planejada: Optional[float] = Field(None, description="Média planejada das mesmas tarefas (as que têm plano)")
    variacao_planejado: Optional[int] = Field(
        None, description="% a mais (+) ou a menos (-) que o planejado, somando as tarefas que têm plano")
    mais_rapida: int
    mais_lenta: int
    comparacao: Optional[str] = Field(None, description="Frase comparando com o projeto (só com dados suficientes)")
    tarefas: List[TarefaTempo] = Field(..., description="As 50 concluídas mais recentes")


class TemposConclusao(BaseModel):
    """Dias úteis do início real (1ª vez que saiu de 0%) até chegar a 100%. Dono e admins veem todos; os demais, só os próprios."""

    concluidas: int
    media_dias: Optional[float]
    mediana_dias: Optional[float]
    variacao_planejado: Optional[int]
    com_inicio_planejado: int = Field(..., description="Concluídas sem início registrado: contadas a partir do início planejado")
    sem_inicio: int = Field(..., description="Concluídas sem início real nem planejado (fora das contas)")
    sem_data_conclusao: int = Field(..., description="Concluídas sem data de conclusão conhecida (fora das contas)")
    so_os_meus: bool
    pessoas: List[TempoPessoa]


class PedidoTextoFeedback(BaseModel):
    tipo: Literal["pessoa", "area"]
    chave: str = Field(..., min_length=1, max_length=200)


class TextoFeedback(BaseModel):
    texto: str
    modelo: str


# ---------- Montador de slides ----------

TipoSlide = Literal["capa", "resumo", "curva_s", "linha_do_tempo", "marcos", "pilares", "orcamento", "gargalos",
                    "atencao", "texto"]


class SlidePedido(BaseModel):
    tipo: TipoSlide
    titulo: Optional[str] = Field(None, max_length=120, description="Vazio = o título padrão do slide")
    texto: Optional[str] = Field(None, max_length=3000, description="Só no slide de texto: um tópico por linha")
    notas: Optional[str] = Field(None, max_length=3000, description="Notas do apresentador")

    @field_validator("titulo", "texto", "notas", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _strip_ou_none(v)


class PedidoApresentacao(BaseModel):
    modelo_id: Optional[IdBanco] = Field(None, description="Modelo da empresa; vazio = visual padrão do PMO")
    slides: List[SlidePedido] = Field(..., min_length=1, max_length=40)


class ModeloApresentacaoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    tamanho: int
    enviado_por: Optional["UsuarioResumo"] = None
    enviado_em: InstanteUTC


class MinhaTarefa(TarefaRead):
    projeto_id: int
    nome_projeto: str
    fase_titulo: str
    atrasada: bool


class FaseCreate(BaseModel):
    titulo: str = Field(..., min_length=1, max_length=50)
    posicao: Optional[int] = Field(
        None, ge=1, le=MAX_FASES, description="1 = primeira. Sem posição, entra no fim.",
    )

    @field_validator("titulo", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return " ".join(v.split()) if isinstance(v, str) else v


class FaseUpdate(BaseModel):
    titulo: str = Field(..., min_length=1, max_length=50)

    @field_validator("titulo", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return " ".join(v.split()) if isinstance(v, str) else v


class OrdemFases(BaseModel):
    ids: List[IdBanco] = Field(..., min_length=1, max_length=MAX_FASES, description="Todas as fases, na nova ordem")


class FaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    titulo: str
    ordem_sequencia: int
    tarefas: List[TarefaRead] = Field(default_factory=list, description="As primeiras 200; o resto em GET /projetos/{id}/tarefas")
    total_tarefas: int = Field(0, description="Total de tarefas da fase (pode ser maior que len(tarefas))")


class ProjetoResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome_projeto: str
    orcamento_aprovado: Optional[Decimal]
    data_inicio: Optional[date]
    prazo_final: Optional[date] = Field(None, description="Prazo final comprometido (nulo só em projetos antigos)")
    status: StatusProjeto
    dono_id: int
    seguir_ordem_fases: bool = True
    versao: int = Field(..., description="Envie de volta no PATCH (bloqueio otimista)")
    area_id: Optional[int] = Field(None, description="Área do projeto (quem é dela vê o projeto)")
    percentual_conclusao: Optional[float] = Field(None, description="Andamento geral (só na listagem de projetos)")


class PermissoesProjeto(BaseModel):
    """Para o front decidir o que mostrar. A API valida tudo de novo em cada requisição."""

    editar: bool = Field(..., description="Alterar dados do projeto e o cronograma")
    gerenciar: bool = Field(..., description="Gerenciar membros, ver o feedback e o tempo de todos")
    excluir: bool = Field(False, description="Excluir o projeto: só o PMO que o criou (e o admin em testes)")
    prazo: bool = Field(False, description="Definir ou mudar o prazo final: a mesma regra de excluir")
    comentar: bool = True
    secoes: List[str] = Field(default_factory=list, description="Partes do projeto que este usuário pode ver (além do cronograma)")


class PilarResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    ordem: int
    farol: Optional[FarolPilar]


SecaoProjeto = Literal["pilares", "orcamento", "linha_do_tempo", "curva_s", "gargalos", "comentarios", "arquivos",
                      "membros", "historico"]


class ProjetoRead(ProjetoResumo):
    fases: List[FaseRead]
    pilares: List[PilarResumo] = []
    permissoes: Optional[PermissoesProjeto] = None
    area_nome: Optional[str] = None
    abas_visualizador: List[str] = Field(default_factory=list, description="O que os visualizadores podem ver (além do cronograma)")


# ---------- Prazo final ----------


class MudancaPrazo(BaseModel):
    prazo_final: DataProjeto
    motivo: Optional[str] = Field(None, max_length=1000, description="Obrigatório ao MUDAR um prazo já definido")
    versao: Optional[int] = Field(None, ge=1, le=ID_MAXIMO, description="Versão do projeto que você leu (409 se mudou)")

    @field_validator("motivo", mode="before")
    @classmethod
    def _limpar_motivo(cls, v: Any) -> Any:
        if not isinstance(v, str):
            return v
        return " ".join(v.split()) or None  # só espaços = sem motivo


class AlteracaoPrazoRead(BaseModel):
    id: int
    prazo_anterior: Optional[date] = Field(None, description="Nulo: a definição do prazo (na criação ou a 1ª vez)")
    prazo_novo: date
    dias: Optional[int] = Field(None, description="Dias corridos que o prazo andou (+ adiou, - antecipou)")
    motivo: Optional[str]
    alterado_por: Optional[str] = Field(None, description="Nome de quem mudou")
    criado_em: InstanteUTC


class PrazoFinal(BaseModel):
    prazo_final: Optional[date]
    prazo_original: Optional[date] = Field(None, description="O primeiro prazo definido")
    fim_do_cronograma: Optional[date] = Field(None, description="Última data de fim das tarefas (o previsto)")
    dias_alem_do_prazo: Optional[int] = Field(None, description="Quantos dias o cronograma passa do prazo (só se passar)")
    alteracoes: List[AlteracaoPrazoRead]


class AbasVisualizador(BaseModel):
    """O que os visualizadores do projeto podem ver, além do cronograma (sempre visível)."""

    secoes: List[SecaoProjeto] = Field(..., max_length=20)


class ProjetoIAEntrada(BaseModel):
    texto: str = Field(
        ..., min_length=50, max_length=15_000,
        description="Texto do Termo de Abertura (ou um resumo do projeto)",
    )


class TarefaSugerida(BaseModel):
    descricao: str
    duracao_dias_uteis: Optional[int] = None


class FaseSugerida(BaseModel):
    fase: str
    tarefas: List[TarefaSugerida]


class SugestaoProjetoIA(BaseModel):
    """Sugestão para revisão: nada é gravado. Para criar, envie `fases` (editadas ou não) para /projetos/manual."""

    nome_projeto: str
    fases: List[FaseSugerida] = Field(..., description="Sempre as 5 fases, na ordem do Waterfall")
    descartadas: int = Field(..., description="Tarefas da IA descartadas por virem fora do formato")
    modelo: str


class ImportacaoRead(BaseModel):
    """Importação de planilha em segundo plano. Consulte até `status` ser "concluida" ou "falhou"."""

    id: int
    status: StatusImportacao
    progresso: int = Field(..., description="0 a 100 (ao vivo enquanto processa)")
    etapa: Optional[str]
    nome_projeto: str
    arquivo_nome: str
    arquivo_bytes: int
    total_linhas: Optional[int] = Field(None, description="Tarefas importadas (quando concluída)")
    projeto_id: Optional[int] = Field(None, description="Projeto criado (quando concluída)")
    mensagem: Optional[str] = Field(None, description="Por que falhou")
    erros: List[str] = Field(default_factory=list, description="Erros por linha da planilha (quando falhou)")
    criada_em: InstanteUTC
    iniciada_em: Optional[InstanteUTC]
    concluida_em: Optional[InstanteUTC]


class FaseIndicadores(BaseModel):
    fase_id: int
    titulo: str
    ordem_sequencia: int
    total_tarefas: int
    tarefas_concluidas: int
    tarefas_atrasadas: int
    percentual_conclusao: float


class ProjetoIndicadores(BaseModel):
    projeto_id: int
    percentual_conclusao: float = Field(..., description="Média simples do percentual das tarefas")
    total_tarefas: int
    tarefas_concluidas: int
    tarefas_atrasadas: int = Field(..., description="Prazo vencido e percentual abaixo de 100")
    data_inicio_prevista: Optional[date] = Field(None, description="Menor data de início entre as tarefas")
    data_fim_prevista: Optional[date] = Field(None, description="Maior data de fim entre as tarefas")
    fase_atual: Optional[str] = Field(
        None, description="Primeira fase, na ordem, com tarefa pendente (só quando o projeto segue a ordem das fases)",
    )
    fases: List[FaseIndicadores]


# ---------- Usuários e autenticação ----------


class UsuarioResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: str


class UsuarioRead(UsuarioResumo):
    papel: PapelUsuario
    ativo: bool
    provedor_auth: ProvedorAuth
    aguardando_primeiro_login: bool = Field(
        ..., description="Conta externa (Clerk) criada pelo admin que ainda não foi usada"
    )
    trocar_senha: bool = Field(..., description="Precisa trocar a senha antes de usar o sistema")
    dois_fatores_ativo: bool
    exige_configurar_2fa: bool = Field(..., description="Admin sem 2FA: precisa ativar antes de usar o sistema")
    pode_ver_vigia: bool = Field(False, description="Admin listado em VIGIA_EMAILS: vê os relatórios do vigia")
    lembretes_silenciados_ate: Optional[InstanteUTC] = Field(
        None, description="Até quando não recebe o e-mail de tarefas atrasadas (nulo = recebendo)",
    )

    @field_validator("lembretes_silenciados_ate")
    @classmethod
    def _so_se_ainda_vale(cls, v: Optional[datetime]) -> Optional[datetime]:
        # Silêncio que já passou é o mesmo que "recebendo": a tela não precisa comparar com o relógio.
        from app import tempo

        return v if v is not None and v > tempo.agora_utc() else None


class SilenciarLembretes(BaseModel):
    horas: int = Field(24, ge=1, le=24 * 30, description="Por quantas horas (padrão: 1 dia)")


class UsuarioCreate(BaseModel):
    email: EmailStr
    nome: str = Field(..., min_length=2, max_length=150)
    provedor_auth: Literal[ProvedorAuth.LOCAL, ProvedorAuth.CLERK] = Field(
        ProvedorAuth.LOCAL,
        description="local: entra com e-mail e senha. clerk: entra pelo Clerk com este e-mail (sem senha aqui).",
    )
    senha: Optional[str] = Field(None, min_length=SENHA_MIN, max_length=SENHA_MAX)
    papel: PapelUsuario = PapelUsuario.MEMBRO

    @model_validator(mode="after")
    def _senha_conforme_provedor(self) -> "UsuarioCreate":
        if self.provedor_auth == ProvedorAuth.LOCAL and self.senha is None:
            raise ValueError("senha é obrigatória para usuários locais")
        if self.provedor_auth == ProvedorAuth.CLERK and self.senha is not None:
            # Senha "esquecida" numa conta do Clerk seria um segundo caminho de login sem uso.
            raise ValueError("usuários do Clerk não têm senha no PMO: remova o campo senha")
        return self

    @field_validator("email")
    @classmethod
    def _email_minusculo(cls, v: str) -> str:
        return v.lower()

    @field_validator("nome", mode="before")
    @classmethod
    def _strip_nome(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class UsuarioUpdate(BaseModel):
    nome: Optional[str] = Field(None, min_length=2, max_length=150)
    papel: Optional[PapelUsuario] = None
    ativo: Optional[bool] = None

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _obrigatorios(self) -> "UsuarioUpdate":
        _proibir_nulos(self, ("nome", "papel", "ativo"))
        return self


class RedefinirSenha(BaseModel):
    nova_senha: str = Field(..., min_length=SENHA_MIN, max_length=SENHA_MAX, description="Senha temporária")


class AlterarSenha(BaseModel):
    senha_atual: str = Field(..., max_length=SENHA_MAX)
    nova_senha: str = Field(..., min_length=SENHA_MIN, max_length=SENHA_MAX)

    @model_validator(mode="after")
    def _senha_diferente(self) -> "AlterarSenha":
        if self.senha_atual == self.nova_senha:
            raise ValueError("A nova senha deve ser diferente da atual.")
        return self


class EsqueciSenha(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)


class RedefinirSenhaPorLink(BaseModel):
    token: str = Field(..., min_length=1, max_length=2000)
    nova_senha: str = Field(..., min_length=SENHA_MIN, max_length=SENHA_MAX)


class PedidoRecebido(BaseModel):
    mensagem: str



class TokenResposta(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expira_em_segundos: int


# ---------- Verificação em duas etapas ----------


class DesafioDoisFatores(BaseModel):
    """Senha aceita, falta o código. Nenhuma sessão foi aberta ainda."""

    requer_2fa: Literal[True] = True
    desafio: str
    expira_em_segundos: int


class LoginDoisFatores(BaseModel):
    desafio: str = Field(..., max_length=2000)
    codigo: str = Field(..., min_length=6, max_length=20, description="6 dígitos do app ou um código de recuperação")


class ConfirmarSenha(BaseModel):
    senha: str = Field(..., max_length=SENHA_MAX)


class ConfirmarSenhaECodigo(ConfirmarSenha):
    codigo: str = Field(..., min_length=6, max_length=20)


class CodigoDoisFatores(BaseModel):
    codigo: str = Field(..., min_length=6, max_length=20)


class ConfiguracaoDoisFatores(BaseModel):
    segredo: str = Field(..., description="Para digitar no app, se não der para ler o QR code")
    uri: str = Field(..., description="otpauth:// — vira o QR code no front")


class CodigosRecuperacao(BaseModel):
    codigos_recuperacao: List[str] = Field(..., description="Mostrados uma única vez")


class StatusDoisFatores(BaseModel):
    ativo: bool
    obrigatorio: bool
    codigos_restantes: int


class MembroAdicionar(BaseModel):
    usuario_id: IdBanco
    papel: PapelProjeto = PapelProjeto.VISUALIZADOR


class MembroAlterar(BaseModel):
    papel: PapelProjeto


class MembroRead(UsuarioResumo):
    papel: PapelProjeto
    dono: bool


# ---------- Pilares ----------

Dinheiro = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class PilarCreate(BaseModel):
    nome: str = Field(..., min_length=1, max_length=60)
    valor_orcado: Optional[Dinheiro] = None

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return " ".join(v.split()) if isinstance(v, str) else v


class PilarUpdate(BaseModel):
    nome: Optional[str] = Field(None, min_length=1, max_length=60)
    ordem: Optional[int] = Field(None, ge=0, le=1000)
    farol: Optional[FarolPilar] = Field(None, description="null = ainda sem avaliação")
    status_texto: Optional[str] = Field(None, max_length=1000, description="Situação da frente, em poucas linhas")
    valor_orcado: Optional[Dinheiro] = None
    valor_realizado: Optional[Dinheiro] = None
    versao: Optional[int] = Field(None, ge=1, le=ID_MAXIMO, description="Versão que você editou (409 se alguém salvou depois)")

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar_nome(cls, v: Any) -> Any:
        return (" ".join(v.split()) or None) if isinstance(v, str) else v

    @field_validator("status_texto", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    @model_validator(mode="after")
    def _obrigatorios(self) -> "PilarUpdate":
        _proibir_nulos(self, ("nome", "ordem"))
        return self


class PilarRead(BaseModel):
    id: int
    nome: str
    ordem: int
    farol: Optional[FarolPilar]
    status_texto: Optional[str]
    status_atualizado_em: Optional[InstanteUTC]
    status_atualizado_por: Optional[UsuarioResumo]
    valor_orcado: Optional[Decimal]
    valor_realizado: Optional[Decimal]
    desvio: Optional[Decimal] = Field(None, description="realizado - orçado (positivo = acima do orçado)")
    execucao_financeira: Optional[float] = Field(None, description="% do orçado já realizado")
    financeiro_do_orcamento: bool = Field(
        False, description="true: orçado/realizado vêm dos itens da aba Orçamento ligados a este pilar (não se editam aqui)",
    )
    total_tarefas: int
    tarefas_concluidas: int
    tarefas_atrasadas: int
    percentual_conclusao: float = Field(..., description="Média do % das tarefas do pilar")
    versao: int


# ---------- Comentários ----------


class ComentarioCreate(BaseModel):
    texto: str = Field(..., min_length=1, max_length=2000)
    tarefa_id: Optional[IdBanco] = Field(None, description="Vazio = comentário no projeto")

    @field_validator("texto", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class ComentarioUpdate(BaseModel):
    texto: str = Field(..., min_length=1, max_length=2000)

    @field_validator("texto", mode="before")
    @classmethod
    def _limpar_texto(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class ComentarioRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    projeto_id: int
    tarefa_id: Optional[int]
    texto: str
    criado_em: InstanteUTC
    editado_em: Optional[InstanteUTC]
    autor: Optional[UsuarioResumo] = Field(None, description="Nulo se o usuário foi excluído")


# ---------- Auditoria ----------


class AuditoriaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    criado_em: InstanteUTC
    usuario_id: Optional[int]
    acao: str
    entidade: str
    entidade_id: Optional[int]
    projeto_id: Optional[int]
    detalhes: Optional[Dict[str, Any]]
    ip: Optional[str]
    usuario: Optional[UsuarioResumo] = Field(None, description="Quem fez a ação (nulo: anônimo ou excluído)")


# ---------- Vigia ----------


class AchadoVigia(BaseModel):
    codigo: Optional[str] = None
    titulo: str
    gravidade: GravidadeAchado
    evidencias: List[str] = []
    causa_provavel: Optional[str] = None
    impacto: Optional[str] = None
    como_investigar: List[str] = []
    origem: Literal["regra", "ia"]


class VigiaRodadaResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    iniciada_em: InstanteUTC
    concluida_em: InstanteUTC
    janela_inicio: InstanteUTC
    pior_gravidade: Optional[GravidadeAchado]
    resumo: str
    total_achados: int = 0
    ia_situacao: str


class VigiaRodadaRead(VigiaRodadaResumo):
    achados: List[AchadoVigia]
    sinais: Dict[str, Any]
    ia_modelo: Optional[str]


class VigiaSituacao(BaseModel):
    intervalo_minutos: int
    ultima_rodada_em: Optional[InstanteUTC]
    atrasado: bool = Field(..., description="Sem rodada há mais de 2 intervalos: o vigia provavelmente parou")


# Referências a classes definidas mais abaixo no arquivo.
LancamentoRead.model_rebuild()
AnexoRead.model_rebuild()
ModeloApresentacaoRead.model_rebuild()


# ---------- Empresas, áreas e acessos (SaaS) ----------


def _dominio_valido(d: str) -> str:
    d = d.strip().lower().lstrip("@")
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+", d) or len(d) > 253:
        raise ValueError(f"domínio inválido: {d!r} (ex.: empresa.com.br)")
    return d


def _cnpj_valido(v: Optional[str]) -> Optional[str]:
    from app import cnpj

    if v is None:
        return None
    if not cnpj.valido(v):
        raise ValueError("CNPJ inválido (confira os números)")
    return cnpj.normalizar(v)


class AreaResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str


class AreaRead(AreaResumo):
    pessoas: int = 0
    projetos: int = 0


class AreaNova(BaseModel):
    nome: str = Field(..., min_length=2, max_length=100)

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _strip_ou_none(v)


CodigoPlano = Literal["essencial", "empresarial"]  # app/planos.py


class PlanoRead(BaseModel):
    codigo: CodigoPlano
    nome: str
    limite_pessoas: Optional[int] = Field(None, description="Pessoas com acesso ativo; nulo = sem limite")
    descricao: str
    preco_mensal_centavos: Optional[int] = Field(None, description="Preço por mês, em centavos; nulo = sob consulta")
    sob_consulta: bool = Field(False, description="Sem preço público: a empresa fala com o KRONO (não se cadastra pelo site)")


class EmpresaNova(BaseModel):
    nome: str = Field(..., min_length=2, max_length=200)
    plano: CodigoPlano = "empresarial"
    cnpj: str = Field(..., description="Com ou sem pontuação")
    dominios: List[str] = Field(..., min_length=1, max_length=10, description='Domínios de e-mail aceitos, ex.: ["empresa.com.br"]')
    areas: List[str] = Field(default_factory=list, max_length=50, description="Áreas iniciais (ex.: PMO de TI)")

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    _cnpj = field_validator("cnpj")(classmethod(lambda cls, v: _cnpj_valido(v)))

    @field_validator("dominios")
    @classmethod
    def _dominios(cls, v: List[str]) -> List[str]:
        return sorted({_dominio_valido(d) for d in v})

    @field_validator("areas")
    @classmethod
    def _areas(cls, v: List[str]) -> List[str]:
        nomes = [a.strip() for a in v if a and a.strip()]
        if any(len(a) > 100 or len(a) < 2 for a in nomes):
            raise ValueError("cada área precisa ter de 2 a 100 caracteres")
        return list(dict.fromkeys(nomes))


class EmpresaAtualizar(BaseModel):
    nome: Optional[str] = Field(None, min_length=2, max_length=200)
    dominios: Optional[List[str]] = Field(None, min_length=1, max_length=10)
    ativa: Optional[bool] = Field(None, description="true numa empresa aguardando ativação = ativar (avisa o TI/RH dela)")
    plano: Optional[CodigoPlano] = None

    @field_validator("dominios")
    @classmethod
    def _dominios(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return None if v is None else sorted({_dominio_valido(d) for d in v})

    @model_validator(mode="after")
    def _obrigatorios(self) -> "EmpresaAtualizar":
        _proibir_nulos(self, ("nome", "dominios", "ativa", "plano"))
        return self


class EmpresaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    cnpj: Optional[str]
    dominios: List[str]
    ativa: bool
    aguardando_ativacao: bool = False
    plano: CodigoPlano = "empresarial"
    limite_pessoas: Optional[int] = None
    areas: List[AreaResumo] = []
    pessoas: int = 0
    pessoas_ativas: int = Field(0, description="Contas ativas e aprovadas: o que conta para o limite do plano")
    pendentes: int = 0


class CadastroConta(BaseModel):
    """Conta nova pela tela de cadastro: entra como pendente até o TI/RH da empresa aprovar."""

    cnpj: str
    nome: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    senha: str = Field(..., min_length=SENHA_MIN, max_length=SENHA_MAX)

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    _cnpj = field_validator("cnpj")(classmethod(lambda cls, v: _cnpj_valido(v)))


class CadastroEmpresa(BaseModel):
    """
    Cadastro de uma empresa nova pelo site: dados da empresa, plano e a conta de quem cadastra (vira o TI/RH dela).
    A empresa fica aguardando a ativação do operador; ninguém dela entra antes disso.
    """

    empresa: str = Field(..., min_length=2, max_length=200)
    cnpj: str
    plano: CodigoPlano
    nome: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    senha: str = Field(..., min_length=SENHA_MIN, max_length=SENHA_MAX)
    aceite_termos: Literal[True] = Field(..., description="Leu e aceitou os termos de uso e privacidade")
    # Armadilha para robôs: campo escondido no formulário. Gente de verdade deixa vazio.
    site: Optional[str] = Field(None, max_length=200)

    @field_validator("empresa", "nome", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _strip_ou_none(v)

    _cnpj = field_validator("cnpj")(classmethod(lambda cls, v: _cnpj_valido(v)))


class EmpresaDoUsuario(BaseModel):
    """A empresa de quem está logado e o plano dela (o sistema descobre pelo login)."""

    nome: str
    plano: CodigoPlano
    plano_nome: str
    limite_pessoas: Optional[int]
    pessoas_ativas: int


class UsuarioLogado(UsuarioRead):
    empresa: Optional[EmpresaDoUsuario] = Field(None, description="Empresa e plano (nulo: conta sem empresa)")


PapelNaEmpresa = Literal["gerente", "membro", "acessos"]


class PessoaEmpresa(BaseModel):
    """O que o TI/RH vê de cada pessoa: dados de acesso, nunca projetos."""

    id: int
    nome: str
    email: str
    papel: PapelUsuario
    ativo: bool
    aguardando_aprovacao: bool
    areas: List[AreaResumo]
    criado_em: InstanteUTC


class AprovarConta(BaseModel):
    papel: PapelNaEmpresa = Field("membro", description='"gerente" = PMO (cria projetos); "acessos" = TI/RH')
    area_ids: List[IdBanco] = Field(default_factory=list, max_length=50)


class AtualizarPessoa(BaseModel):
    papel: Optional[PapelNaEmpresa] = None
    area_ids: Optional[List[IdBanco]] = Field(None, max_length=50)
    ativo: Optional[bool] = None

    @model_validator(mode="after")
    def _obrigatorios(self) -> "AtualizarPessoa":
        _proibir_nulos(self, ("papel", "area_ids", "ativo"))
        return self


class PessoaNova(BaseModel):
    """Conta criada direto (pelo TI/RH ou pelo operador), com senha provisória: troca obrigatória no 1º login."""

    nome: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    senha_provisoria: str = Field(..., min_length=SENHA_MIN, max_length=SENHA_MAX)
    papel: PapelNaEmpresa = "membro"
    area_ids: List[IdBanco] = Field(default_factory=list, max_length=50)

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar(cls, v: Any) -> Any:
        return _strip_ou_none(v)

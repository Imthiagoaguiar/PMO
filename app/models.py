import enum
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, Type

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app import cifra_orm
from app.cifra import BinarioCifrado, JsonCifrado, TextoCifrado, indice
from app.database import Base
from app.texto import normalizar

# Fases padrão do Waterfall, na ordem em que são criadas (ordem_sequencia = posição + 1).
# É só o MODELO inicial: o editor renomeia, reordena, exclui e cria outras fases.
FASES_WATERFALL = ("Iniciação", "Planejamento", "Execução", "Monitoramento", "Encerramento")
MAX_FASES = 20
MAX_MARCOS = 100
MAX_ITENS_ORCAMENTO = 200


def chave_da_fase(titulo: str) -> str:
    """Nome comparável: "Execução", "execucao" e " EXECUÇÃO " são a mesma fase."""
    return indice("".join(normalizar(titulo).split())[:50])


def _enum(classe: Type[enum.Enum], tamanho: int = 20) -> Enum:
    # native_enum=False: grava como VARCHAR + CHECK, sem criar um tipo ENUM no Postgres
    # (evita dor de cabeça em migrações ao adicionar novos valores).
    return Enum(
        classe,
        native_enum=False,
        length=tamanho,
        values_callable=lambda e: [m.value for m in e],
    )


class StatusProjeto(str, enum.Enum):
    PLANEJADO = "Planejado"
    EM_ANDAMENTO = "Em andamento"
    CONCLUIDO = "Concluído"
    CANCELADO = "Cancelado"


class FarolPilar(str, enum.Enum):
    VERDE = "verde"        # no prazo / sem riscos
    AMARELO = "amarelo"    # atenção
    VERMELHO = "vermelho"  # problema: precisa de ação


# Frentes de trabalho com que todo projeto nasce (o editor renomeia, remove ou cria outras).
PILARES_PADRAO = ("TI", "Suprimentos", "CAPEX", "Pessoas")
MAX_PILARES = 20


def chave_do_pilar(nome: str) -> str:
    """Nome comparável: sem acento, sem caixa, sem espaços ("Jurídico " == "juridico")."""
    return indice("".join(normalizar(nome).split())[:60])


class TipoDependencia(str, enum.Enum):
    INICIO_APOS_FIM = "inicio_apos_fim"  # B só começa depois que A terminar
    FIM_APOS_FIM = "fim_apos_fim"        # C só termina depois que A terminar


class FormaMarco(str, enum.Enum):
    PIN = "pin"
    BANDEIRA = "bandeira"
    CIRCULO = "circulo"
    QUADRADO = "quadrado"
    TRIANGULO = "triangulo"
    LOSANGO = "losango"
    ESTRELA = "estrela"
    FAIXA = "faixa"  # um período (data até data_fim), ex.: congelamento, férias coletivas


class CorMarco(str, enum.Enum):
    VERMELHO = "vermelho"
    LARANJA = "laranja"
    AMARELO = "amarelo"
    VERDE = "verde"
    AZUL = "azul"
    ROXO = "roxo"
    CINZA = "cinza"


class CategoriaOrcamento(str, enum.Enum):
    CAPEX = "capex"  # investimento (equipamento, licença perpétua, obra)
    OPEX = "opex"    # despesa operacional (serviço, assinatura, horas)


class PapelUsuario(str, enum.Enum):
    ADMIN = "admin"        # operador da plataforma (por enquanto ainda enxerga tudo; ver plano A)
    GERENTE = "gerente"    # o cargo "PMO": cria projetos nas suas áreas (vira dono) e gerencia os membros deles
    MEMBRO = "membro"      # vê os projetos das suas áreas (como visualizador) e participa dos que for convidado
    ACESSOS = "acessos"    # TI/RH da empresa: aprova contas e cuida das áreas; NÃO vê projetos


class PapelProjeto(str, enum.Enum):
    EDITOR = "editor"              # edita os dados do projeto e o cronograma
    VISUALIZADOR = "visualizador"  # vê, exporta e comenta; não altera nada


class ProvedorAuth(str, enum.Enum):
    LOCAL = "local"        # e-mail + senha
    ENTRA_ID = "entra_id"  # Microsoft Entra ID (Azure AD) — futuro
    GOOGLE = "google"      # Google Workspace — futuro
    CLERK = "clerk"        # Clerk (claim "sub" = id do usuário no Clerk)


# ---------- Empresas e áreas (SaaS) ----------


class Empresa(Base):
    """
    Cliente do SaaS. Tudo é isolado por empresa: ninguém de uma empresa vê nada de outra.
    Quem cria a conta informa o CNPJ e precisa de um e-mail de um dos `dominios` da empresa; o TI/RH aprova.
    """

    __tablename__ = "empresas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    cnpj: Mapped[Optional[str]] = mapped_column(String(14), unique=True)  # só os 14 dígitos
    dominios: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # ex.: ["empresaa.com.br"]
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    # Plano contratado (app/planos.py): limita quantas pessoas têm acesso ativo.
    plano: Mapped[str] = mapped_column(String(20), default="empresarial", server_default="empresarial", nullable=False)
    # Cadastrada pelo site: fica inativa até o operador conferir e ativar (ninguém dela entra antes disso).
    aguardando_ativacao: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    areas: Mapped[List["Area"]] = relationship(back_populates="empresa", order_by="Area.nome")


class Area(Base):
    """Área da empresa (ex.: PMO de TI, PMO de ADM): quem é de uma área não vê os projetos de outra."""

    __tablename__ = "areas"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), nullable=False, index=True)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)

    empresa: Mapped["Empresa"] = relationship(back_populates="areas")

    __table_args__ = (UniqueConstraint("empresa_id", "nome", name="uq_area_empresa_nome"),)


class UsuarioArea(Base):
    """Em quais áreas cada pessoa está (pode estar em várias)."""

    __tablename__ = "usuarios_areas"

    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id", ondelete="CASCADE"), primary_key=True, index=True)


# ---------- Usuários e sessões ----------


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    nome: Mapped[str] = mapped_column(String(150), nullable=False)
    # Nulo para usuários de SSO, que não têm senha no nosso banco.
    senha_hash: Mapped[Optional[str]] = mapped_column(String(255))
    papel: Mapped[PapelUsuario] = mapped_column(
        _enum(PapelUsuario), default=PapelUsuario.MEMBRO, nullable=False
    )
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    empresa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("empresas.id", ondelete="RESTRICT"), index=True)
    # Conta criada pela tela de cadastro: só entra depois que o TI/RH da empresa aprovar.
    aguardando_aprovacao: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)

    # Preparação para SSO: identificador do usuário no provedor externo (claim "sub"/"oid").
    provedor_auth: Mapped[ProvedorAuth] = mapped_column(
        _enum(ProvedorAuth), default=ProvedorAuth.LOCAL, nullable=False
    )
    provedor_sub: Mapped[Optional[str]] = mapped_column(String(255))

    # Proteção contra força bruta.
    tentativas_falhas: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bloqueado_ate: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Senha definida pelo admin (cadastro ou redefinição): a pessoa precisa trocar antes de usar o sistema.
    trocar_senha: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    # Vai no token de acesso (claim "ver"). Trocar a senha ou "encerrar sessões" incrementa o valor
    # e todos os tokens já emitidos deixam de valer na hora (comparação exata, sem depender do relógio).
    versao_sessao: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # Lembrete de tarefas atrasadas (app/lembretes.py): no máximo a cada 4 h, e a pessoa pode silenciar.
    lembrete_enviado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    lembretes_silenciados_ate: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # Verificação em duas etapas (TOTP). O segredo fica cifrado (app/cripto.py): um vazamento do
    # banco não permite gerar códigos. Enquanto totp_ativo é False, o segredo é só uma tentativa
    # de configuração em andamento.
    totp_ativo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    totp_segredo_cifrado: Mapped[Optional[str]] = mapped_column(Text)
    # Último passo de 30 s aceito: o mesmo código não vale duas vezes (nem dentro da validade).
    totp_ultimo_passo: Mapped[Optional[int]] = mapped_column(Integer)

    codigos_recuperacao: Mapped[List["CodigoRecuperacao"]] = relationship(
        back_populates="usuario", cascade="all, delete-orphan"
    )

    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    @property
    def dois_fatores_ativo(self) -> bool:
        return self.totp_ativo

    @property
    def exige_configurar_2fa(self) -> bool:
        """Admin com login local sem 2FA: só consegue configurar o 2FA até ativá-lo."""
        from app.config import settings

        return (
            settings.exigir_2fa_admin
            and self.papel == PapelUsuario.ADMIN
            and self.provedor_auth == ProvedorAuth.LOCAL  # Clerk: o 2FA é configurado no Clerk
            and not self.totp_ativo
        )

    @property
    def pode_ver_vigia(self) -> bool:
        """Relatórios do vigia: só admins cujo e-mail está em VIGIA_EMAILS."""
        from app.config import settings

        return self.papel == PapelUsuario.ADMIN and self.email.lower() in {e.lower() for e in settings.vigia_emails}

    @property
    def aguardando_primeiro_login(self) -> bool:
        """Conta externa cadastrada pelo admin que ainda não foi ligada à identidade do provedor."""
        return self.provedor_auth != ProvedorAuth.LOCAL and self.provedor_sub is None

    __table_args__ = (
        UniqueConstraint("provedor_auth", "provedor_sub", name="uq_usuario_provedor_sub"),
        CheckConstraint(
            "provedor_auth <> 'local' OR senha_hash IS NOT NULL",
            name="ck_usuario_local_tem_senha",
        ),
    )


class CodigoRecuperacao(Base):
    """Códigos de uso único para entrar sem o celular. Guardados só como hash (SHA-256)."""

    __tablename__ = "codigos_recuperacao"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    codigo_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    usado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    usuario: Mapped["Usuario"] = relationship(back_populates="codigos_recuperacao")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revogado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Preenchido só na rotação (troca normal por um token novo), não no logout/revogação.
    substituido_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------- Projetos ----------


class Projeto(Base):
    __tablename__ = "projetos"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome_projeto: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    orcamento_aprovado: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2))
    data_inicio: Mapped[Optional[date]] = mapped_column(Date)
    # Prazo final COMPROMETIDO (diferente do "prazo previsto", que é a última tarefa do cronograma). Obrigatório nos
    # projetos novos; os antigos ficam nulos até o PMO definir. Mudar só por PUT /projetos/{id}/prazo-final, com
    # motivo: cada mudança fica em `alteracoes_prazo` e aparece na linha do tempo.
    prazo_final: Mapped[Optional[date]] = mapped_column(Date)
    status: Mapped[StatusProjeto] = mapped_column(
        _enum(StatusProjeto), default=StatusProjeto.PLANEJADO, nullable=False
    )
    dono_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # Isolamento do SaaS: o projeto é da empresa e de UMA área dela (quem é da área vê; de fora, só convidado).
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="RESTRICT"), nullable=False, index=True)
    area_id: Mapped[Optional[int]] = mapped_column(ForeignKey("areas.id", ondelete="SET NULL"), index=True)
    # True: a "fase atual" é a primeira, na ordem, com tarefa pendente (Waterfall). False: as fases
    # são só agrupamentos, sem sequência (o projeto não segue a ordem).
    seguir_ordem_fases: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    # Partes do projeto que os VISUALIZADORES podem ver (o cronograma, sempre). Nulo = o padrão
    # (pilares e linha do tempo). Quem decide é o editor/dono/admin. Ver deps.SECOES_DO_PROJETO.
    abas_visualizador: Mapped[Optional[list]] = mapped_column(JSON)
    # Bloqueio otimista: todo UPDATE vira "... WHERE versao = <a que eu li>" e soma 1.
    # Duas pessoas salvando a partir da mesma versão: uma vence, a outra recebe 409.
    versao: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __mapper_args__ = {"version_id_col": versao}

    dono: Mapped["Usuario"] = relationship()
    fases: Mapped[List["Fase"]] = relationship(
        back_populates="projeto",
        cascade="all, delete-orphan",
        order_by="Fase.ordem_sequencia",
    )
    membros: Mapped[List["ProjetoMembro"]] = relationship(
        back_populates="projeto", cascade="all, delete-orphan"
    )
    comentarios: Mapped[List["Comentario"]] = relationship(
        back_populates="projeto", cascade="all, delete-orphan"
    )
    pilares: Mapped[List["Pilar"]] = relationship(
        back_populates="projeto", cascade="all, delete-orphan", order_by="(Pilar.ordem, Pilar.id)"
    )
    marcos: Mapped[List["MarcoLinhaTempo"]] = relationship(
        back_populates="projeto", cascade="all, delete-orphan", order_by="(MarcoLinhaTempo.data, MarcoLinhaTempo.id)"
    )
    itens_orcamento: Mapped[List["ItemOrcamento"]] = relationship(
        back_populates="projeto", cascade="all, delete-orphan", order_by="(ItemOrcamento.ordem, ItemOrcamento.id)"
    )
    alteracoes_prazo: Mapped[List["AlteracaoPrazo"]] = relationship(
        back_populates="projeto", cascade="all, delete-orphan", order_by="(AlteracaoPrazo.criado_em, AlteracaoPrazo.id)"
    )

    __table_args__ = (
        CheckConstraint("orcamento_aprovado >= 0", name="ck_projeto_orcamento_positivo"),
        CheckConstraint("prazo_final >= data_inicio", name="ck_projeto_prazo_final"),
    )


class AlteracaoPrazo(Base):
    """
    Cada vez que o prazo final foi definido ou mudado: de quanto para quanto, quem, quando e por quê.
    Fica marcado na linha do tempo. Nunca é editado nem apagado (só vai embora junto com o projeto).
    """

    __tablename__ = "alteracoes_prazo"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True)
    prazo_anterior: Mapped[Optional[date]] = mapped_column(Date)  # nulo: a definição do prazo (criação ou 1ª vez)
    prazo_novo: Mapped[date] = mapped_column(Date, nullable=False)
    motivo: Mapped[Optional[str]] = mapped_column(TextoCifrado)  # obrigatório em toda MUDANÇA (validado na API)
    alterado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    projeto: Mapped["Projeto"] = relationship(back_populates="alteracoes_prazo")
    alterado_por: Mapped[Optional["Usuario"]] = relationship()


class ProjetoMembro(Base):
    """
    Quem enxerga o projeto e com qual papel. O dono também é registrado aqui (como editor).
    Dono e admin, além de editar, gerenciam membros e podem excluir o projeto.
    """

    __tablename__ = "projeto_membros"

    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), primary_key=True
    )
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    papel: Mapped[PapelProjeto] = mapped_column(
        _enum(PapelProjeto),
        default=PapelProjeto.VISUALIZADOR,  # menor privilégio
        server_default=PapelProjeto.VISUALIZADOR.value,
        nullable=False,
    )
    adicionado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    projeto: Mapped["Projeto"] = relationship(back_populates="membros")
    usuario: Mapped["Usuario"] = relationship()


class Fase(Base):
    __tablename__ = "fases"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    titulo: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    # Duas fases com o mesmo nome confundiriam a importação e os relatórios: unicidade no banco.
    titulo_chave: Mapped[str] = mapped_column(String(64), nullable=False)  # índice cego (app/cifra.py)
    ordem_sequencia: Mapped[int] = mapped_column(Integer, nullable=False)

    projeto: Mapped["Projeto"] = relationship(back_populates="fases")
    tarefas: Mapped[List["Tarefa"]] = relationship(
        back_populates="fase",
        cascade="all, delete-orphan",
        order_by="Tarefa.id",
    )

    @validates("titulo")
    def _definir_chave(self, _campo: str, titulo: str) -> str:
        self.titulo_chave = chave_da_fase(titulo)
        return titulo

    __table_args__ = (
        # Um projeto não pode ter duas fases na mesma posição.
        UniqueConstraint("projeto_id", "ordem_sequencia", name="uq_fase_projeto_ordem"),
        UniqueConstraint("projeto_id", "titulo_chave", name="uq_fase_projeto_titulo_chave"),
    )


class Tarefa(Base):
    __tablename__ = "tarefas"

    id: Mapped[int] = mapped_column(primary_key=True)
    fase_id: Mapped[int] = mapped_column(
        ForeignKey("fases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    descricao: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    data_inicio: Mapped[Optional[date]] = mapped_column(Date)
    data_fim: Mapped[Optional[date]] = mapped_column(Date)
    # Nome livre (vem da planilha ou é alguém sem conta no sistema).
    responsavel: Mapped[Optional[str]] = mapped_column(TextoCifrado)
    # Usuário do sistema responsável (precisa ser membro do projeto).
    responsavel_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"), index=True
    )
    percentual_conclusao: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Frente de trabalho (TI, Suprimentos...): cruza as fases. Excluir o pilar não exclui a tarefa.
    pilar_id: Mapped[Optional[int]] = mapped_column(ForeignKey("pilares.id", ondelete="SET NULL"), index=True)
    # Quando chegou a 100% (volta a nulo se for reaberta): mede quem/qual área entrega atrasado (gargalos).
    concluida_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    versao: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")  # ver Projeto.versao

    __mapper_args__ = {"version_id_col": versao}

    fase: Mapped["Fase"] = relationship(back_populates="tarefas")
    responsavel_usuario: Mapped[Optional["Usuario"]] = relationship()
    pilar: Mapped[Optional["Pilar"]] = relationship()
    comentarios: Mapped[List["Comentario"]] = relationship(
        back_populates="tarefa", cascade="all, delete"
    )

    __table_args__ = (
        CheckConstraint(
            "percentual_conclusao BETWEEN 0 AND 100", name="ck_tarefa_percentual"
        ),
        CheckConstraint("data_fim >= data_inicio", name="ck_tarefa_datas"),
    )


class Pilar(Base):
    """
    Frente de trabalho dentro do projeto (TI, Suprimentos, CAPEX, Pessoas...).
    O andamento vem das tarefas ligadas a ele; o farol e o texto de status são a avaliação do
    responsável; orçado x realizado mostra a execução financeira da frente.
    """

    __tablename__ = "pilares"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nome: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    # "TI", "ti" e " T I " são o mesmo pilar. A unicidade fica no BANCO (sobre esta chave), então
    # vale até para duas pessoas criando "TI" e "ti" no mesmo instante.
    nome_chave: Mapped[str] = mapped_column(String(64), nullable=False)  # índice cego (app/cifra.py)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    farol: Mapped[Optional[FarolPilar]] = mapped_column(_enum(FarolPilar))
    status_texto: Mapped[Optional[str]] = mapped_column(TextoCifrado)
    status_atualizado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    status_atualizado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    valor_orcado: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2))
    valor_realizado: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2))
    versao: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")  # ver Projeto.versao
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __mapper_args__ = {"version_id_col": versao}

    projeto: Mapped["Projeto"] = relationship(back_populates="pilares")
    status_atualizado_por: Mapped[Optional["Usuario"]] = relationship()

    @validates("nome")
    def _definir_chave(self, _campo: str, nome: str) -> str:
        self.nome_chave = chave_do_pilar(nome)
        return nome

    __table_args__ = (
        UniqueConstraint("projeto_id", "nome_chave", name="uq_pilar_projeto_nome_chave"),
        CheckConstraint("valor_orcado >= 0", name="ck_pilar_orcado_positivo"),
        CheckConstraint("valor_realizado >= 0", name="ck_pilar_realizado_positivo"),
    )


class DependenciaTarefa(Base):
    """
    "B depende de A". inicio_apos_fim: B não avança (passa de 0%) antes de A chegar a 100%.
    fim_apos_fim: B não chega a 100% antes de A. Sem ciclos (A -> B -> A) e dentro do mesmo projeto.
    """

    __tablename__ = "dependencias_tarefas"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    predecessora_id: Mapped[int] = mapped_column(
        ForeignKey("tarefas.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sucessora_id: Mapped[int] = mapped_column(
        ForeignKey("tarefas.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tipo: Mapped[TipoDependencia] = mapped_column(
        _enum(TipoDependencia), default=TipoDependencia.INICIO_APOS_FIM, nullable=False
    )
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    predecessora: Mapped["Tarefa"] = relationship(foreign_keys=[predecessora_id])
    sucessora: Mapped["Tarefa"] = relationship(foreign_keys=[sucessora_id])

    __table_args__ = (
        UniqueConstraint("predecessora_id", "sucessora_id", name="uq_dependencia_par"),
        CheckConstraint("predecessora_id <> sucessora_id", name="ck_dependencia_nao_circular"),
    )


class MarcoLinhaTempo(Base):
    """Marco desenhado na linha do tempo: pin, bandeira, forma geométrica ou faixa (período)."""

    __tablename__ = "marcos_linha_tempo"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    titulo: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    descricao: Mapped[Optional[str]] = mapped_column(TextoCifrado)
    data: Mapped[date] = mapped_column(Date, nullable=False)
    data_fim: Mapped[Optional[date]] = mapped_column(Date)  # só na faixa
    forma: Mapped[FormaMarco] = mapped_column(_enum(FormaMarco), default=FormaMarco.BANDEIRA, nullable=False)
    cor: Mapped[CorMarco] = mapped_column(_enum(CorMarco), default=CorMarco.AZUL, nullable=False)
    criado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    versao: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")  # ver Projeto.versao

    __mapper_args__ = {"version_id_col": versao}

    projeto: Mapped["Projeto"] = relationship(back_populates="marcos")

    __table_args__ = (CheckConstraint("data_fim >= data", name="ck_marco_datas"),)


class ItemOrcamento(Base):
    """
    Linha do orçamento (ex.: "Licenças do ERP"): o valor orçado. O realizado vem dos lançamentos.
    Com valores por mês (`meses`), o orçado é a soma deles e o planejado mês a mês segue essa distribuição;
    sem meses, o orçado é distribuído por igual entre o início e o fim do cronograma.
    """

    __tablename__ = "itens_orcamento"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    descricao: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    categoria: Mapped[CategoriaOrcamento] = mapped_column(
        _enum(CategoriaOrcamento), default=CategoriaOrcamento.OPEX, nullable=False
    )
    # Ligado a um pilar, o orçado/realizado do pilar passa a vir daqui. Excluir o pilar não exclui o item.
    pilar_id: Mapped[Optional[int]] = mapped_column(ForeignKey("pilares.id", ondelete="SET NULL"), index=True)
    valor_orcado: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    versao: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")  # ver Projeto.versao

    __mapper_args__ = {"version_id_col": versao}

    projeto: Mapped["Projeto"] = relationship(back_populates="itens_orcamento")
    pilar: Mapped[Optional["Pilar"]] = relationship()
    lancamentos: Mapped[List["LancamentoOrcamento"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", order_by="(LancamentoOrcamento.data, LancamentoOrcamento.id)"
    )
    meses: Mapped[List["OrcamentoMensal"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", order_by="OrcamentoMensal.mes"
    )

    __table_args__ = (CheckConstraint("valor_orcado >= 0", name="ck_item_orcado_positivo"),)


class OrcamentoMensal(Base):
    """Quanto do item está orçado para um mês (`mes` é sempre o dia 1). O orçado do item é a soma dos meses."""

    __tablename__ = "orcamento_mensal"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("itens_orcamento.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mes: Mapped[date] = mapped_column(Date, nullable=False)
    valor: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    item: Mapped["ItemOrcamento"] = relationship(back_populates="meses")

    __table_args__ = (
        UniqueConstraint("item_id", "mes", name="uq_orcamento_mensal_item_mes"),
        CheckConstraint("valor >= 0", name="ck_orcamento_mensal_positivo"),
    )


class LancamentoOrcamento(Base):
    """
    Gasto realizado (ou estorno, com valor negativo) numa data, contra um item do orçamento.
    `projetado`: gasto FUTURO previsto. Não entra no realizado; entra na previsão final (realizado + projetado).
    Quando acontece, é confirmado e vira realizado.
    `justificativa`: obrigatória quando o gasto deixa o item acima do orçado (por que está estourando).
    """

    __tablename__ = "lancamentos_orcamento"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[int] = mapped_column(
        ForeignKey("itens_orcamento.id", ondelete="CASCADE"), nullable=False, index=True
    )
    data: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    descricao: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    documento: Mapped[Optional[str]] = mapped_column(TextoCifrado)  # NF, pedido de compra...
    valor: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    projetado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    justificativa: Mapped[Optional[str]] = mapped_column(TextoCifrado)
    criado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    item: Mapped["ItemOrcamento"] = relationship(back_populates="lancamentos")
    criado_por: Mapped[Optional["Usuario"]] = relationship()

    __table_args__ = (CheckConstraint("valor <> 0", name="ck_lancamento_valor_nao_zero"),)


class AnexoTarefa(Base):
    """
    Arquivo anexado a uma tarefa. O conteúdo fica no disco (ANEXOS_DIR/<projeto>/<chave>); aqui, os dados.
    Excluir a tarefa NÃO apaga o anexo: ele continua no histórico de arquivos do projeto (tarefa_id nulo,
    com o nome da tarefa guardado). Excluir o projeto apaga tudo (o arquivo órfão sai na limpeza).
    """

    __tablename__ = "anexos_tarefas"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tarefa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tarefas.id", ondelete="SET NULL"), index=True)
    tarefa_descricao: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    nome_original: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    chave: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # nome no disco (aleatório)
    tamanho: Mapped[int] = mapped_column(Integer, nullable=False)
    tipo_mime: Mapped[str] = mapped_column(String(127), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    enviado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    enviado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    enviado_por: Mapped[Optional["Usuario"]] = relationship()

    __table_args__ = (CheckConstraint("tamanho > 0", name="ck_anexo_tamanho_positivo"),)


class ModeloApresentacao(Base):
    """Modelo .pptx/.potx da empresa (cores, fontes, logotipo): o admin envia, todos usam no montador de slides."""

    __tablename__ = "modelos_apresentacao"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Modelo da empresa: cada empresa só vê (e usa) os seus.
    empresa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    chave: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # nome do arquivo no disco
    tamanho: Mapped[int] = mapped_column(Integer, nullable=False)
    enviado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    enviado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    enviado_por: Mapped[Optional["Usuario"]] = relationship()


# ---------- Colaboração ----------


class Comentario(Base):
    """Comentário no projeto (tarefa_id nulo) ou numa tarefa. Qualquer membro pode comentar."""

    __tablename__ = "comentarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tarefa_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tarefas.id", ondelete="CASCADE"), index=True
    )
    # SET NULL: o comentário continua no histórico se o usuário for excluído.
    autor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    texto: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    editado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    projeto: Mapped["Projeto"] = relationship(back_populates="comentarios")
    tarefa: Mapped[Optional["Tarefa"]] = relationship(back_populates="comentarios")
    autor: Mapped[Optional["Usuario"]] = relationship()


# ---------- Auditoria ----------


class Auditoria(Base):
    """
    Registro imutável de quem fez o quê. Sem FK para projeto/entidade de propósito:
    o histórico continua existindo mesmo depois que o projeto é excluído.
    """

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    usuario_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"), index=True
    )
    acao: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    entidade: Mapped[str] = mapped_column(String(30), nullable=False)
    entidade_id: Mapped[Optional[int]] = mapped_column(Integer)
    projeto_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    detalhes: Mapped[Optional[dict]] = mapped_column(JsonCifrado)
    ip: Mapped[Optional[str]] = mapped_column(String(45))  # cabe IPv6

    usuario: Mapped[Optional["Usuario"]] = relationship()


class ChaveIdempotencia(Base):
    """
    Header Idempotency-Key das criações (projeto manual/importado): a mesma chave enviada de novo
    (duplo clique, retentativa após queda de rede, duas abas) devolve o projeto já criado em vez de
    criar outro. A unicidade (usuario_id, chave) no banco resolve até envios simultâneos.
    """

    __tablename__ = "chaves_idempotencia"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False
    )
    chave: Mapped[str] = mapped_column(String(100), nullable=False)
    rota: Mapped[str] = mapped_column(String(50), nullable=False)
    hash_corpo: Mapped[str] = mapped_column(String(64), nullable=False)
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("usuario_id", "chave", name="uq_idempotencia_usuario_chave"),)


class GravidadeAchado(str, enum.Enum):
    CRITICA = "critica"  # sistema fora do ar ou dado corrompido
    ALTA = "alta"        # erro acontecendo agora / alarme de segurança
    MEDIA = "media"      # degradação ou risco que tende a virar erro
    BAIXA = "baixa"      # higiene / atenção


class VigiaRodada(Base):
    """
    Uma rodada do vigia (python -m app.vigia): os sinais coletados na última hora e os achados.
    O vigia só OBSERVA: nunca altera código nem dados do sistema.
    """

    __tablename__ = "vigia_rodadas"

    id: Mapped[int] = mapped_column(primary_key=True)
    iniciada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    concluida_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    janela_inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    pior_gravidade: Mapped[Optional[GravidadeAchado]] = mapped_column(_enum(GravidadeAchado))
    resumo: Mapped[str] = mapped_column(Text, nullable=False)
    achados: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    sinais: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    ia_modelo: Mapped[Optional[str]] = mapped_column(String(100))
    ia_situacao: Mapped[str] = mapped_column(String(200), nullable=False)


class StatusImportacao(str, enum.Enum):
    NA_FILA = "na_fila"
    PROCESSANDO = "processando"
    CONCLUIDA = "concluida"
    FALHOU = "falhou"


class Importacao(Base):
    """
    Importação de planilha processada em segundo plano (fila RQ + worker).
    O Postgres é a fonte da verdade do status: se o Redis reiniciar, nada se perde e o vigia
    enxerga importações paradas. O arquivo fica aqui até ser processado e depois é apagado.
    """

    __tablename__ = "importacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[StatusImportacao] = mapped_column(
        _enum(StatusImportacao), nullable=False, default=StatusImportacao.NA_FILA, index=True
    )
    progresso: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    etapa: Mapped[Optional[str]] = mapped_column(String(100))
    # Dados do formulário, já validados na hora do envio.
    nome_projeto: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    orcamento_aprovado: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2))
    data_inicio: Mapped[Optional[date]] = mapped_column(Date)
    prazo_final: Mapped[Optional[date]] = mapped_column(Date)
    area_id: Mapped[Optional[int]] = mapped_column(ForeignKey("areas.id", ondelete="SET NULL"))  # área do projeto novo
    arquivo_nome: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    arquivo_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    conteudo: Mapped[Optional[bytes]] = mapped_column(BinarioCifrado)  # apagado ao terminar
    ip: Mapped[Optional[str]] = mapped_column(String(45))  # para a auditoria feita pelo worker
    # Idempotency-Key: o mesmo envio repetido devolve a MESMA importação.
    chave_idempotencia: Mapped[Optional[str]] = mapped_column(String(100))
    hash_corpo: Mapped[Optional[str]] = mapped_column(String(64))
    # Resultado
    total_linhas: Mapped[Optional[int]] = mapped_column(Integer)
    projeto_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projetos.id", ondelete="SET NULL"))
    mensagem: Mapped[Optional[str]] = mapped_column(String(500))
    erros: Mapped[Optional[list]] = mapped_column(JsonCifrado)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    iniciada_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    concluida_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("usuario_id", "chave_idempotencia", name="uq_importacao_usuario_chave"),
        CheckConstraint("progresso BETWEEN 0 AND 100", name="ck_importacao_progresso"),
    )


# ---------- Central de suporte (operador) ----------


class GravidadeChamado(str, enum.Enum):
    BAIXA = "baixa"
    MEDIA = "media"
    ALTA = "alta"
    CRITICA = "critica"


class StatusChamado(str, enum.Enum):
    ABERTO = "aberto"
    EM_ATENDIMENTO = "em_atendimento"
    AGUARDANDO_CLIENTE = "aguardando_cliente"
    RESOLVIDO = "resolvido"


class Chamado(Base):
    """Chamado de suporte: aberto pelo cliente no app ou registrado pelo operador (SAC, e-mail, telefone)."""

    __tablename__ = "chamados"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), nullable=False, index=True)
    aberto_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), index=True)
    registrado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    canal: Mapped[str] = mapped_column(String(20), nullable=False, default="app")  # app, sac, email, telefone
    titulo: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    descricao: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    gravidade: Mapped[GravidadeChamado] = mapped_column(_enum(GravidadeChamado), nullable=False, default=GravidadeChamado.MEDIA)
    status: Mapped[StatusChamado] = mapped_column(_enum(StatusChamado, 30), nullable=False, default=StatusChamado.ABERTO,
                                                  index=True)
    projeto_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projetos.id", ondelete="SET NULL"))
    # Triagem do agente do SAC (Groq): resumo, categoria, gravidade sugerida, bugs relacionados, rascunho de resposta.
    triagem: Mapped[Optional[dict]] = mapped_column(JsonCifrado)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolvido_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    empresa: Mapped["Empresa"] = relationship()
    aberto_por: Mapped[Optional["Usuario"]] = relationship(foreign_keys=[aberto_por_id])
    mensagens: Mapped[List["MensagemChamado"]] = relationship(
        back_populates="chamado", cascade="all, delete-orphan", order_by="MensagemChamado.id")
    acessos: Mapped[List["AcessoSuporte"]] = relationship(back_populates="chamado", order_by="AcessoSuporte.id")


class MensagemChamado(Base):
    __tablename__ = "mensagens_chamados"

    id: Mapped[int] = mapped_column(primary_key=True)
    chamado_id: Mapped[int] = mapped_column(ForeignKey("chamados.id", ondelete="CASCADE"), nullable=False, index=True)
    autor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    do_suporte: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    texto: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    chamado: Mapped["Chamado"] = relationship(back_populates="mensagens")
    autor: Mapped[Optional["Usuario"]] = relationship()


class AcessoSuporte(Base):
    """
    Consentimento do cliente: o suporte pode VER (nunca editar) o projeto até `expira_em`. Pedido pelo suporte
    (autorizado_em nulo) ou dado direto por quem edita o projeto. Cada abertura fica no histórico do projeto.
    """

    __tablename__ = "acessos_suporte"

    id: Mapped[int] = mapped_column(primary_key=True)
    projeto_id: Mapped[int] = mapped_column(ForeignKey("projetos.id", ondelete="CASCADE"), nullable=False, index=True)
    chamado_id: Mapped[Optional[int]] = mapped_column(ForeignKey("chamados.id", ondelete="CASCADE"), index=True)
    pedido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    autorizado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    autorizado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    expira_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    encerrado_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))  # revogado ou recusado
    encerrado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))

    chamado: Mapped[Optional["Chamado"]] = relationship(back_populates="acessos")
    projeto: Mapped["Projeto"] = relationship()
    autorizado_por: Mapped[Optional["Usuario"]] = relationship(foreign_keys=[autorizado_por_id])


class Bug(Base):
    """
    Erro do CÓDIGO, agrupado: todas as ocorrências com a mesma assinatura (tipo do erro + onde no código) são o
    mesmo bug. Só dados técnicos: tipo, mensagem limpa (sem textos, números nem e-mails), pilha de chamadas, versão.
    """

    __tablename__ = "bugs"

    id: Mapped[int] = mapped_column(primary_key=True)
    assinatura: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    origem: Mapped[str] = mapped_column(String(20), nullable=False)  # servidor, app
    tipo: Mapped[str] = mapped_column(String(120), nullable=False)  # ex.: KeyError, TypeError
    titulo: Mapped[str] = mapped_column(String(300), nullable=False)
    onde: Mapped[Optional[str]] = mapped_column(String(300))  # primeira linha do NOSSO código na pilha
    pilha: Mapped[Optional[list]] = mapped_column(JSON)  # ["app/routers/x.py:120 em f: codigo", ...]
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="aberto", index=True)  # aberto, resolvido, ignorado
    ocorrencias: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    primeira_vez: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ultima_vez: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    ultima_versao: Mapped[Optional[str]] = mapped_column(String(40))
    resolvido_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    nota: Mapped[Optional[str]] = mapped_column(Text)  # anotação do operador


class Ocorrencia(Base):
    """Cada vez que um bug aconteceu: onde (cidade pelo IP), quando, em qual empresa, versão e navegador."""

    __tablename__ = "ocorrencias"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    bug_id: Mapped[Optional[int]] = mapped_column(ForeignKey("bugs.id", ondelete="SET NULL"), index=True)
    versao: Mapped[Optional[str]] = mapped_column(String(40))
    navegador: Mapped[Optional[str]] = mapped_column(String(60))
    usuario_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    origem: Mapped[str] = mapped_column(String(20), nullable=False)  # servidor, app
    tipo: Mapped[str] = mapped_column(String(60), nullable=False)
    mensagem: Mapped[str] = mapped_column(String(500), nullable=False)
    rota: Mapped[Optional[str]] = mapped_column(String(200))
    ip: Mapped[Optional[str]] = mapped_column(String(45))
    cidade: Mapped[Optional[str]] = mapped_column(String(100))
    estado: Mapped[Optional[str]] = mapped_column(String(100))
    pais: Mapped[Optional[str]] = mapped_column(String(2))
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    resolvida_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    empresa: Mapped[Optional["Empresa"]] = relationship()
    bug: Mapped[Optional["Bug"]] = relationship()


class Presenca(Base):
    """
    Período em que a pessoa esteve usando o KRONO (de um IP): começa na primeira requisição, `fim` avança a cada
    minuto de uso; 30 min parado (ou sair) encerra. Base dos indicadores "logados agora" e "tempo médio".
    """

    __tablename__ = "presencas"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    empresa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    fim: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    encerrada: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ip: Mapped[Optional[str]] = mapped_column(String(45))
    cidade: Mapped[Optional[str]] = mapped_column(String(100))
    estado: Mapped[Optional[str]] = mapped_column(String(100))
    pais: Mapped[Optional[str]] = mapped_column(String(2))
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)

    usuario: Mapped["Usuario"] = relationship()
    empresa: Mapped[Optional["Empresa"]] = relationship()


class MensagemSac(Base):
    """
    Mensagem que chegou ao SAC por e-mail (webhook) e ainda não virou chamado, ou que virou (chamado_id). Sem empresa
    reconhecida pelo domínio do remetente, fica na caixa de entrada da central para o operador decidir.
    """

    __tablename__ = "mensagens_sac"

    id: Mapped[int] = mapped_column(primary_key=True)
    canal: Mapped[str] = mapped_column(String(20), nullable=False, default="email")
    remetente: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    assunto: Mapped[Optional[str]] = mapped_column(TextoCifrado)
    texto: Mapped[str] = mapped_column(TextoCifrado, nullable=False)
    recebida_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    empresa_id: Mapped[Optional[int]] = mapped_column(ForeignKey("empresas.id", ondelete="CASCADE"), index=True)
    chamado_id: Mapped[Optional[int]] = mapped_column(ForeignKey("chamados.id", ondelete="SET NULL"))
    descartada_em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    empresa: Mapped[Optional["Empresa"]] = relationship()


class ConversaMente(Base):
    """Conversa do operador com a mente pensante (Claude, Managed Agents): só código e bugs, nunca dados de cliente."""

    __tablename__ = "conversas_mente"

    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(200), nullable=False)
    sessao_id: Mapped[Optional[str]] = mapped_column(String(100))  # sessão na Anthropic
    bug_id: Mapped[Optional[int]] = mapped_column(ForeignKey("bugs.id", ondelete="SET NULL"))
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="parada")  # parada, pensando, erro
    erro: Mapped[Optional[str]] = mapped_column(String(500))
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    atualizada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    mensagens: Mapped[List["MensagemMente"]] = relationship(
        back_populates="conversa", cascade="all, delete-orphan", order_by="MensagemMente.id")


class MensagemMente(Base):
    __tablename__ = "mensagens_mente"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversa_id: Mapped[int] = mapped_column(ForeignKey("conversas_mente.id", ondelete="CASCADE"), nullable=False, index=True)
    papel: Mapped[str] = mapped_column(String(20), nullable=False)  # operador, mente, ferramenta, arquivo
    texto: Mapped[str] = mapped_column(Text, nullable=False)
    evento_id: Mapped[Optional[str]] = mapped_column(String(100))  # id do evento na sessão (sem duplicar)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    conversa: Mapped["ConversaMente"] = relationship(back_populates="mensagens")


# Textos dos projetos cifrados com a chave da empresa (app/cifra_orm.py).
cifra_orm.registrar(Base)

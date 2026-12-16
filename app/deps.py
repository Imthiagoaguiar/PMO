"""Dependências e helpers compartilhados pelos routers: autenticação, autorização, paginação."""

import logging
from typing import Annotated, Any, Callable, Dict, Optional

import jwt
from fastapi import Depends, HTTPException, Path, Query, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm import Session, selectinload

from app import presenca, services
from app.config import settings
from app.database import get_db
from app.integracoes import clerk
from app.models import (
    AcessoSuporte,
    Auditoria,
    Fase,
    PapelProjeto,
    PapelUsuario,
    Projeto,
    ProjetoMembro,
    StatusProjeto,
    Tarefa,
    Usuario,
    UsuarioArea,
)
from app.rate_limit import ip_de
from app.security import ID_MAXIMO, agora_utc, decodificar_access_token

logger = logging.getLogger(__name__)

# ID na URL: de 1 a 2^31-1 (INTEGER do Postgres). Um número maior chegava até a consulta SQL e
# estourava o tipo do banco (erro 500); agora vira 422 antes de tocar no banco.
IdPath = Annotated[int, Path(ge=1, le=ID_MAXIMO)]

# auto_error=False: sem o header, quem responde é get_usuario_sessao (mesma mensagem em português
# para todos os casos), e não o "Not authenticated" padrão do FastAPI.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)

STATUS_ENCERRADOS = {StatusProjeto.CONCLUIDO, StatusProjeto.CANCELADO}


# ---------- Persistência ----------


ALTERADO_POR_OUTRA_PESSOA = (
    "Este item foi alterado por outra pessoa enquanto você editava. Recarregue para ver a versão atual."
)


def conflito_de_versao() -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ALTERADO_POR_OUTRA_PESSOA)


def conferir_versao(objeto: Any, versao_lida: Optional[int]) -> None:
    """O cliente diz qual versão editou; se alguém salvou depois disso, 409 (em vez de sobrescrever)."""
    if versao_lida is not None and versao_lida != objeto.versao:
        raise conflito_de_versao()


def salvar(db: Session, conflito: Optional[str] = None) -> None:
    """
    Commit com rollback e erro genérico (o detalhe vai só para o log).
    - StaleDataError: outra requisição gravou a mesma linha antes (bloqueio otimista) -> 409.
    - IntegrityError com `conflito`: violação esperada de unicidade numa corrida -> 409 com essa mensagem.
    """
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise conflito_de_versao()
    except IntegrityError:
        db.rollback()
        if conflito is None:
            logger.exception("Falha ao gravar no banco")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Erro ao salvar. Tente novamente."
            )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=conflito)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Falha ao gravar no banco")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao salvar. Tente novamente.",
        )


# ---------- Autenticação ----------


def get_usuario_sessao(
    request: Request, token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> Usuario:
    """Usuário do token, SEM exigir a troca de senha pendente (só para /auth/me e /auth/alterar-senha)."""
    nao_autenticado = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Não autenticado.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise nao_autenticado
    # Aceita dois emissores: o login próprio (HS256, /auth/login) e o Clerk (RS256), cada um
    # com o seu validador e algoritmo fixo. O token do Clerk só é aceito se CLERK_EMISSOR existir.
    if clerk.emitido_pelo_clerk(token):
        try:
            identidade = clerk.validar_token(token)
        except clerk.TokenClerkInvalido as exc:
            logger.info("Token do Clerk rejeitado: %s", exc)
            raise nao_autenticado
        try:
            usuario = services.usuario_do_clerk(db, identidade)
        except services.AcessoNegado as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
        # No login próprio isso é conferido ao entrar (e desativar a empresa derruba as sessões); no Clerk não há
        # "entrar" do nosso lado, então confere aqui.
        if (motivo := services.empresa_fora(db, usuario)) is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=motivo)
    else:
        try:
            acesso = decodificar_access_token(token)
        except jwt.InvalidTokenError:
            raise nao_autenticado
        usuario = db.get(Usuario, acesso.usuario_id)
        # Troca de senha / "encerrar sessões": tokens emitidos antes disso deixam de valer na hora,
        # sem esperar os 15 minutos de validade.
        if usuario is not None and acesso.versao_sessao != usuario.versao_sessao:
            raise nao_autenticado

    # Busca no banco a cada requisição: desativar um usuário corta o acesso na hora,
    # e o papel vem sempre do banco (nunca confiamos no que está dentro do token).
    if usuario is None or not usuario.ativo or usuario.aguardando_aprovacao:
        raise nao_autenticado
    # Para a central de suporte: quem estava na requisição se der erro no servidor, e quem está online agora.
    request.state.usuario_id, request.state.empresa_id = usuario.id, usuario.empresa_id
    presenca.registrar(db, usuario, ip_de(request))
    return usuario


def get_usuario_atual(usuario: Usuario = Depends(get_usuario_sessao)) -> Usuario:
    if usuario.trocar_senha:
        # Senha definida pelo admin: nada funciona até a pessoa escolher a própria senha.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Troque sua senha para continuar.",
        )
    if usuario.exige_configurar_2fa:
        # Admin sem 2FA: só consegue ativá-lo (rotas /auth/2fa usam get_usuario_sessao).
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ative a verificação em duas etapas para continuar.",
        )
    return usuario


def exigir_papel(*papeis: PapelUsuario) -> Callable[..., Usuario]:
    def _dependencia(usuario: Usuario = Depends(get_usuario_atual)) -> Usuario:
        if usuario.papel not in papeis:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Você não tem permissão para esta ação.",
            )
        return usuario

    return _dependencia


# ---------- Regras de acesso a projetos ----------


def filtrar_projetos_visiveis(query: Select, usuario: Usuario) -> Select:
    """
    Isolamento do SaaS. Ninguém vê projeto de OUTRA empresa. Dentro da empresa, a pessoa vê os projetos das
    áreas em que está (sem ser membro, como visualizadora) e os projetos para os quais foi convidada.
    TI/RH (papel "acessos") cuida das contas e das áreas, mas só vê projeto se for convidado.
    Admin = operador da plataforma: com OPERADOR_VE_CONTEUDO (o padrão, enquanto ele testa) vê tudo; sem, só os
    projetos em que o cliente autorizou o acesso de suporte (só leitura, com prazo).
    """
    if usuario.papel == PapelUsuario.ADMIN:
        if settings.operador_ve_conteudo:
            return query
        return query.where(Projeto.id.in_(projetos_com_acesso_de_suporte()))
    convidado = Projeto.membros.any(ProjetoMembro.usuario_id == usuario.id)
    da_empresa = Projeto.empresa_id == usuario.empresa_id
    if usuario.papel == PapelUsuario.ACESSOS or usuario.empresa_id is None:
        return query.where(da_empresa, convidado)
    minhas_areas = select(UsuarioArea.area_id).where(UsuarioArea.usuario_id == usuario.id)
    return query.where(da_empresa, or_(convidado, Projeto.area_id.in_(minhas_areas)))


def projetos_com_acesso_de_suporte() -> Select:
    agora = agora_utc()
    return select(AcessoSuporte.projeto_id).where(
        AcessoSuporte.autorizado_em.is_not(None), AcessoSuporte.encerrado_em.is_(None), AcessoSuporte.expira_em > agora)


def operador_com_conteudo(usuario: Usuario) -> bool:
    """Admin que ainda vê (e edita) todos os projetos (OPERADOR_VE_CONTEUDO)."""
    return usuario.papel == PapelUsuario.ADMIN and settings.operador_ve_conteudo


def suporte_so_leitura(usuario: Usuario) -> bool:
    """Admin sem acesso ao conteúdo: entra só no projeto autorizado pelo cliente, e só para ver."""
    return usuario.papel == PapelUsuario.ADMIN and not settings.operador_ve_conteudo


def _registrar_visita_do_suporte(db: Session, projeto: Projeto, usuario: Usuario) -> None:
    """Cada dia em que o suporte abre o projeto fica no histórico do projeto (o cliente vê)."""
    from app import auditoria

    hoje = agora_utc().replace(hour=0, minute=0, second=0, microsecond=0)
    ja = db.scalar(select(func.count()).select_from(Auditoria).where(
        Auditoria.acao == "suporte.abriu_projeto", Auditoria.projeto_id == projeto.id, Auditoria.criado_em >= hoje))
    if not ja:
        auditoria.registrar(db, "suporte.abriu_projeto", "projeto", projeto.id, usuario=usuario, projeto_id=projeto.id,
                            detalhes={"motivo": "acesso de suporte autorizado pelo cliente"})
        db.commit()


def obter_projeto_visivel(
    db: Session, projeto_id: int, usuario: Usuario, carregar_tarefas: bool = False,
    carregar_membros: bool = False,
) -> Projeto:
    # Os membros vêm sempre (as permissões dependem deles), numa query só.
    # `carregar_membros` traz também nome/e-mail de cada um, para as rotas de membros:
    # sem isso seria 1 query extra POR membro (N+1).
    membros = selectinload(Projeto.membros)
    query = select(Projeto).where(Projeto.id == projeto_id).options(
        membros.selectinload(ProjetoMembro.usuario) if carregar_membros else membros
    )
    if carregar_tarefas:
        query = query.options(
            selectinload(Projeto.fases).selectinload(Fase.tarefas).selectinload(Tarefa.responsavel_usuario),
            # Carregados juntos: tarefa.pilar sai do mapa de identidade, sem 1 query por tarefa.
            selectinload(Projeto.pilares),
        )
    projeto = db.scalar(filtrar_projetos_visiveis(query, usuario))
    if projeto is None:
        # 404 (e não 403) para não revelar que o projeto existe.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto não encontrado.")
    if suporte_so_leitura(usuario):
        _registrar_visita_do_suporte(db, projeto, usuario)
    return projeto


# Partes do projeto que o editor libera (ou não) para os visualizadores. O cronograma é sempre visível.
SECOES_DO_PROJETO = ("pilares", "orcamento", "linha_do_tempo", "curva_s", "gargalos", "comentarios", "arquivos",
                     "membros", "historico")
SECOES_PADRAO_VISUALIZADOR = frozenset({"pilares", "linha_do_tempo"})


def secoes_visiveis(projeto: Projeto, usuario: Usuario) -> frozenset:
    """O que este usuário vê no projeto: quem edita vê tudo; o visualizador, só o que o editor liberou."""
    if pode_editar(projeto, usuario) or suporte_so_leitura(usuario):  # o suporte autorizado vê tudo, sem editar
        return frozenset(SECOES_DO_PROJETO)
    if projeto.abas_visualizador is None:
        return SECOES_PADRAO_VISUALIZADOR
    return frozenset(projeto.abas_visualizador) & frozenset(SECOES_DO_PROJETO)


def exigir_secao(projeto: Projeto, usuario: Usuario, secao: str) -> None:
    if secao not in secoes_visiveis(projeto, usuario):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta parte do projeto não foi liberada para visualizadores. Peça ao editor do projeto.",
        )


def obter_projeto_com_secao(db: Session, projeto_id: int, usuario: Usuario, secao: str, **opcoes: Any) -> Projeto:
    projeto = obter_projeto_visivel(db, projeto_id, usuario, **opcoes)
    exigir_secao(projeto, usuario, secao)
    return projeto


# Quem pode o quê dentro de um projeto:
#   visualizador -> ver o cronograma e as partes que o editor liberou (padrão: pilares e linha do tempo), exportar
#                   (só com o que pode ver) e comentar (se os comentários estiverem liberados)
#   editor       -> + alterar dados do projeto (inclusive status) e o cronograma
#   dono / admin -> + gerenciar membros e excluir o projeto


def mesma_empresa(usuario: Usuario, outro: Optional[Usuario]) -> bool:
    """Para convidar, escolher responsável etc.: só gente da mesma empresa (o admin da plataforma, qualquer uma)."""
    return outro is not None and (usuario.papel == PapelUsuario.ADMIN or outro.empresa_id == usuario.empresa_id)


def pode_gerenciar(projeto: Projeto, usuario: Usuario) -> bool:
    """Dono do projeto ou admin (o admin só enquanto OPERADOR_VE_CONTEUDO)."""
    return operador_com_conteudo(usuario) or projeto.dono_id == usuario.id


def pode_excluir(projeto: Projeto, usuario: Usuario) -> bool:
    """
    Excluir o projeto: SÓ o PMO que o criou (o dono), e só enquanto ele tiver o cargo PMO (gerente). Se o TI/RH tirar
    o cargo, ele deixa de poder excluir. O admin só enquanto OPERADOR_VE_CONTEUDO (fase de testes); no lançamento, não.
    """
    if operador_com_conteudo(usuario):
        return True
    return projeto.dono_id == usuario.id and usuario.papel == PapelUsuario.GERENTE


def pode_mudar_prazo(projeto: Projeto, usuario: Usuario) -> bool:
    """Definir ou mudar o prazo final: a mesma regra de excluir (o PMO que criou; o admin só na fase de testes)."""
    return pode_excluir(projeto, usuario)


def pode_editar(projeto: Projeto, usuario: Usuario) -> bool:
    if pode_gerenciar(projeto, usuario):
        return True
    return any(m.usuario_id == usuario.id and m.papel == PapelProjeto.EDITOR for m in projeto.membros)


def obter_projeto_editavel(
    db: Session, projeto_id: int, usuario: Usuario, carregar_tarefas: bool = False
) -> Projeto:
    projeto = obter_projeto_visivel(db, projeto_id, usuario, carregar_tarefas)
    if not pode_editar(projeto, usuario):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você tem acesso apenas de visualização a este projeto.",
        )
    return projeto


def obter_projeto_gerenciavel(
    db: Session, projeto_id: int, usuario: Usuario, carregar_membros: bool = False
) -> Projeto:
    projeto = obter_projeto_visivel(db, projeto_id, usuario, carregar_membros=carregar_membros)
    if not pode_gerenciar(projeto, usuario):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o dono do projeto ou um administrador pode fazer isso.",
        )
    return projeto


def exigir_projeto_aberto(projeto: Projeto) -> None:
    """Projeto Concluído/Cancelado fica somente leitura até ser reaberto (mudando o status)."""
    if projeto.status in STATUS_ENCERRADOS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Projeto {projeto.status.value.lower()}: reabra o projeto (altere o status) para editá-lo.",
        )


# ---------- Consulta ----------


def escapar_like(texto: str) -> str:
    """Impede que % e _ digitados pelo usuário virem curingas do LIKE."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---------- Paginação ----------


class Paginacao:
    def __init__(
        self,
        limite: int = Query(20, ge=1, le=100, description="Itens por página"),
        offset: int = Query(0, ge=0, le=1_000_000_000, description="Quantos itens pular"),
    ) -> None:
        self.limite = limite
        self.offset = offset


def paginar(db: Session, query: Select, pagina: Paginacao, linhas: bool = False) -> Dict[str, Any]:
    """
    Retorna {"itens", "total", "limite", "offset"}.
    `linhas=True` para consultas com várias entidades por linha (ex.: select(Tarefa, Fase)).
    """
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    paginada = query.limit(pagina.limite).offset(pagina.offset)
    itens = db.execute(paginada).all() if linhas else list(db.scalars(paginada))
    return {"itens": itens, "total": total or 0, "limite": pagina.limite, "offset": pagina.offset}

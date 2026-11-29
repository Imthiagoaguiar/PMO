"""
Suporte, do lado do cliente: abrir chamado, conversar com o suporte e AUTORIZAR (ou não) o suporte a ver um
projeto, por um prazo. Quem vê o chamado: quem abriu, o TI/RH da empresa e quem edita o projeto do chamado.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import auditoria, suporte
from app.database import get_db
from app.deps import IdPath, get_usuario_atual, pode_editar, salvar
from app.models import AcessoSuporte, Chamado, MensagemChamado, PapelUsuario, Projeto, ProjetoMembro, StatusChamado, Usuario
from app.rate_limit import LimitadorTaxa, ip_de
from app.schemas_suporte import Autorizacao, ChamadoNovo, ChamadoRead, ChamadoResumo, ErroDoApp, MensagemNova, PessoaCurta
from app.security import agora_utc

router = APIRouter(prefix="/suporte", tags=["Suporte"])

limite_chamados = LimitadorTaxa("chamados", max_requisicoes=10, janela_segundos=60)
limite_erros_app = LimitadorTaxa("erros-app", max_requisicoes=30, janela_segundos=60)

MAX_CHAMADOS_LISTA = 200


def _projeto_da_empresa(db: Session, projeto_id: int, usuario: Usuario) -> Optional[Projeto]:
    """O projeto, se for da empresa da pessoa (com membros, para checar quem edita)."""
    projeto = db.scalar(select(Projeto).where(Projeto.id == projeto_id, Projeto.empresa_id == usuario.empresa_id)
                        .options(selectinload(Projeto.membros)))
    return projeto


def _edita(db: Session, projeto_id: Optional[int], usuario: Usuario) -> bool:
    if projeto_id is None:
        return False
    projeto = _projeto_da_empresa(db, projeto_id, usuario)
    return projeto is not None and (projeto.dono_id == usuario.id or pode_editar(projeto, usuario))


def _visiveis(usuario: Usuario):
    """Chamados que a pessoa enxerga (sempre só da empresa dela)."""
    consulta = select(Chamado).where(Chamado.empresa_id == usuario.empresa_id)
    if usuario.papel == PapelUsuario.ACESSOS:
        return consulta
    edita = select(ProjetoMembro.projeto_id).where(ProjetoMembro.usuario_id == usuario.id,
                                                   ProjetoMembro.papel == "editor")
    dono = select(Projeto.id).where(Projeto.dono_id == usuario.id)
    return consulta.where((Chamado.aberto_por_id == usuario.id) | Chamado.projeto_id.in_(edita) | Chamado.projeto_id.in_(dono))


def _chamado(db: Session, chamado_id: int, usuario: Usuario) -> Chamado:
    chamado = db.scalar(_visiveis(usuario).where(Chamado.id == chamado_id).options(
        selectinload(Chamado.mensagens).selectinload(MensagemChamado.autor),
        selectinload(Chamado.acessos).selectinload(AcessoSuporte.projeto),
        selectinload(Chamado.acessos).selectinload(AcessoSuporte.autorizado_por),
        selectinload(Chamado.empresa), selectinload(Chamado.aberto_por)))
    if chamado is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado não encontrado.")
    return chamado


def pessoa_curta(u: Optional[Usuario]) -> Optional[PessoaCurta]:
    return PessoaCurta(id=u.id, nome=u.nome, email=u.email) if u else None


def resumo_chamado(chamado: Chamado, mensagens: int, acesso_ativo: bool) -> ChamadoResumo:
    return ChamadoResumo(
        id=chamado.id, empresa_id=chamado.empresa_id, empresa_nome=chamado.empresa.nome,
        aberto_por=pessoa_curta(chamado.aberto_por), canal=chamado.canal, titulo=chamado.titulo,
        gravidade=chamado.gravidade, status=chamado.status, projeto_id=chamado.projeto_id, agente_id=chamado.agente_id,
        criado_em=chamado.criado_em, atualizado_em=chamado.atualizado_em, resolvido_em=chamado.resolvido_em,
        mensagens=mensagens, acesso_ativo=acesso_ativo,
    )


def chamado_read(chamado: Chamado, mostrar_projeto: bool, pode_autorizar: bool) -> ChamadoRead:
    agora = agora_utc()
    acessos = [suporte.acesso_read(a, agora, mostrar_projeto) for a in chamado.acessos]
    base = resumo_chamado(chamado, len(chamado.mensagens), any(a.situacao == "ativo" for a in acessos))
    projeto_nome = None
    if mostrar_projeto and chamado.projeto_id:
        projeto_nome = next((a.projeto.nome_projeto for a in chamado.acessos if a.projeto_id == chamado.projeto_id
                             and a.projeto), None)
    return ChamadoRead(
        **base.model_dump(), descricao=chamado.descricao, projeto_nome=projeto_nome, acessos=acessos,
        pode_autorizar=pode_autorizar,
        historico=[{"id": m.id, "texto": m.texto, "do_suporte": m.do_suporte,
                    "autor_nome": "Suporte OMPY" if m.do_suporte else (m.autor.nome if m.autor else None),
                    "criado_em": m.criado_em} for m in chamado.mensagens],
    )


def _ler(db: Session, chamado: Chamado, usuario: Usuario) -> ChamadoRead:
    leitura = chamado_read(chamado, mostrar_projeto=True, pode_autorizar=_edita(db, chamado.projeto_id, usuario))
    if chamado.projeto_id and leitura.projeto_nome is None:
        projeto = _projeto_da_empresa(db, chamado.projeto_id, usuario)
        leitura.projeto_nome = projeto.nome_projeto if projeto else None
    return leitura


@router.get("/chamados", response_model=List[ChamadoResumo])
def meus_chamados(db: Session = Depends(get_db), usuario: Usuario = Depends(get_usuario_atual)) -> List[ChamadoResumo]:
    chamados = list(db.scalars(_visiveis(usuario).options(selectinload(Chamado.empresa), selectinload(Chamado.aberto_por),
                                                          selectinload(Chamado.mensagens))
                               .order_by(Chamado.atualizado_em.desc(), Chamado.id.desc()).limit(MAX_CHAMADOS_LISTA)))
    ativos = suporte.chamados_com_acesso_ativo(db, (c.id for c in chamados))
    return [resumo_chamado(c, len(c.mensagens), c.id in ativos) for c in chamados]


@router.post("/chamados", response_model=ChamadoRead, status_code=status.HTTP_201_CREATED)
def abrir_chamado(payload: ChamadoNovo, db: Session = Depends(get_db),
                  usuario: Usuario = Depends(get_usuario_atual)) -> ChamadoRead:
    limite_chamados.por_usuario(usuario.id)
    if usuario.empresa_id is None:
        raise HTTPException(status_code=422, detail="Sua conta não está ligada a uma empresa.")
    if payload.projeto_id is not None and _projeto_da_empresa(db, payload.projeto_id, usuario) is None:
        raise HTTPException(status_code=404, detail="Projeto não encontrado.")
    if payload.autorizar_horas and not _edita(db, payload.projeto_id, usuario):
        raise HTTPException(status_code=403, detail="Só quem edita o projeto pode autorizar o suporte a vê-lo.")
    chamado = Chamado(empresa_id=usuario.empresa_id, aberto_por_id=usuario.id, canal="app", titulo=payload.titulo,
                      descricao=payload.descricao, gravidade=payload.gravidade, projeto_id=payload.projeto_id)
    db.add(chamado)
    db.flush()
    if payload.autorizar_horas:
        acesso = AcessoSuporte(projeto_id=payload.projeto_id, chamado_id=chamado.id)
        suporte.autorizar(db, acesso, usuario, payload.autorizar_horas)
        db.add(acesso)
        db.flush()
        auditoria.registrar(db, "suporte.acesso_autorizado", "acesso_suporte", acesso.id, usuario=usuario,
                            projeto_id=payload.projeto_id, detalhes={"chamado": chamado.id, "horas": payload.autorizar_horas})
    auditoria.registrar(db, "chamado.aberto", "chamado", chamado.id, usuario=usuario,
                        detalhes={"gravidade": payload.gravidade.value})
    salvar(db)
    return _ler(db, _chamado(db, chamado.id, usuario), usuario)


@router.get("/chamados/{chamado_id}", response_model=ChamadoRead)
def ver_chamado(chamado_id: IdPath, db: Session = Depends(get_db), usuario: Usuario = Depends(get_usuario_atual)) -> ChamadoRead:
    return _ler(db, _chamado(db, chamado_id, usuario), usuario)


@router.post("/chamados/{chamado_id}/mensagens", response_model=ChamadoRead, status_code=status.HTTP_201_CREATED)
def responder(chamado_id: IdPath, payload: MensagemNova, db: Session = Depends(get_db),
              usuario: Usuario = Depends(get_usuario_atual)) -> ChamadoRead:
    limite_chamados.por_usuario(usuario.id)
    chamado = _chamado(db, chamado_id, usuario)
    db.add(MensagemChamado(chamado_id=chamado.id, autor_id=usuario.id, do_suporte=False, texto=payload.texto))
    chamado.atualizado_em = agora_utc()
    if chamado.status in (StatusChamado.AGUARDANDO_CLIENTE, StatusChamado.RESOLVIDO):
        chamado.status, chamado.resolvido_em = StatusChamado.ABERTO, None  # a resposta volta para a fila do suporte
    salvar(db)
    db.expire(chamado)
    return _ler(db, _chamado(db, chamado_id, usuario), usuario)


@router.post("/chamados/{chamado_id}/autorizar", response_model=ChamadoRead)
def autorizar_acesso(chamado_id: IdPath, payload: Autorizacao, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(get_usuario_atual)) -> ChamadoRead:
    """Quem edita o projeto deixa o suporte VER o projeto pelo prazo escolhido (pode encerrar antes)."""
    chamado = _chamado(db, chamado_id, usuario)
    if not _edita(db, payload.projeto_id, usuario):
        raise HTTPException(status_code=403, detail="Só quem edita o projeto pode autorizar o suporte a vê-lo.")
    agora = agora_utc()
    acesso = next((a for a in chamado.acessos if a.projeto_id == payload.projeto_id
                   and suporte.situacao_acesso(a, agora) in ("pedido", "ativo")), None)
    if acesso is None:
        acesso = AcessoSuporte(projeto_id=payload.projeto_id, chamado_id=chamado.id)
        db.add(acesso)
    suporte.autorizar(db, acesso, usuario, payload.horas)
    if chamado.projeto_id is None:
        chamado.projeto_id = payload.projeto_id
    chamado.atualizado_em = agora
    db.flush()
    auditoria.registrar(db, "suporte.acesso_autorizado", "acesso_suporte", acesso.id, usuario=usuario,
                        projeto_id=payload.projeto_id, detalhes={"chamado": chamado.id, "horas": payload.horas})
    salvar(db)
    db.expire(chamado)
    return _ler(db, _chamado(db, chamado_id, usuario), usuario)


@router.post("/acessos/{acesso_id}/encerrar", response_model=ChamadoRead)
def encerrar_acesso(acesso_id: IdPath, db: Session = Depends(get_db),
                    usuario: Usuario = Depends(get_usuario_atual)) -> ChamadoRead:
    """Recusa o pedido ou corta o acesso antes do prazo."""
    acesso = db.get(AcessoSuporte, acesso_id)
    if acesso is None or acesso.chamado_id is None or not (_edita(db, acesso.projeto_id, usuario) or acesso.autorizado_por_id == usuario.id):
        raise HTTPException(status_code=404, detail="Acesso não encontrado.")
    chamado = _chamado(db, acesso.chamado_id, usuario)
    if acesso.encerrado_em is None:
        acesso.encerrado_em, acesso.encerrado_por_id = agora_utc(), usuario.id
        auditoria.registrar(db, "suporte.acesso_encerrado", "acesso_suporte", acesso.id, usuario=usuario,
                            projeto_id=acesso.projeto_id, detalhes={"chamado": chamado.id})
        salvar(db)
    db.expire(chamado)
    return _ler(db, _chamado(db, chamado.id, usuario), usuario)


@router.post("/erros", status_code=status.HTTP_204_NO_CONTENT)
def erro_do_app(payload: ErroDoApp, request: Request, db: Session = Depends(get_db),
                usuario: Usuario = Depends(get_usuario_atual)) -> None:
    """Erro de tela do OMPY (o próprio app manda): aparece na central com a cidade de onde veio."""
    limite_erros_app.por_usuario(usuario.id)
    suporte.registrar_ocorrencia(db, origem="app", tipo="erro_na_tela", mensagem=payload.mensagem,
                                 empresa_id=usuario.empresa_id, usuario_id=usuario.id, rota=payload.rota, ip=ip_de(request))
    salvar(db)

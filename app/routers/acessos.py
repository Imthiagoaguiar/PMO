"""
Portal de acessos do TI/RH da empresa: aprova (ou recusa) as contas criadas pelo cadastro, cria contas com senha
provisória, coloca as pessoas nas áreas, define quem é PMO e desativa quem saiu da empresa.
TI/RH NÃO vê projetos: aqui só aparecem pessoas, áreas e quantidades.

GET /areas/minhas (qualquer pessoa): as áreas de quem está logado, para escolher a área de um projeto novo.
"""

from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import acessos, auditoria, planos, services
from app.database import get_db
from app.deps import IdPath, exigir_papel, get_usuario_atual, salvar
from app.integracoes import notificacoes
from app.models import Area, Empresa, PapelUsuario, Projeto, Usuario, UsuarioArea
from app.schemas import AprovarConta, AreaNova, AreaRead, AreaResumo, AtualizarPessoa, PessoaEmpresa, PessoaNova

router = APIRouter(prefix="/acessos", tags=["Acessos (TI/RH)"])
areas_router = APIRouter(prefix="/areas", tags=["Acessos (TI/RH)"])

ti_rh = exigir_papel(PapelUsuario.ACESSOS)


def _empresa(db: Session, usuario: Usuario) -> Empresa:
    empresa = db.get(Empresa, usuario.empresa_id) if usuario.empresa_id else None
    if empresa is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")
    return empresa


def _pessoa_da_empresa(db: Session, empresa: Empresa, usuario_id: int) -> Usuario:
    alvo = db.get(Usuario, usuario_id)
    # Pessoa de outra empresa (ou o operador da plataforma): 404, sem revelar que existe.
    if alvo is None or alvo.empresa_id != empresa.id or alvo.papel == PapelUsuario.ADMIN:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pessoa não encontrada.")
    return alvo


def _area_da_empresa(db: Session, empresa: Empresa, area_id: int) -> Area:
    area = db.get(Area, area_id)
    if area is None or area.empresa_id != empresa.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Área não encontrada.")
    return area


# ---------- Áreas ----------


@areas_router.get("/minhas", response_model=List[AreaResumo])
def minhas_areas(db: Session = Depends(get_db), usuario: Usuario = Depends(get_usuario_atual)) -> List[AreaResumo]:
    return [AreaResumo(id=a.id, nome=a.nome) for a in db.scalars(
        select(Area).join(UsuarioArea, UsuarioArea.area_id == Area.id).where(UsuarioArea.usuario_id == usuario.id)
        .order_by(Area.nome))]


@router.get("/areas", response_model=List[AreaRead])
def listar_areas(db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> List[AreaRead]:
    return acessos.areas_com_contagem(db, _empresa(db, usuario).id)


@router.post("/areas", response_model=AreaRead, status_code=status.HTTP_201_CREATED)
def criar_area(payload: AreaNova, db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> AreaRead:
    empresa = _empresa(db, usuario)
    area = Area(empresa_id=empresa.id, nome=payload.nome)
    db.add(area)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Já existe uma área com esse nome.")
    auditoria.registrar(db, "acessos.area_criada", "area", area.id, usuario=usuario, detalhes={"nome": area.nome})
    salvar(db)
    return AreaRead(id=area.id, nome=area.nome)


@router.patch("/areas/{area_id}", response_model=AreaRead)
def renomear_area(area_id: IdPath, payload: AreaNova, db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> AreaRead:
    empresa = _empresa(db, usuario)
    area = _area_da_empresa(db, empresa, area_id)
    antes = area.nome
    area.nome = payload.nome
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Já existe uma área com esse nome.")
    auditoria.registrar(db, "acessos.area_renomeada", "area", area.id, usuario=usuario, detalhes={"nome": [antes, area.nome]})
    salvar(db)
    return next(a for a in acessos.areas_com_contagem(db, empresa.id) if a.id == area.id)


@router.delete("/areas/{area_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_area(area_id: IdPath, db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> None:
    empresa = _empresa(db, usuario)
    area = _area_da_empresa(db, empresa, area_id)
    projetos = db.scalar(select(func.count()).select_from(Projeto).where(Projeto.area_id == area.id)) or 0
    if projetos:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"A área tem {projetos} projeto(s): não dá para excluir (os projetos ficariam sem área).")
    auditoria.registrar(db, "acessos.area_excluida", "area", area.id, usuario=usuario, detalhes={"nome": area.nome})
    db.execute(delete(UsuarioArea).where(UsuarioArea.area_id == area.id))
    db.delete(area)
    salvar(db)


# ---------- Pessoas ----------


@router.get("/pessoas", response_model=List[PessoaEmpresa])
def listar_pessoas(
    pendentes: Optional[bool] = Query(None, description="true: só as contas esperando aprovação"),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(ti_rh),
) -> List[PessoaEmpresa]:
    return acessos.pessoas(db, _empresa(db, usuario).id, pendentes)


@router.post("/pessoas", response_model=PessoaEmpresa, status_code=status.HTTP_201_CREATED)
def criar_pessoa(payload: PessoaNova, db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> PessoaEmpresa:
    """Conta já aprovada, com senha provisória (a pessoa troca no primeiro login)."""
    empresa = _empresa(db, usuario)
    nova = acessos.criar_pessoa(db, empresa, payload.nome, str(payload.email), payload.senha_provisoria, payload.papel,
                                payload.area_ids, provisoria=True)
    auditoria.registrar(db, "acessos.pessoa_criada", "usuario", nova.id, usuario=usuario,
                        detalhes={"email": nova.email, "papel": nova.papel, "areas": payload.area_ids})
    salvar(db)
    return acessos.pessoa(db, nova)


@router.post("/pessoas/{usuario_id}/aprovar", response_model=PessoaEmpresa)
def aprovar(usuario_id: IdPath, payload: AprovarConta, tarefas: BackgroundTasks, db: Session = Depends(get_db),
            usuario: Usuario = Depends(ti_rh)) -> PessoaEmpresa:
    empresa = _empresa(db, usuario)
    alvo = _pessoa_da_empresa(db, empresa, usuario_id)
    if not alvo.aguardando_aprovacao:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Esta conta já foi aprovada.")
    planos.exigir_vaga(db, empresa)
    ids = acessos.areas_validas(db, empresa.id, payload.area_ids)
    alvo.aguardando_aprovacao, alvo.papel = False, PapelUsuario(payload.papel)
    acessos.definir_areas(db, alvo, ids)
    auditoria.registrar(db, "acessos.conta_aprovada", "usuario", alvo.id, usuario=usuario,
                        detalhes={"email": alvo.email, "papel": alvo.papel, "areas": ids})
    salvar(db)
    tarefas.add_task(notificacoes.enviar_conta_aprovada, alvo.email, alvo.nome)
    return acessos.pessoa(db, alvo)


@router.delete("/pessoas/{usuario_id}/recusar", status_code=status.HTTP_204_NO_CONTENT)
def recusar(usuario_id: IdPath, db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> None:
    """Pedido de conta recusado: a conta pendente (que nunca entrou) é apagada."""
    empresa = _empresa(db, usuario)
    alvo = _pessoa_da_empresa(db, empresa, usuario_id)
    if not alvo.aguardando_aprovacao:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Esta conta já foi aprovada: para tirar o acesso, desative a pessoa.")
    auditoria.registrar(db, "acessos.conta_recusada", "usuario", None, usuario=usuario, detalhes={"email": alvo.email})
    db.delete(alvo)
    salvar(db)


@router.patch("/pessoas/{usuario_id}", response_model=PessoaEmpresa)
def atualizar_pessoa(usuario_id: IdPath, payload: AtualizarPessoa, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(ti_rh)) -> PessoaEmpresa:
    """Cargo (PMO, membro, TI/RH), áreas e ativo. Desativar (saiu da empresa) derruba as sessões na hora."""
    empresa = _empresa(db, usuario)
    alvo = _pessoa_da_empresa(db, empresa, usuario_id)
    if alvo.aguardando_aprovacao:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Aprove ou recuse a conta primeiro.")
    if alvo.id == usuario.id and (payload.ativo is False or (payload.papel and payload.papel != "acessos")):
        raise HTTPException(status_code=422, detail="Você não pode tirar o seu próprio acesso de TI/RH.")
    detalhes = {}
    if payload.papel is not None and PapelUsuario(payload.papel) != alvo.papel:
        detalhes["papel"] = [alvo.papel.value, payload.papel]
        alvo.papel = PapelUsuario(payload.papel)
    if payload.area_ids is not None:
        ids = acessos.areas_validas(db, empresa.id, payload.area_ids)
        antes = sorted(db.scalars(select(UsuarioArea.area_id).where(UsuarioArea.usuario_id == alvo.id)))
        if sorted(ids) != antes:
            detalhes["areas"] = [antes, sorted(ids)]
            acessos.definir_areas(db, alvo, ids)
    if payload.ativo is not None and payload.ativo != alvo.ativo:
        if payload.ativo:
            planos.exigir_vaga(db, empresa)  # reativar ocupa vaga de novo
        detalhes["ativo"] = [alvo.ativo, payload.ativo]
        alvo.ativo = payload.ativo
        if not alvo.ativo:
            services.derrubar_sessoes(db, alvo)
    if detalhes:
        auditoria.registrar(db, "acessos.pessoa_atualizada", "usuario", alvo.id, usuario=usuario,
                            detalhes={"email": alvo.email, **detalhes})
        salvar(db)
    return acessos.pessoa(db, alvo)

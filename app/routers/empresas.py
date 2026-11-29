"""
Painel do operador da plataforma (o dono do SaaS): cadastra as empresas clientes (nome, CNPJ, domínios de e-mail
e áreas iniciais) e cria as primeiras contas com senha provisória (normalmente o TI/RH, que depois aprova o resto).
Aqui só aparecem empresas, pessoas e quantidades: nunca o conteúdo dos projetos.
"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import acessos, auditoria
from app.database import get_db
from app.deps import IdPath, exigir_papel, salvar
from app.models import Area, Empresa, PapelUsuario, Usuario
from app.schemas import AreaResumo, EmpresaAtualizar, EmpresaNova, EmpresaRead, PessoaEmpresa, PessoaNova

router = APIRouter(prefix="/empresas", tags=["Empresas (operador)"])
operador = exigir_papel(PapelUsuario.ADMIN)


def _ler(db: Session, empresas: List[Empresa]) -> List[EmpresaRead]:
    ids = [e.id for e in empresas]
    contagem = {eid: (total, pendentes) for eid, total, pendentes in db.execute(
        select(Usuario.empresa_id, func.count(), func.count().filter(Usuario.aguardando_aprovacao.is_(True)))
        .where(Usuario.empresa_id.in_(ids)).group_by(Usuario.empresa_id))} if ids else {}
    return [EmpresaRead(id=e.id, nome=e.nome, cnpj=e.cnpj, dominios=e.dominios or [], ativa=e.ativa,
                        areas=[AreaResumo(id=a.id, nome=a.nome) for a in e.areas],
                        pessoas=contagem.get(e.id, (0, 0))[0], pendentes=contagem.get(e.id, (0, 0))[1])
            for e in empresas]


def _empresa(db: Session, empresa_id: int) -> Empresa:
    empresa = db.get(Empresa, empresa_id)
    if empresa is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada.")
    return empresa


@router.get("", response_model=List[EmpresaRead])
def listar(db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> List[EmpresaRead]:
    return _ler(db, list(db.scalars(select(Empresa).options(selectinload(Empresa.areas)).order_by(Empresa.nome))))


@router.post("", response_model=EmpresaRead, status_code=status.HTTP_201_CREATED)
def criar(payload: EmpresaNova, db: Session = Depends(get_db), usuario: Usuario = Depends(operador)) -> EmpresaRead:
    if db.scalar(select(Empresa.id).where(Empresa.cnpj == payload.cnpj)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Já existe uma empresa com este CNPJ.")
    empresa = Empresa(nome=payload.nome, cnpj=payload.cnpj, dominios=payload.dominios)
    empresa.areas = [Area(nome=nome) for nome in payload.areas]
    db.add(empresa)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Já existe uma empresa com este CNPJ.")
    auditoria.registrar(db, "empresa.criada", "empresa", empresa.id, usuario=usuario,
                        detalhes={"nome": empresa.nome, "cnpj": empresa.cnpj, "dominios": empresa.dominios, "areas": payload.areas})
    salvar(db)
    return _ler(db, [empresa])[0]


@router.patch("/{empresa_id}", response_model=EmpresaRead)
def atualizar(empresa_id: IdPath, payload: EmpresaAtualizar, db: Session = Depends(get_db),
              usuario: Usuario = Depends(operador)) -> EmpresaRead:
    empresa = _empresa(db, empresa_id)
    alteracoes = payload.model_dump(exclude_unset=True)
    diff = {k: [getattr(empresa, k), v] for k, v in alteracoes.items() if getattr(empresa, k) != v}
    for campo, valor in alteracoes.items():
        setattr(empresa, campo, valor)
    if diff:
        auditoria.registrar(db, "empresa.atualizada", "empresa", empresa.id, usuario=usuario, detalhes=diff)
        salvar(db)
    return _ler(db, [empresa])[0]


@router.post("/{empresa_id}/pessoas", response_model=PessoaEmpresa, status_code=status.HTTP_201_CREATED)
def criar_pessoa(empresa_id: IdPath, payload: PessoaNova, db: Session = Depends(get_db),
                 usuario: Usuario = Depends(operador)) -> PessoaEmpresa:
    """As primeiras contas da empresa (ex.: o TI/RH), com senha provisória: troca obrigatória no 1º login."""
    empresa = _empresa(db, empresa_id)
    nova = acessos.criar_pessoa(db, empresa, payload.nome, str(payload.email), payload.senha_provisoria, payload.papel,
                                payload.area_ids, provisoria=True)
    auditoria.registrar(db, "empresa.pessoa_criada", "usuario", nova.id, usuario=usuario,
                        detalhes={"empresa": empresa.nome, "email": nova.email, "papel": nova.papel})
    salvar(db)
    return acessos.pessoa(db, nova)

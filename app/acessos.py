"""
Regras de contas e áreas do SaaS, usadas pelo portal de acessos (TI/RH), pelo painel de empresas (operador)
e pelo cadastro público. Nada aqui lê projetos: TI/RH e operador cuidam de QUEM entra, não do conteúdo.
"""

from collections import defaultdict
from typing import Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import planos, senhas
from app.models import Area, Empresa, PapelUsuario, Projeto, Usuario, UsuarioArea
from app.schemas import AreaRead, AreaResumo, PessoaEmpresa
from app.security import gerar_hash_senha


def dominio_do_email(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def exigir_dominio(empresa: Empresa, email: str) -> None:
    if dominio_do_email(email) not in (empresa.dominios or []):
        aceitos = ", ".join(f"@{d}" for d in empresa.dominios or []) or "(nenhum cadastrado)"
        raise HTTPException(status_code=422, detail=f"Use o seu e-mail da empresa ({aceitos}).")


def validar_senha(senha: str, email: str, nome: str) -> None:
    try:
        senhas.validar_senha(senha, email, nome)
    except senhas.SenhaFraca as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def areas_validas(db: Session, empresa_id: int, area_ids: List[int]) -> List[int]:
    """Só áreas da própria empresa (id de área de outra empresa = 422, sem dizer de quem é)."""
    ids = list(dict.fromkeys(area_ids))
    if not ids:
        return []
    achadas = set(db.scalars(select(Area.id).where(Area.empresa_id == empresa_id, Area.id.in_(ids))))
    if len(achadas) != len(ids):
        raise HTTPException(status_code=422, detail="Escolha só áreas desta empresa.")
    return ids


def definir_areas(db: Session, usuario: Usuario, area_ids: List[int]) -> None:
    db.execute(delete(UsuarioArea).where(UsuarioArea.usuario_id == usuario.id))
    db.add_all([UsuarioArea(usuario_id=usuario.id, area_id=a) for a in area_ids])


def areas_por_usuario(db: Session, usuario_ids: List[int]) -> Dict[int, List[AreaResumo]]:
    por: Dict[int, List[AreaResumo]] = defaultdict(list)
    if usuario_ids:
        for uid, aid, nome in db.execute(
            select(UsuarioArea.usuario_id, Area.id, Area.nome).join(Area, Area.id == UsuarioArea.area_id)
            .where(UsuarioArea.usuario_id.in_(usuario_ids)).order_by(Area.nome)
        ):
            por[uid].append(AreaResumo(id=aid, nome=nome))
    return por


def pessoas(db: Session, empresa_id: int, pendentes: Optional[bool] = None) -> List[PessoaEmpresa]:
    consulta = select(Usuario).where(Usuario.empresa_id == empresa_id).order_by(Usuario.aguardando_aprovacao.desc(), Usuario.nome)
    if pendentes is not None:
        consulta = consulta.where(Usuario.aguardando_aprovacao.is_(pendentes))
    lista = list(db.scalars(consulta))
    areas = areas_por_usuario(db, [u.id for u in lista])
    return [PessoaEmpresa(id=u.id, nome=u.nome, email=u.email, papel=u.papel, ativo=u.ativo,
                          aguardando_aprovacao=u.aguardando_aprovacao, areas=areas.get(u.id, []), criado_em=u.criado_em)
            for u in lista]


def pessoa(db: Session, usuario: Usuario) -> PessoaEmpresa:
    return PessoaEmpresa(id=usuario.id, nome=usuario.nome, email=usuario.email, papel=usuario.papel, ativo=usuario.ativo,
                         aguardando_aprovacao=usuario.aguardando_aprovacao,
                         areas=areas_por_usuario(db, [usuario.id]).get(usuario.id, []), criado_em=usuario.criado_em)


def areas_com_contagem(db: Session, empresa_id: int) -> List[AreaRead]:
    """Nomes e QUANTIDADES (pessoas e projetos) por área: nunca o conteúdo dos projetos."""
    pessoas_por = dict(db.execute(
        select(UsuarioArea.area_id, func.count()).join(Area, Area.id == UsuarioArea.area_id)
        .where(Area.empresa_id == empresa_id).group_by(UsuarioArea.area_id)
    ).all())
    projetos_por = dict(db.execute(
        select(Projeto.area_id, func.count()).where(Projeto.empresa_id == empresa_id, Projeto.area_id.is_not(None))
        .group_by(Projeto.area_id)
    ).all())
    return [AreaRead(id=a.id, nome=a.nome, pessoas=pessoas_por.get(a.id, 0), projetos=projetos_por.get(a.id, 0))
            for a in db.scalars(select(Area).where(Area.empresa_id == empresa_id).order_by(Area.nome))]


def criar_pessoa(db: Session, empresa: Empresa, nome: str, email: str, senha: str, papel: str,
                 area_ids: List[int], provisoria: bool) -> Usuario:
    """Conta já aprovada (criada pelo TI/RH ou pelo operador). Senha provisória: troca obrigatória no 1º login."""
    email = email.strip().lower()
    exigir_dominio(empresa, email)
    validar_senha(senha, email, nome)
    if db.scalar(select(Usuario.id).where(Usuario.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Já existe uma conta com este e-mail.")
    planos.exigir_vaga(db, empresa)
    ids = areas_validas(db, empresa.id, area_ids)
    usuario = Usuario(email=email, nome=nome, senha_hash=gerar_hash_senha(senha), papel=PapelUsuario(papel),
                      empresa_id=empresa.id, trocar_senha=provisoria)
    db.add(usuario)
    db.flush()
    definir_areas(db, usuario, ids)
    return usuario

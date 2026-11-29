"""
Rastreador de bugs (lado do usuário, invisível; descrito nos termos de uso): o app manda aqui os erros de tela.

Aberta (sem login), porque a tela de login também pode quebrar. Por isso: limite por IP, tamanho máximo, e a
mensagem e a pilha são limpas de novo aqui (app/rastreador.py). Com sessão válida, anota a empresa.
"""

from typing import Optional

import jwt
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app import rastreador
from app.database import get_db
from app.deps import salvar
from app.models import Usuario
from app.rate_limit import LimitadorTaxa, ip_de
from app.schemas_suporte import ErroRastreado
from app.security import decodificar_access_token

router = APIRouter(prefix="/rastreador", tags=["Rastreador de bugs"])

limite_erros = LimitadorTaxa("rastreador", max_requisicoes=30, janela_segundos=60)


def _usuario_se_houver(request: Request, db: Session) -> Optional[Usuario]:
    cabecalho = request.headers.get("authorization", "")
    if not cabecalho.lower().startswith("bearer "):
        return None
    try:
        acesso = decodificar_access_token(cabecalho[7:].strip())
    except jwt.InvalidTokenError:
        return None
    usuario = db.get(Usuario, acesso.usuario_id)
    return usuario if usuario is not None and usuario.ativo and acesso.versao_sessao == usuario.versao_sessao else None


@router.post("/erros", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(limite_erros)])
def receber_erro(payload: ErroRastreado, request: Request, db: Session = Depends(get_db)) -> None:
    usuario = _usuario_se_houver(request, db)
    rastreador.registrar(
        db, origem="app", tipo=payload.tipo, mensagem=payload.mensagem,
        pilha=rastreador.limpar_pilha_do_app(payload.pilha), rota=payload.rota, ip=ip_de(request),
        empresa_id=usuario.empresa_id if usuario else None, usuario_id=usuario.id if usuario else None,
        versao=rastreador.curto(payload.versao, 40), navegador=rastreador.curto(payload.navegador, 60),
    )
    salvar(db)

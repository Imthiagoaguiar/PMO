"""Mente pensante (Claude) na central: conversas do operador sobre bugs e código. Só o operador."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import mente
from app.database import get_db
from app.deps import IdPath, exigir_papel, salvar
from app.models import Bug, ConversaMente, MensagemMente, PapelUsuario, Usuario
from app.schemas_suporte import ConversaMenteRead, ConversaMenteResumo, MensagemNova, NovaConversaMente

router = APIRouter(prefix="/central/mente", tags=["Mente pensante"])
operador = exigir_papel(PapelUsuario.ADMIN)

NAO_CONFIGURADA = ("A mente pensante ainda não está configurada: coloque ANTHROPIC_API_KEY no .env e rode "
                   "python -m app.cli mente-configurar (veja o README).")


def _exigir_configurada() -> None:
    if not mente.configurada():
        # 409 (e não 503): não é falha passageira, é algo a configurar (veja o README).
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NAO_CONFIGURADA)


def _conversa(db: Session, conversa_id: int) -> ConversaMente:
    conversa = db.scalar(select(ConversaMente).where(ConversaMente.id == conversa_id).options(selectinload(ConversaMente.mensagens)))
    if conversa is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada.")
    return conversa


@router.get("/conversas", response_model=List[ConversaMenteResumo])
def conversas(db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> list:
    return list(db.scalars(select(ConversaMente).order_by(ConversaMente.atualizada_em.desc()).limit(100)))


@router.post("/conversas", response_model=ConversaMenteRead, status_code=status.HTTP_201_CREATED)
def nova_conversa(payload: NovaConversaMente, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> ConversaMente:
    _exigir_configurada()
    texto = payload.texto.strip()
    if payload.bug_id is not None:
        bug = db.get(Bug, payload.bug_id)
        if bug is None:
            raise HTTPException(status_code=404, detail="Bug não encontrado.")
        texto = f"Bug nº {bug.id} do rastreador ({bug.titulo}).\n\n{texto}"
    conversa = ConversaMente(titulo=" ".join(payload.texto.split())[:120], bug_id=payload.bug_id, situacao="pensando")
    conversa.mensagens.append(MensagemMente(papel="operador", texto=payload.texto.strip()))
    db.add(conversa)
    salvar(db)
    mente.iniciar(conversa.id, texto)
    return _conversa(db, conversa.id)


@router.get("/conversas/{conversa_id}", response_model=ConversaMenteRead)
def ver_conversa(conversa_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> ConversaMente:
    return _conversa(db, conversa_id)


@router.post("/conversas/{conversa_id}/mensagens", response_model=ConversaMenteRead, status_code=status.HTTP_201_CREATED)
def continuar(conversa_id: IdPath, payload: MensagemNova, db: Session = Depends(get_db),
              _: Usuario = Depends(operador)) -> ConversaMente:
    _exigir_configurada()
    conversa = _conversa(db, conversa_id)
    if conversa.situacao == "pensando":
        raise HTTPException(status_code=409, detail="A mente ainda está trabalhando na mensagem anterior. Espere ou pare.")
    if conversa.situacao == "encerrada":
        raise HTTPException(status_code=409, detail="Esta conversa foi encerrada pela Anthropic. Comece outra.")
    conversa.mensagens.append(MensagemMente(papel="operador", texto=payload.texto))
    conversa.situacao, conversa.erro = "pensando", None
    salvar(db)
    mente.iniciar(conversa.id, payload.texto)
    db.expire(conversa)
    return _conversa(db, conversa_id)


@router.post("/conversas/{conversa_id}/retomar", response_model=ConversaMenteRead)
def retomar(conversa_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> ConversaMente:
    """A API reiniciou no meio de uma rodada: busca o que ficou para trás na sessão e segue."""
    _exigir_configurada()
    conversa = _conversa(db, conversa_id)
    if not conversa.sessao_id:
        raise HTTPException(status_code=409, detail="Esta conversa ainda não começou na Anthropic.")
    conversa.situacao = "pensando"
    salvar(db)
    mente.iniciar(conversa.id, None)
    db.expire(conversa)
    return _conversa(db, conversa_id)


@router.post("/conversas/{conversa_id}/parar", status_code=status.HTTP_204_NO_CONTENT)
def parar(conversa_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> None:
    _exigir_configurada()
    conversa = _conversa(db, conversa_id)
    if conversa.sessao_id and conversa.situacao == "pensando":
        mente.interromper(conversa.sessao_id)

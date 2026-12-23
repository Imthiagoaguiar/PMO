"""
Entrada de e-mails do SAC (webhook): o encaminhador de e-mails (CloudMailin, Mailgun, Postmark, um Apps Script...)
manda cada e-mail recebido em sac@... para POST /sac/email com o header X-METVO-SAC-Token.

O agente do SAC reconhece a empresa pelo remetente: se for de uma empresa cliente, o chamado é criado na hora (e
triado); senão, a mensagem fica na caixa de entrada da central para o operador decidir.
"""

import hmac
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app import auditoria, sac
from app.config import settings
from app.database import get_db
from app.deps import salvar
from app.models import Chamado, MensagemSac
from app.rate_limit import LimitadorTaxa
from app.schemas_suporte import EmailSac

router = APIRouter(prefix="/sac", tags=["SAC"])

limite_emails = LimitadorTaxa("sac-email", max_requisicoes=120, janela_segundos=60)


@router.post("/email", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(limite_emails)])
def receber_email(payload: EmailSac, tarefas: BackgroundTasks, db: Session = Depends(get_db),
                  token: Optional[str] = Header(None, alias="X-METVO-SAC-Token")) -> dict:
    if not settings.sac_webhook_token or not token or not hmac.compare_digest(token, settings.sac_webhook_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Não autenticado.")
    mensagem = MensagemSac(canal="email", remetente=payload.de.strip()[:320], assunto=(payload.assunto or "").strip()[:500] or None,
                           texto=payload.texto.strip()[:50000])
    db.add(mensagem)
    db.flush()
    texto = f"Assunto: {mensagem.assunto}\n\n{mensagem.texto}" if mensagem.assunto else mensagem.texto
    leitura = sac.ler_mensagem(db, texto, mensagem.remetente, canal_padrao="email")
    chamado_id = None
    if leitura["empresa_id"]:
        chamado = Chamado(empresa_id=leitura["empresa_id"], aberto_por_id=leitura["aberto_por_id"], canal="email",
                          titulo=leitura["titulo"], descricao=leitura["descricao"], gravidade=leitura["gravidade"])
        db.add(chamado)
        db.flush()
        mensagem.chamado_id, mensagem.empresa_id, chamado_id = chamado.id, leitura["empresa_id"], chamado.id
        auditoria.registrar(db, "chamado.registrado", "chamado", chamado.id, detalhes={"canal": "email", "automatico": True})
        tarefas.add_task(sac.triar_em_segundo_plano, chamado.id)
    salvar(db)
    return {"mensagem_id": mensagem.id, "chamado_id": chamado_id}

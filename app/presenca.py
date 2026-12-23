"""
Presença (quem está usando o METVO agora, de onde e por quanto tempo), para os indicadores da central de suporte.

A cada requisição autenticada (no máximo 1 gravação por pessoa por minuto, por processo), o período aberto da
pessoa naquele IP avança; 30 minutos parado ou sair encerra o período. Só guarda IP, cidade aproximada e horários.
"""

import logging
import threading
import time
from datetime import timedelta
from typing import Dict, Optional

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import geoip
from app.models import Presenca, Usuario
from app.security import agora_utc

logger = logging.getLogger(__name__)

INTERVALO_GRAVACAO_S = 60
OCIOSO = timedelta(minutes=30)
AGORA = timedelta(minutes=5)  # visto nos últimos 5 min = "logado agora"

_trava = threading.Lock()
_ultima: Dict[int, float] = {}


def limpar() -> None:
    with _trava:
        _ultima.clear()


def registrar(db: Session, usuario: Usuario, ip: Optional[str]) -> None:
    """Chamado no começo da requisição (antes de qualquer alteração da rota): grava e confirma na hora."""
    agora_m = time.monotonic()
    with _trava:
        if agora_m - _ultima.get(usuario.id, -1e9) < INTERVALO_GRAVACAO_S:
            return
        _ultima[usuario.id] = agora_m
    agora = agora_utc()
    try:
        aberta = db.scalar(
            select(Presenca).where(Presenca.usuario_id == usuario.id, Presenca.encerrada.is_(False),
                                   Presenca.fim >= agora - OCIOSO, Presenca.ip == ip)
            .order_by(Presenca.id.desc()).limit(1)
        )
        if aberta is not None:
            aberta.fim = agora
        else:
            local = geoip.localizar(ip)
            db.add(Presenca(
                usuario_id=usuario.id, empresa_id=usuario.empresa_id, inicio=agora, fim=agora, ip=ip,
                cidade=local.cidade if local else None, estado=local.estado if local else None,
                pais=local.pais if local else None, latitude=local.latitude if local else None,
                longitude=local.longitude if local else None,
            ))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Não foi possível registrar a presença do usuário %s", usuario.id, exc_info=True)


def encerrar(db: Session, usuario_id: int) -> None:
    """Saiu (logout): o período termina agora."""
    with _trava:
        _ultima.pop(usuario_id, None)
    db.execute(
        update(Presenca).where(Presenca.usuario_id == usuario_id, Presenca.encerrada.is_(False),
                               Presenca.fim >= agora_utc() - OCIOSO)
        .values(encerrada=True, fim=agora_utc()).execution_options(synchronize_session=False)
    )

"""
Agente de monitoramento (programa instalado pelo TI do cliente em cada computador; ver agente/README.md).

- POST /agentes/registrar: com o código de instalação da empresa, o computador ganha um token próprio.
- POST /agentes/status: a cada minuto, só dados técnicos (CPU, memória, disco, se alcança o OMPY, erros).
  Nunca conteúdo de projeto. O IP de onde veio dá a cidade aproximada no mapa da central.
- /acessos/agentes: o TI/RH da empresa gera o código e vê/desliga os computadores da empresa dele.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import auditoria, suporte
from app.config import settings
from app.database import get_db
from app.deps import IdPath, exigir_papel, salvar
from app.models import Agente, Empresa, PapelUsuario, Usuario
from app.rate_limit import LimitadorTaxa, ip_de
from app.routers.central import trocar_codigo_agente
from app.schemas_suporte import (
    AgenteRead,
    AgenteRegistrado,
    CodigoAgente,
    InfoCodigoAgente,
    RegistroAgente,
    RespostaStatus,
    StatusDoAgente,
)
from app.security import agora_utc

router = APIRouter(prefix="/agentes", tags=["Agentes"])
ti_router = APIRouter(prefix="/acessos/agentes", tags=["Acessos"])

# Um escritório inteiro atrás do mesmo IP manda 1 status por computador por minuto.
limite_registro = LimitadorTaxa("agente-registro", max_requisicoes=30, janela_segundos=15 * 60)
limite_status = LimitadorTaxa("agente-status", max_requisicoes=1200, janela_segundos=60)

CODIGO_INVALIDO = "Código de instalação inválido. Peça um novo ao TI/RH da empresa."


@router.post("/registrar", response_model=AgenteRegistrado, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(limite_registro)])
def registrar(payload: RegistroAgente, request: Request, db: Session = Depends(get_db)) -> AgenteRegistrado:
    empresa = db.scalar(select(Empresa).where(
        Empresa.codigo_agente_hash == suporte.hash_segredo(suporte.normalizar_codigo(payload.codigo))))
    if empresa is None or not empresa.ativa:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=CODIGO_INVALIDO)
    token = suporte.novo_token_agente()
    agente = Agente(empresa_id=empresa.id, nome=payload.nome.strip(), sistema=payload.sistema.strip(),
                    versao=payload.versao.strip(), token_hash=suporte.hash_segredo(token), visto_em=agora_utc())
    suporte.aplicar_local(agente, ip_de(request))
    db.add(agente)
    db.flush()
    auditoria.registrar(db, "agente.registrado", "agente", agente.id, detalhes={"empresa": empresa.id, "nome": agente.nome})
    salvar(db)
    return AgenteRegistrado(agente_id=agente.id, token=token, intervalo_segundos=settings.agente_intervalo_segundos)


def _agente_do_token(db: Session, authorization: Optional[str]) -> Agente:
    negado = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Agente não reconhecido.",
                           headers={"WWW-Authenticate": "Bearer"})
    if not authorization or not authorization.startswith("Bearer " + suporte.PREFIXO_TOKEN):
        raise negado
    agente = db.scalar(select(Agente).where(Agente.token_hash == suporte.hash_segredo(authorization[7:].strip()))
                       .options(selectinload(Agente.empresa)))
    if agente is None or agente.revogado_em is not None or not agente.empresa.ativa:
        raise negado
    return agente


@router.post("/status", response_model=RespostaStatus, dependencies=[Depends(limite_status)])
def receber_status(payload: StatusDoAgente, request: Request, db: Session = Depends(get_db),
                   authorization: Optional[str] = Header(None)) -> RespostaStatus:
    agente = _agente_do_token(db, authorization)
    ip = ip_de(request)
    if ip != agente.ip:
        suporte.aplicar_local(agente, ip)
    metricas = payload.metricas.model_dump(exclude_none=True)
    situacao, motivo = suporte.avaliar(metricas, payload.api_ok, payload.erros)
    anterior, erro_anterior = agente.situacao, agente.ultimo_erro
    agente.situacao, agente.metricas, agente.visto_em = situacao, metricas, agora_utc()
    if payload.versao:
        agente.versao = payload.versao[:30]
    if situacao != "ok":
        agente.ultimo_erro = motivo[:500] if motivo else None
        # Uma ocorrência por problema novo (não a cada minuto em que ele continua).
        if situacao != anterior or motivo != erro_anterior:
            suporte.registrar_ocorrencia(db, origem="agente", tipo=f"agente.{situacao}", mensagem=motivo or situacao,
                                         empresa_id=agente.empresa_id, agente=agente, ip=ip)
    salvar(db)
    return RespostaStatus(intervalo_segundos=settings.agente_intervalo_segundos, situacao=situacao)


# ---------- TI/RH da empresa ----------

ti_rh = exigir_papel(PapelUsuario.ACESSOS)


def _empresa(db: Session, usuario: Usuario) -> Empresa:
    empresa = db.get(Empresa, usuario.empresa_id) if usuario.empresa_id else None
    if empresa is None:
        raise HTTPException(status_code=403, detail="Sua conta não está ligada a uma empresa.")
    return empresa


@ti_router.get("", response_model=List[AgenteRead])
def agentes_da_empresa(db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> List[AgenteRead]:
    agora = agora_utc()
    return [suporte.agente_read(a, agora) for a in db.scalars(
        select(Agente).where(Agente.empresa_id == usuario.empresa_id).options(selectinload(Agente.empresa))
        .order_by(Agente.revogado_em.is_not(None), Agente.nome))]


@ti_router.get("/codigo", response_model=InfoCodigoAgente)
def info_codigo(db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> InfoCodigoAgente:
    empresa = _empresa(db, usuario)
    return InfoCodigoAgente(existe=empresa.codigo_agente_hash is not None, criado_em=empresa.codigo_agente_criado_em)


@ti_router.post("/codigo", response_model=CodigoAgente, status_code=status.HTTP_201_CREATED)
def novo_codigo(db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> CodigoAgente:
    """Gera um código novo (o anterior para de valer; os computadores já instalados continuam funcionando)."""
    return trocar_codigo_agente(db, _empresa(db, usuario), usuario)


@ti_router.delete("/{agente_id}", status_code=status.HTTP_204_NO_CONTENT)
def desligar_agente(agente_id: IdPath, db: Session = Depends(get_db), usuario: Usuario = Depends(ti_rh)) -> None:
    """Computador devolvido, perdido ou formatado: o token dele deixa de valer."""
    agente = db.get(Agente, agente_id)
    if agente is None or agente.empresa_id != usuario.empresa_id:
        raise HTTPException(status_code=404, detail="Computador não encontrado.")
    if agente.revogado_em is None:
        agente.revogado_em = agora_utc()
        auditoria.registrar(db, "agente.desligado", "agente", agente.id, usuario=usuario, detalhes={"nome": agente.nome})
        salvar(db)

"""
Regras da central de suporte: ocorrências (onde cada bug aconteceu), acesso de suporte com consentimento e os
indicadores do operador. Nada aqui lê conteúdo de projeto (só nomes, quando o acesso foi autorizado).
"""

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import geoip
from app.config import settings
from app.models import (
    AcessoSuporte,
    Bug,
    Chamado,
    Empresa,
    GravidadeChamado,
    MensagemSac,
    Ocorrencia,
    Presenca,
    StatusChamado,
    Usuario,
)
from app.presenca import AGORA
from app.schemas_suporte import AcessoRead, OcorrenciaRead
from app.security import agora_utc, como_utc

logger = logging.getLogger(__name__)


def aplicar_local(alvo: Any, ip: Optional[str]) -> None:
    alvo.ip = ip
    local = geoip.localizar(ip)
    if local is not None:
        alvo.cidade, alvo.estado, alvo.pais = local.cidade, local.estado, local.pais
        alvo.latitude, alvo.longitude = local.latitude, local.longitude


def registrar_ocorrencia(db: Session, *, origem: str, tipo: str, mensagem: str, empresa_id: Optional[int] = None,
                         usuario_id: Optional[int] = None, rota: Optional[str] = None,
                         ip: Optional[str] = None) -> Ocorrencia:
    ocorrencia = Ocorrencia(origem=origem, tipo=tipo[:60], mensagem=mensagem[:500], empresa_id=empresa_id,
                            usuario_id=usuario_id, rota=(rota or None) and rota[:200])
    aplicar_local(ocorrencia, ip)
    db.add(ocorrencia)
    return ocorrencia


def ocorrencia_read(o: Ocorrencia) -> OcorrenciaRead:
    return OcorrenciaRead(
        id=o.id, empresa_id=o.empresa_id, empresa_nome=o.empresa.nome if o.empresa else None, bug_id=o.bug_id,
        origem=o.origem, tipo=o.tipo, mensagem=o.mensagem, rota=o.rota, versao=o.versao, navegador=o.navegador,
        ip=o.ip, cidade=o.cidade, estado=o.estado, pais=o.pais, latitude=o.latitude, longitude=o.longitude,
        criado_em=o.criado_em, resolvida_em=o.resolvida_em,
    )


# ---------- Acesso de suporte ----------


def situacao_acesso(acesso: AcessoSuporte, agora: datetime) -> str:
    if acesso.encerrado_em is not None:
        return "encerrado"
    if acesso.autorizado_em is None:
        return "pedido"
    if acesso.expira_em is not None and como_utc(acesso.expira_em) <= agora:
        return "expirado"
    return "ativo"


def acesso_read(acesso: AcessoSuporte, agora: datetime, mostrar_nome: bool) -> AcessoRead:
    return AcessoRead(
        id=acesso.id, projeto_id=acesso.projeto_id,
        projeto_nome=acesso.projeto.nome_projeto if mostrar_nome and acesso.projeto else None,
        situacao=situacao_acesso(acesso, agora), pedido_em=acesso.pedido_em, autorizado_em=acesso.autorizado_em,
        autorizado_por_nome=acesso.autorizado_por.nome if acesso.autorizado_por else None,
        expira_em=acesso.expira_em, encerrado_em=acesso.encerrado_em,
    )


def autorizar(db: Session, acesso: AcessoSuporte, usuario: Usuario, horas: int) -> None:
    agora = agora_utc()
    acesso.autorizado_por_id, acesso.autorizado_em = usuario.id, agora
    acesso.expira_em, acesso.encerrado_em = agora + timedelta(hours=horas), None


def chamados_com_acesso_ativo(db: Session, ids: Iterable[int]) -> set:
    ids = list(ids)
    if not ids:
        return set()
    agora = agora_utc()
    return set(db.scalars(select(AcessoSuporte.chamado_id).where(
        AcessoSuporte.chamado_id.in_(ids), AcessoSuporte.autorizado_em.is_not(None), AcessoSuporte.encerrado_em.is_(None),
        AcessoSuporte.expira_em > agora)))


# ---------- Indicadores ----------


def _segundos(inicio: datetime, fim: datetime) -> float:
    return max((como_utc(fim) - como_utc(inicio)).total_seconds(), 0.0)


def resumo(db: Session) -> Dict[str, Any]:
    agora = agora_utc()
    logados = db.scalar(select(func.count(func.distinct(Presenca.usuario_id))).where(
        Presenca.encerrada.is_(False), Presenca.fim >= agora - AGORA)) or 0
    ultimas_24h = list(db.execute(select(Presenca.inicio, Presenca.fim, Presenca.ip).where(Presenca.fim >= agora - timedelta(hours=24))))
    semana = list(db.execute(select(Presenca.inicio, Presenca.fim).where(Presenca.inicio >= agora - timedelta(days=7))))
    duracoes = [_segundos(i, f) for i, f in semana]
    abertos = select(func.count()).select_from(Chamado).where(Chamado.status != StatusChamado.RESOLVIDO)
    bugs_abertos = select(func.count()).select_from(Bug).where(Bug.status == "aberto")
    return {
        "logados_agora": logados,
        "sessoes_24h": len(ultimas_24h),
        "tempo_medio_minutos_7d": round(sum(duracoes) / len(duracoes) / 60, 1) if duracoes else None,
        "ips_publicos_24h": len({ip for _, _, ip in ultimas_24h if geoip.eh_publico(ip)}),
        "bugs_abertos": db.scalar(bugs_abertos) or 0,
        "bugs_novos_24h": db.scalar(bugs_abertos.where(Bug.primeira_vez >= agora - timedelta(hours=24))) or 0,
        "chamados_abertos": db.scalar(abertos) or 0,
        "chamados_criticos": db.scalar(abertos.where(Chamado.gravidade == GravidadeChamado.CRITICA)) or 0,
        "chamados_esperando_suporte": db.scalar(abertos.where(Chamado.status == StatusChamado.ABERTO)) or 0,
        "sac_na_caixa": db.scalar(select(func.count()).select_from(MensagemSac).where(
            MensagemSac.chamado_id.is_(None), MensagemSac.descartada_em.is_(None))) or 0,
        "ocorrencias_24h": db.scalar(select(func.count()).select_from(Ocorrencia).where(
            Ocorrencia.criado_em >= agora - timedelta(hours=24))) or 0,
        "empresas_ativas": db.scalar(select(func.count()).select_from(Empresa).where(Empresa.ativa.is_(True))) or 0,
        "mapa_disponivel": geoip._abrir() is not None,
        "operador_ve_conteudo": settings.operador_ve_conteudo,
        "sac_com_ia": bool(settings.groq_api_key),
        "mente_configurada": bool(settings.anthropic_api_key and settings.mente_agente_id and settings.mente_ambiente_id),
    }


def pessoas_online(db: Session) -> List[Dict[str, Any]]:
    agora = agora_utc()
    linhas = db.execute(
        select(Presenca, Usuario.nome, Empresa.nome).join(Usuario, Usuario.id == Presenca.usuario_id)
        .outerjoin(Empresa, Empresa.id == Presenca.empresa_id)
        .where(Presenca.encerrada.is_(False), Presenca.fim >= agora - AGORA).order_by(Presenca.fim.desc())
    ).all()
    vistos, saida = set(), []
    for p, nome, empresa in linhas:
        if (p.usuario_id, p.ip) in vistos:
            continue
        vistos.add((p.usuario_id, p.ip))
        saida.append({"usuario_id": p.usuario_id, "nome": nome, "empresa_nome": empresa, "ip": p.ip, "cidade": p.cidade,
                      "estado": p.estado, "desde": p.inicio, "visto_em": p.fim})
    return saida


def pontos_do_mapa(db: Session) -> List[Dict[str, Any]]:
    agora = agora_utc()
    pontos: List[Dict[str, Any]] = []
    # Pessoas online agrupadas por cidade (e empresa): o mapa mostra onde, não quem.
    grupos: Dict[tuple, set] = defaultdict(set)
    for p, empresa in db.execute(
        select(Presenca, Empresa.nome).outerjoin(Empresa, Empresa.id == Presenca.empresa_id)
        .where(Presenca.encerrada.is_(False), Presenca.fim >= agora - AGORA, Presenca.latitude.is_not(None))
    ):
        grupos[(round(p.latitude, 2), round(p.longitude, 2), p.cidade, p.estado, empresa)].add(p.usuario_id)
    for (lat, lon, cidade, estado, empresa), pessoas in grupos.items():
        pontos.append({"tipo": "pessoas", "id": f"pessoas-{lat}-{lon}-{empresa}", "latitude": lat, "longitude": lon,
                       "rotulo": ", ".join(x for x in (cidade, estado) if x) or "Local aproximado",
                       "detalhe": None, "situacao": None, "quantidade": len(pessoas), "empresa_nome": empresa, "quando": None})
    # Onde os bugs aconteceram nas últimas 24 h (agrupados por bug e cidade).
    bugs: Dict[tuple, Dict[str, Any]] = {}
    for o in db.scalars(
        select(Ocorrencia).where(Ocorrencia.criado_em >= agora - timedelta(hours=24), Ocorrencia.resolvida_em.is_(None),
                                 Ocorrencia.latitude.is_not(None)).order_by(Ocorrencia.id.desc()).limit(500)
    ):
        chave = (o.bug_id or o.id, round(o.latitude, 2), round(o.longitude, 2))
        if chave in bugs:
            bugs[chave]["quantidade"] += 1
            continue
        bugs[chave] = {"tipo": "ocorrencia", "id": f"ocorrencia-{o.id}", "latitude": o.latitude, "longitude": o.longitude,
                       "rotulo": ", ".join(x for x in (o.cidade, o.estado) if x) or "Local aproximado",
                       "detalhe": o.mensagem, "situacao": o.origem, "quantidade": 1,
                       "empresa_nome": o.empresa.nome if o.empresa else None, "quando": o.criado_em, "bug_id": o.bug_id}
    return pontos + list(bugs.values())


def ips_publicos(db: Session) -> List[Dict[str, Any]]:
    agora = agora_utc()
    por_ip: Dict[str, Dict[str, Any]] = {}
    for p, empresa in db.execute(select(Presenca, Empresa.nome).outerjoin(Empresa, Empresa.id == Presenca.empresa_id)
                                 .where(Presenca.fim >= agora - timedelta(hours=24))):
        if not geoip.eh_publico(p.ip):
            continue
        item = por_ip.setdefault(p.ip, {"ip": p.ip, "cidade": p.cidade, "estado": p.estado, "pais": p.pais,
                                        "empresas": set(), "pessoas_agora": set(), "pessoas_24h": set(), "visto_em": p.fim})
        item["pessoas_24h"].add(p.usuario_id)
        if not p.encerrada and como_utc(p.fim) >= agora - AGORA:
            item["pessoas_agora"].add(p.usuario_id)
        if empresa:
            item["empresas"].add(empresa)
        if como_utc(p.fim) > como_utc(item["visto_em"]):
            item["visto_em"] = p.fim
    erros = dict(db.execute(select(Ocorrencia.ip, func.count()).where(
        Ocorrencia.criado_em >= agora - timedelta(hours=24), Ocorrencia.ip.in_(list(por_ip) or [""])).group_by(Ocorrencia.ip)).all())
    saida = [{**i, "empresas": sorted(i["empresas"]), "pessoas_agora": len(i["pessoas_agora"]),
              "pessoas_24h": len(i["pessoas_24h"]), "erros_24h": erros.get(i["ip"], 0)} for i in por_ip.values()]
    return sorted(saida, key=lambda i: como_utc(i["visto_em"]), reverse=True)

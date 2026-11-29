"""
Regras da central de suporte: situação dos agentes, ocorrências, acesso de suporte com consentimento e os
indicadores do operador. Nada aqui lê conteúdo de projeto (só nomes, quando o acesso foi autorizado).
"""

import hashlib
import logging
import secrets
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import geoip
from app.config import settings
from app.models import (
    AcessoSuporte,
    Agente,
    Chamado,
    Empresa,
    GravidadeChamado,
    Ocorrencia,
    Presenca,
    StatusChamado,
    Usuario,
)
from app.presenca import AGORA
from app.schemas_suporte import AcessoRead, AgenteRead, OcorrenciaRead
from app.security import agora_utc, como_utc

logger = logging.getLogger(__name__)

LIMITE_RECURSO = 90.0  # % de CPU, memória ou disco que vira alerta
LIMITE_LATENCIA_MS = 3000.0
PREFIXO_TOKEN = "agt_"


def hash_segredo(valor: str) -> str:
    return hashlib.sha256(valor.encode()).hexdigest()


def novo_codigo_instalacao() -> str:
    """Ex.: OMPY-7KQ2-M9XD-4TRA (sem 0/O/1/I para ditar por telefone)."""
    alfabeto = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    blocos = ["".join(secrets.choice(alfabeto) for _ in range(4)) for _ in range(3)]
    return "OMPY-" + "-".join(blocos)


def normalizar_codigo(codigo: str) -> str:
    return "".join(codigo.upper().split())


def novo_token_agente() -> str:
    return PREFIXO_TOKEN + secrets.token_urlsafe(32)


# ---------- Agentes ----------


def online(visto_em: Optional[datetime], agora: datetime) -> bool:
    return visto_em is not None and como_utc(visto_em) >= agora - timedelta(seconds=3 * settings.agente_intervalo_segundos)


def situacao_agente(agente: Agente, agora: datetime) -> str:
    if agente.revogado_em is not None:
        return "revogado"
    if not online(agente.visto_em, agora):
        return "desligado"
    return agente.situacao


def avaliar(metricas: Dict[str, Any], api_ok: bool, erros: List[str]) -> tuple:
    """(situação, motivo) a partir do que o agente mandou."""
    if not api_ok:
        return "erro", "O computador não está conseguindo falar com o OMPY."
    if erros:
        return "erro", erros[-1]
    altos = [nome for chave, nome in (("cpu_pct", "CPU"), ("memoria_pct", "memória"), ("disco_pct", "disco"))
             if (metricas.get(chave) or 0) >= LIMITE_RECURSO]
    if altos:
        return "alerta", f"Uso alto de {', '.join(altos)} no computador."
    if (metricas.get("latencia_ms") or 0) >= LIMITE_LATENCIA_MS:
        return "alerta", f"Conexão lenta até o OMPY ({metricas['latencia_ms']:.0f} ms)."
    return "ok", None


def aplicar_local(alvo: Any, ip: Optional[str]) -> None:
    alvo.ip = ip
    local = geoip.localizar(ip)
    if local is not None:
        alvo.cidade, alvo.estado, alvo.pais = local.cidade, local.estado, local.pais
        alvo.latitude, alvo.longitude = local.latitude, local.longitude
    elif not geoip.eh_publico(ip):
        alvo.cidade = alvo.estado = alvo.pais = None
        alvo.latitude = alvo.longitude = None


def registrar_ocorrencia(db: Session, *, origem: str, tipo: str, mensagem: str, empresa_id: Optional[int] = None,
                         agente: Optional[Agente] = None, usuario_id: Optional[int] = None, rota: Optional[str] = None,
                         ip: Optional[str] = None) -> Ocorrencia:
    ocorrencia = Ocorrencia(origem=origem, tipo=tipo, mensagem=mensagem[:500], empresa_id=empresa_id,
                            agente_id=agente.id if agente else None, usuario_id=usuario_id, rota=(rota or None) and rota[:200])
    if agente is not None and agente.latitude is not None and ip == agente.ip:
        ocorrencia.ip, ocorrencia.cidade, ocorrencia.estado, ocorrencia.pais = agente.ip, agente.cidade, agente.estado, agente.pais
        ocorrencia.latitude, ocorrencia.longitude = agente.latitude, agente.longitude
    else:
        aplicar_local(ocorrencia, ip)
    db.add(ocorrencia)
    return ocorrencia


def agente_read(agente: Agente, agora: datetime) -> AgenteRead:
    return AgenteRead(
        id=agente.id, empresa_id=agente.empresa_id, empresa_nome=agente.empresa.nome, nome=agente.nome,
        sistema=agente.sistema, versao=agente.versao, registrado_em=agente.registrado_em, visto_em=agente.visto_em,
        situacao=situacao_agente(agente, agora), ip=agente.ip, cidade=agente.cidade, estado=agente.estado,
        pais=agente.pais, latitude=agente.latitude, longitude=agente.longitude, metricas=agente.metricas,
        ultimo_erro=agente.ultimo_erro,
    )


def ocorrencia_read(o: Ocorrencia) -> OcorrenciaRead:
    return OcorrenciaRead(
        id=o.id, empresa_id=o.empresa_id, empresa_nome=o.empresa.nome if o.empresa else None, agente_id=o.agente_id,
        agente_nome=o.agente.nome if o.agente else None, origem=o.origem, tipo=o.tipo, mensagem=o.mensagem, rota=o.rota,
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


# ---------- Indicadores ----------


def _segundos(inicio: datetime, fim: datetime) -> float:
    return max((como_utc(fim) - como_utc(inicio)).total_seconds(), 0.0)


def resumo(db: Session) -> Dict[str, Any]:
    agora = agora_utc()
    online_desde = agora - AGORA
    logados = db.scalar(select(func.count(func.distinct(Presenca.usuario_id))).where(
        Presenca.encerrada.is_(False), Presenca.fim >= online_desde)) or 0
    ultimas_24h = list(db.execute(select(Presenca.inicio, Presenca.fim, Presenca.ip).where(Presenca.fim >= agora - timedelta(hours=24))))
    semana = list(db.execute(select(Presenca.inicio, Presenca.fim).where(Presenca.inicio >= agora - timedelta(days=7))))
    duracoes = [_segundos(i, f) for i, f in semana]
    agentes = list(db.scalars(select(Agente).where(Agente.revogado_em.is_(None))))
    situacoes = [situacao_agente(a, agora) for a in agentes]
    ips = {ip for _, _, ip in ultimas_24h if geoip.eh_publico(ip)}
    ips |= {a.ip for a in agentes if a.visto_em and como_utc(a.visto_em) >= agora - timedelta(hours=24) and geoip.eh_publico(a.ip)}
    abertos = select(func.count()).select_from(Chamado).where(Chamado.status != StatusChamado.RESOLVIDO)
    return {
        "logados_agora": logados,
        "sessoes_24h": len(ultimas_24h),
        "tempo_medio_minutos_7d": round(sum(duracoes) / len(duracoes) / 60, 1) if duracoes else None,
        "ips_publicos_24h": len(ips),
        "agentes_total": len(agentes),
        "agentes_online": sum(s in ("ok", "alerta", "erro") for s in situacoes),
        "agentes_com_problema": sum(s in ("alerta", "erro") for s in situacoes),
        "agentes_desligados": sum(s == "desligado" for s in situacoes),
        "chamados_abertos": db.scalar(abertos) or 0,
        "chamados_criticos": db.scalar(abertos.where(Chamado.gravidade == GravidadeChamado.CRITICA)) or 0,
        "chamados_esperando_suporte": db.scalar(abertos.where(Chamado.status == StatusChamado.ABERTO)) or 0,
        "ocorrencias_24h": db.scalar(select(func.count()).select_from(Ocorrencia).where(
            Ocorrencia.criado_em >= agora - timedelta(hours=24))) or 0,
        "empresas_ativas": db.scalar(select(func.count()).select_from(Empresa).where(Empresa.ativa.is_(True))) or 0,
        "mapa_disponivel": geoip._abrir() is not None,
        "operador_ve_conteudo": settings.operador_ve_conteudo,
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
    for agente in db.scalars(select(Agente).where(Agente.revogado_em.is_(None), Agente.latitude.is_not(None))):
        situacao = situacao_agente(agente, agora)
        pontos.append({"tipo": "agente", "id": f"agente-{agente.id}", "latitude": agente.latitude,
                       "longitude": agente.longitude, "rotulo": agente.nome,
                       "detalhe": agente.ultimo_erro if situacao in ("erro", "alerta") else
                       ", ".join(x for x in (agente.cidade, agente.estado) if x),
                       "situacao": situacao, "empresa_nome": agente.empresa.nome, "quando": agente.visto_em})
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
    for o in db.scalars(
        select(Ocorrencia).where(Ocorrencia.criado_em >= agora - timedelta(hours=24), Ocorrencia.resolvida_em.is_(None),
                                 Ocorrencia.latitude.is_not(None)).order_by(Ocorrencia.id.desc()).limit(200)
    ):
        pontos.append({"tipo": "ocorrencia", "id": f"ocorrencia-{o.id}", "latitude": o.latitude, "longitude": o.longitude,
                       "rotulo": o.tipo, "detalhe": o.mensagem, "situacao": o.origem,
                       "empresa_nome": o.empresa.nome if o.empresa else None, "quando": o.criado_em})
    return pontos


def ips_publicos(db: Session) -> List[Dict[str, Any]]:
    agora = agora_utc()
    por_ip: Dict[str, Dict[str, Any]] = {}

    def entrada(ip: str, cidade: Optional[str], estado: Optional[str], pais: Optional[str]) -> Dict[str, Any]:
        return por_ip.setdefault(ip, {"ip": ip, "cidade": cidade, "estado": estado, "pais": pais, "empresas": set(),
                                      "pessoas_agora": set(), "pessoas_24h": set(), "agentes": 0, "visto_em": None})

    def visto(item: Dict[str, Any], quando: Optional[datetime]) -> None:
        if quando is not None and (item["visto_em"] is None or como_utc(quando) > como_utc(item["visto_em"])):
            item["visto_em"] = quando

    for p, empresa in db.execute(select(Presenca, Empresa.nome).outerjoin(Empresa, Empresa.id == Presenca.empresa_id)
                                 .where(Presenca.fim >= agora - timedelta(hours=24))):
        if not geoip.eh_publico(p.ip):
            continue
        item = entrada(p.ip, p.cidade, p.estado, p.pais)
        item["pessoas_24h"].add(p.usuario_id)
        if not p.encerrada and como_utc(p.fim) >= agora - AGORA:
            item["pessoas_agora"].add(p.usuario_id)
        if empresa:
            item["empresas"].add(empresa)
        visto(item, p.fim)
    for a in db.scalars(select(Agente).where(Agente.revogado_em.is_(None), Agente.visto_em >= agora - timedelta(hours=24))):
        if not geoip.eh_publico(a.ip):
            continue
        item = entrada(a.ip, a.cidade, a.estado, a.pais)
        item["agentes"] += 1
        item["empresas"].add(a.empresa.nome)
        visto(item, a.visto_em)
    saida = []
    for item in por_ip.values():
        saida.append({**item, "empresas": sorted(item["empresas"]), "pessoas_agora": len(item["pessoas_agora"]),
                      "pessoas_24h": len(item["pessoas_24h"])})
    return sorted(saida, key=lambda i: como_utc(i["visto_em"]), reverse=True)


def chamados_com_acesso_ativo(db: Session, ids: Iterable[int]) -> set:
    ids = list(ids)
    if not ids:
        return set()
    agora = agora_utc()
    return set(db.scalars(select(AcessoSuporte.chamado_id).where(
        AcessoSuporte.chamado_id.in_(ids), AcessoSuporte.autorizado_em.is_not(None), AcessoSuporte.encerrado_em.is_(None),
        AcessoSuporte.expira_em > agora)))


"""
Rastreador de bugs: o "agente" que fica do lado do usuário, invisível (está descrito nos termos de uso).

Ele só olha o CÓDIGO: quando algo quebra (erro 500 no servidor ou erro na tela do app), registra o tipo do erro,
a mensagem LIMPA e a pilha de chamadas. Nunca o que a pessoa digitou, nem dados dos projetos:
- mensagens passam por `limpar`: textos entre aspas, e-mails, números, códigos e endereços viram marcadores;
- a pilha do servidor guarda só arquivo, linha, função e a linha do NOSSO código (nada das variáveis);
- as rotas viram modelos (/projetos/:id), sem os números.

Ocorrências com a mesma assinatura (origem + tipo + funções do nosso código) formam um único bug.
"""

import hashlib
import re
import traceback
from datetime import timedelta
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import suporte
from app.models import Bug, Ocorrencia
from app.security import agora_utc, como_utc

RAIZ = Path(__file__).resolve().parent.parent
MAX_FRAMES = 30
# Mesma pessoa (IP) com o mesmo bug em menos de 10 min: só conta, não vira outra ocorrência.
JANELA_REPETICAO = timedelta(minutes=10)

_TROCAS = [
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "<email>"),
    (re.compile(r"https?://\S+"), "<url>"),
    (re.compile(r"'[^'\n]{0,500}'|\"[^\"\n]{0,500}\"|`[^`\n]{0,500}`|“[^”\n]{0,500}”"), "<texto>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<uuid>"),
    (re.compile(r"\b[0-9a-fA-F]{16,}\b"), "<hex>"),
    (re.compile(r"\d+([.,]\d+)*"), "<n>"),
]


def limpar(texto: Optional[str], maximo: int = 300) -> str:
    """Mensagem de erro sem conteúdo de gente: só a forma do erro."""
    resultado = " ".join((texto or "").split())
    for padrao, marcador in _TROCAS:
        resultado = padrao.sub(marcador, resultado)
    return resultado[:maximo]


def curto(texto: Optional[str], maximo: int) -> Optional[str]:
    """Versão e navegador ("1.0.0", "Chrome 140"): só letras, números e pontuação simples."""
    limpo = re.sub(r"[^\w .,()/+-]", "", texto or "").strip()[:maximo]
    return limpo or None


def rota_modelo(rota: Optional[str]) -> Optional[str]:
    """/projetos/12/tarefas/7?x=1 -> /projetos/:id/tarefas/:id"""
    if not rota:
        return None
    caminho = rota.split("?", 1)[0].split("#", 1)[0]
    return re.sub(r"/\d+(?=/|$)", "/:id", caminho)[:200]


def pilha_do_servidor(exc: BaseException) -> List[str]:
    """Do mais externo ao mais interno. Arquivos do projeto com a linha de código; bibliotecas, só o nome."""
    linhas: List[str] = []
    for quadro in traceback.extract_tb(exc.__traceback__)[-MAX_FRAMES:]:
        caminho = Path(quadro.filename)
        try:
            relativo = caminho.resolve().relative_to(RAIZ).as_posix()
        except ValueError:
            relativo = None
        if relativo and not relativo.startswith(".venv"):
            codigo = (quadro.line or "").strip()[:160]
            linhas.append(f"{relativo}:{quadro.lineno} em {quadro.name}" + (f": {codigo}" if codigo else ""))
        else:
            pacote = next((p for p in reversed(caminho.parts[:-1]) if p not in ("site-packages", "lib")), "")
            linhas.append(f"(biblioteca {pacote}/{caminho.name}) em {quadro.name}")
    return linhas


def limpar_pilha_do_app(quadros: Iterable[str]) -> List[str]:
    """Pilha que veio do navegador: só arquivo:linha:coluna e o nome da função (sem endereço do site)."""
    saida = []
    for quadro in list(quadros)[:MAX_FRAMES]:
        quadro = re.sub(r"https?://[^/\s]+", "", quadro or "")  # tira o domínio
        quadro = re.sub(r"\?[^:\s)]*", "", quadro)  # tira ?v=... dos arquivos
        quadro = " ".join(quadro.split())[:200]
        if quadro:
            saida.append(quadro)
    return saida


def _nosso(quadro: str) -> bool:
    return not quadro.startswith("(biblioteca") and "node_modules" not in quadro


_QUADRO = re.compile(r"^(?P<arquivo>[^\s()]+?):\d+(?::\d+)? em (?P<funcao>[^:]+)")


def _chave(quadro: str) -> str:
    """arquivo|função, sem números de linha e sem o hash do build (index-Ab12Cd.js -> index.js)."""
    achado = _QUADRO.match(quadro)
    if not achado:
        return re.sub(r":\d+", "", quadro)
    arquivo = re.sub(r"-[A-Za-z0-9_]{6,}(?=\.m?js$)", "", achado["arquivo"])
    return f"{arquivo}|{achado['funcao'].strip()}"


def assinatura(origem: str, tipo: str, pilha: Sequence[str]) -> str:
    """Mesmo erro no mesmo lugar do código = mesmo bug (sem números de linha: sobrevive a pequenas edições)."""
    nossos = [_chave(q) for q in pilha if _nosso(q)][-5:]
    base = "\n".join([origem, tipo, *(nossos or [_chave(q) for q in pilha[-3:]])])
    return hashlib.sha1(base.encode(), usedforsecurity=False).hexdigest()


def registrar(db: Session, *, origem: str, tipo: str, mensagem: str, pilha: Sequence[str], rota: Optional[str],
              ip: Optional[str], empresa_id: Optional[int] = None, usuario_id: Optional[int] = None,
              versao: Optional[str] = None, navegador: Optional[str] = None) -> Bug:
    """Cria (ou soma no) bug e registra a ocorrência, com a cidade aproximada pelo IP. Não confirma a transação."""
    tipo = limpar(tipo, 120) or "Erro"
    titulo = limpar(mensagem) or tipo
    pilha = list(pilha)[:MAX_FRAMES]
    marca = assinatura(origem, tipo, pilha)
    agora = agora_utc()
    bug = db.scalar(select(Bug).where(Bug.assinatura == marca))
    if bug is None:
        onde = next((q for q in reversed(pilha) if _nosso(q)), None)
        bug = Bug(assinatura=marca, origem=origem, tipo=tipo, titulo=f"{tipo}: {titulo}"[:300] if titulo != tipo else tipo,
                  onde=onde[:300] if onde else None, pilha=pilha, ocorrencias=0, primeira_vez=agora, ultima_vez=agora)
        db.add(bug)
        db.flush()
    elif bug.status == "resolvido":
        bug.status, bug.resolvido_em = "aberto", None  # voltou: reabre sozinho
    bug.ocorrencias += 1
    bug.ultima_vez, bug.ultima_versao = agora, (versao or bug.ultima_versao)
    recente = db.scalar(select(Ocorrencia.id).where(
        Ocorrencia.bug_id == bug.id, Ocorrencia.ip == ip, Ocorrencia.criado_em >= agora - JANELA_REPETICAO).limit(1))
    if recente is None:
        ocorrencia = suporte.registrar_ocorrencia(
            db, origem=origem, tipo=tipo, mensagem=bug.titulo, empresa_id=empresa_id, usuario_id=usuario_id,
            rota=rota_modelo(rota), ip=ip)
        ocorrencia.bug_id, ocorrencia.versao, ocorrencia.navegador = bug.id, versao, navegador
    return bug


def recente(bug: Bug, horas: int = 24) -> bool:
    return como_utc(bug.ultima_vez) >= agora_utc() - timedelta(hours=horas)

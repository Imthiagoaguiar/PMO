"""
Cópia do backup FORA do servidor, num armazenamento compatível com S3 (Cloudflare R2, AWS S3, Backblaze B2).

Um backup no mesmo disco do banco não protege contra o disco (ou o servidor inteiro) se perder. Depois de cada
backup, app/backup.py manda para lá:
- o .dump do banco (já cifrado com a CHAVE_MESTRA) em <prefixo>/banco/, mantendo os BACKUP_FORA_RETENCAO mais
  recentes;
- os anexos (cada um já cifrado com a chave da empresa) em <prefixo>/anexos/, só os que ainda não foram. Anexo
  nunca muda depois de gravado, então basta mandar os novos.

Nada sai em claro: quem pegar o bucket sem a CHAVE_MESTRA não lê nada.

O estado do último envio fica em BACKUP_DIR/.copia_fora.json: o vigia lê de lá e avisa se a cópia atrasou ou
falhou (não precisa das credenciais do bucket).

Assinatura AWS SigV4 feita aqui mesmo (httpx já é dependência; o boto3 inteiro seria muito para 4 operações):
https://docs.aws.amazon.com/AmazonS3/latest/API/sig-v4-header-based-auth.html
"""

import hashlib
import hmac
import json
import logging
import os
import time
# O XML lido é só a resposta do bucket configurado, por HTTPS (daí os nosec abaixo).
import xml.etree.ElementTree as ET  # nosec B405
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional
from urllib.parse import quote, urlsplit

import httpx

from app.config import settings

logger = logging.getLogger("pmo.backup")

ARQUIVO_ESTADO = ".copia_fora.json"
ARQUIVO_ANEXOS_ENVIADOS = ".copia_fora_anexos.txt"
HASH_VAZIO = hashlib.sha256(b"").hexdigest()
SEM_HASH = "UNSIGNED-PAYLOAD"  # o corpo do PUT não entra na assinatura (vai em streaming, por HTTPS)
NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
TENTATIVAS = 3


class FalhaCopiaFora(Exception):
    pass


def configurada() -> bool:
    return bool(settings.backup_fora_endpoint and settings.backup_fora_bucket and settings.backup_fora_chave_id
                and settings.backup_fora_chave_secreta)


# ---------------------------------------------------------------------------------------------------------------
# Assinatura SigV4
# ---------------------------------------------------------------------------------------------------------------

def _hmac(chave: bytes, texto: str) -> bytes:
    return hmac.new(chave, texto.encode(), hashlib.sha256).digest()


def _codificar(texto: str, barra: bool = False) -> str:
    return quote(texto, safe="-_.~/" if barra else "-_.~")


def assinar(metodo: str, url: str, cabecalhos: Dict[str, str], hash_corpo: str, chave_id: str, segredo: str,
            regiao: str, agora: datetime) -> Dict[str, str]:
    """
    Devolve os cabeçalhos a mandar (os recebidos + host, x-amz-date, x-amz-content-sha256 e Authorization).
    `url` já com a query; os cabeçalhos recebidos entram todos na assinatura.
    """
    partes = urlsplit(url)
    data_hora = agora.strftime("%Y%m%dT%H%M%SZ")
    data = agora.strftime("%Y%m%d")
    todos = {k.lower(): v.strip() for k, v in cabecalhos.items()}
    todos.update({"host": partes.netloc, "x-amz-date": data_hora, "x-amz-content-sha256": hash_corpo})
    assinados = ";".join(sorted(todos))
    pares = []
    for par in filter(None, partes.query.split("&")):
        chave, _, valor = par.partition("=")
        pares.append((_codificar(chave), _codificar(valor)))
    canonica = "\n".join([
        metodo,
        partes.path or "/",  # já vem codificado (montado com _codificar(..., barra=True))
        "&".join(f"{k}={v}" for k, v in sorted(pares)),
        "".join(f"{k}:{todos[k]}\n" for k in sorted(todos)),
        assinados,
        hash_corpo,
    ])
    escopo = f"{data}/{regiao}/s3/aws4_request"
    texto = "\n".join(["AWS4-HMAC-SHA256", data_hora, escopo, hashlib.sha256(canonica.encode()).hexdigest()])
    chave = _hmac(_hmac(_hmac(_hmac(f"AWS4{segredo}".encode(), data), regiao), "s3"), "aws4_request")
    assinatura = hmac.new(chave, texto.encode(), hashlib.sha256).hexdigest()
    saida = {k: v for k, v in cabecalhos.items()}
    saida.update({"x-amz-date": data_hora, "x-amz-content-sha256": hash_corpo,
                  "Authorization": f"AWS4-HMAC-SHA256 Credential={chave_id}/{escopo}, SignedHeaders={assinados}, "
                                   f"Signature={assinatura}"})
    return saida


# ---------------------------------------------------------------------------------------------------------------
# Operações no bucket
# ---------------------------------------------------------------------------------------------------------------

def _url(chave: str = "", query: str = "") -> str:
    url = f"{settings.backup_fora_endpoint}/{_codificar(settings.backup_fora_bucket)}"
    if chave:
        url += "/" + _codificar(chave, barra=True)
    return f"{url}?{query}" if query else url


def _pedir(metodo: str, url: str, *, corpo=None, cabecalhos: Optional[Dict[str, str]] = None,
           hash_corpo: str = HASH_VAZIO, aceitos=(200,), stream_para: Optional[Path] = None) -> httpx.Response:
    ultimo_erro = ""
    for tentativa in range(1, TENTATIVAS + 1):
        if corpo is not None and hasattr(corpo, "seek"):
            corpo.seek(0)
        assinados = assinar(metodo, url, cabecalhos or {}, hash_corpo, settings.backup_fora_chave_id,
                            settings.backup_fora_chave_secreta, settings.backup_fora_regiao,
                            datetime.now(timezone.utc))
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, read=300.0)) as cliente:
                with cliente.stream(metodo, url, content=corpo, headers=assinados) as resposta:
                    if resposta.status_code in aceitos:
                        if stream_para is not None:
                            with open(stream_para, "wb") as destino:
                                for pedaco in resposta.iter_bytes():
                                    destino.write(pedaco)
                        else:
                            resposta.read()
                        return resposta
                    resposta.read()
                    ultimo_erro = f"HTTP {resposta.status_code}: {_mensagem_de_erro(resposta.text)}"
                    if resposta.status_code < 500 and resposta.status_code != 429:
                        break  # credencial, bucket ou permissão errados: tentar de novo não resolve
        except httpx.HTTPError as exc:
            ultimo_erro = f"{type(exc).__name__}: {exc}"
        if tentativa < TENTATIVAS:
            time.sleep(2 ** tentativa)
    raise FalhaCopiaFora(f"{metodo} {urlsplit(url).path}: {ultimo_erro}")


def _mensagem_de_erro(xml: str) -> str:
    try:
        raiz = ET.fromstring(xml)  # nosec B314
    except ET.ParseError:
        return xml[:200]
    codigo = raiz.findtext("Code") or raiz.findtext(f"{NS}Code") or ""
    mensagem = raiz.findtext("Message") or raiz.findtext(f"{NS}Message") or ""
    return f"{codigo} {mensagem}".strip() or xml[:200]


def enviar_arquivo(arquivo: Path, chave: str) -> None:
    tamanho = arquivo.stat().st_size
    with open(arquivo, "rb") as corpo:
        _pedir("PUT", _url(chave), corpo=corpo, hash_corpo=SEM_HASH,
               cabecalhos={"content-length": str(tamanho), "content-type": "application/octet-stream"})


def listar(prefixo: str) -> List[Dict[str, object]]:
    """Objetos sob `prefixo` (chave, tamanho, data), em ordem de chave."""
    itens: List[Dict[str, object]] = []
    continuacao = None
    while True:
        query = f"list-type=2&prefix={_codificar(prefixo)}"
        if continuacao:
            query += f"&continuation-token={_codificar(continuacao)}"
        raiz = ET.fromstring(_pedir("GET", _url(query=query)).text)  # nosec B314
        for item in raiz.iter(f"{NS}Contents"):
            itens.append({"chave": item.findtext(f"{NS}Key"), "tamanho": int(item.findtext(f"{NS}Size") or 0),
                          "data": item.findtext(f"{NS}LastModified")})
        if raiz.findtext(f"{NS}IsTruncated") != "true":
            return sorted(itens, key=lambda i: str(i["chave"]))
        continuacao = raiz.findtext(f"{NS}NextContinuationToken")


def apagar(chave: str) -> None:
    _pedir("DELETE", _url(chave), aceitos=(200, 204))


def baixar(chave: str, destino: Path) -> None:
    parcial = destino.with_name(destino.name + ".parcial")
    try:
        _pedir("GET", _url(chave), stream_para=parcial)
        parcial.rename(destino)
    finally:
        parcial.unlink(missing_ok=True)


# ---------------------------------------------------------------------------------------------------------------
# O que o backup usa
# ---------------------------------------------------------------------------------------------------------------

def prefixo_banco() -> str:
    return f"{settings.backup_fora_prefixo}/banco/"


def prefixo_anexos() -> str:
    return f"{settings.backup_fora_prefixo}/anexos/"


def _anexos_locais(pasta_anexos: Path) -> Iterator[Path]:
    if pasta_anexos.is_dir():
        for arquivo in sorted(pasta_anexos.glob("*/*")):
            if arquivo.is_file() and not arquivo.name.endswith(".parcial"):
                yield arquivo


def enviar_anexos(pasta_backup: Path) -> int:
    """Manda os anexos do espelho local (BACKUP_DIR/anexos) que ainda não foram. Devolve quantos mandou."""
    registro = pasta_backup / ARQUIVO_ANEXOS_ENVIADOS
    enviados = set(registro.read_text().split()) if registro.exists() else set()
    novos = 0
    with open(registro, "a") as anotar:
        for arquivo in _anexos_locais(pasta_backup / "anexos"):
            chave = prefixo_anexos() + f"{arquivo.parent.name}/{arquivo.name}"
            if chave in enviados:
                continue
            enviar_arquivo(arquivo, chave)
            anotar.write(chave + "\n")
            anotar.flush()
            novos += 1
    return novos


def aplicar_retencao() -> List[str]:
    backups = [str(i["chave"]) for i in listar(prefixo_banco()) if str(i["chave"]).endswith(".dump")]
    removidos = backups[:-settings.backup_fora_retencao] if len(backups) > settings.backup_fora_retencao else []
    for chave in removidos:
        apagar(chave)
    return removidos


def enviar(backup: Path) -> Dict[str, object]:
    """Depois de um backup: manda o .dump e os anexos novos, aplica a retenção lá fora e grava o estado."""
    pasta = backup.parent
    inicio = time.perf_counter()
    try:
        enviar_arquivo(backup, prefixo_banco() + backup.name)
        anexos = enviar_anexos(pasta)
        removidos = aplicar_retencao()
    except Exception as exc:
        gravar_estado(pasta, ok=False, arquivo=backup.name, erro=str(exc)[:500])
        logger.error("Cópia do backup para fora do servidor falhou: %s", exc,
                     extra={"tipo": "backup_fora", "falhou": True, "arquivo": backup.name})
        raise FalhaCopiaFora(str(exc)) from exc
    resumo = {"arquivo": backup.name, "anexos_enviados": anexos, "removidos": removidos,
              "segundos": round(time.perf_counter() - inicio, 1)}
    gravar_estado(pasta, ok=True, **resumo)
    logger.info("Backup copiado para fora do servidor: %s (%d anexo(s) novo(s))", backup.name, anexos,
                extra={"tipo": "backup_fora", **resumo})
    return resumo


def gravar_estado(pasta: Path, ok: bool, **dados) -> None:
    caminho = pasta / ARQUIVO_ESTADO
    anterior = ler_estado(pasta) or {}
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    estado = {"ultima_tentativa": agora, "ok": ok, "ultimo_ok": agora if ok else anterior.get("ultimo_ok"), **dados}
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(estado, ensure_ascii=False))
    os.chmod(temporario, 0o600)
    temporario.replace(caminho)


def ler_estado(pasta: Path) -> Optional[Dict[str, object]]:
    try:
        return json.loads((pasta / ARQUIVO_ESTADO).read_text())
    except (OSError, ValueError):
        return None


def horas_desde_o_ultimo_ok(pasta: Path) -> Optional[float]:
    ultimo = (ler_estado(pasta) or {}).get("ultimo_ok")
    if not ultimo:
        return None
    try:
        quando = datetime.fromisoformat(str(ultimo))
    except ValueError:
        return None
    return round((datetime.now(timezone.utc) - quando).total_seconds() / 3600, 1)

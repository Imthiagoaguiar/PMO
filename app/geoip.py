"""
Localização aproximada (cidade) de um IP público, para o mapa da central de suporte.

Usa uma base OFFLINE no formato MaxMind DB (.mmdb), por padrão a DB-IP Lite (gratuita, licença CC BY 4.0:
"IP Geolocation by DB-IP", https://db-ip.com). Nenhum IP sai do servidor. Sem o arquivo (GEOIP_ARQUIVO),
tudo funciona, só sem localização. Em produção o serviço de backup baixa a base sozinho quando ela falta ou
passa de GEOIP_IDADE_MAXIMA_DIAS (sai uma versão por mês), e a API passa a usar a nova sem reiniciar.
À mão: `python -m app.cli baixar-geoip` (ou scripts/baixar-geoip.sh).

O leitor é próprio (o formato é aberto e simples) para não trazer mais uma dependência: só leitura,
com o arquivo mapeado em memória (o sistema operacional carrega só as páginas usadas).
"""

import functools
import gzip
import ipaddress
import logging
import mmap
import os
import struct
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from app.config import settings

logger = logging.getLogger(__name__)

_MARCA_METADADOS = b"\xab\xcd\xefMaxMind.com"


@dataclass(frozen=True)
class Local:
    cidade: Optional[str]
    estado: Optional[str]
    pais: Optional[str]  # ISO (BR, US...)
    latitude: float
    longitude: float


class BaseInvalida(Exception):
    pass


class LeitorMMDB:
    def __init__(self, caminho: Path) -> None:
        with open(caminho, "rb") as f:
            self._dados = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        inicio = self._dados.rfind(_MARCA_METADADOS, max(0, len(self._dados) - 128 * 1024))
        if inicio < 0:
            raise BaseInvalida("arquivo não é uma base MaxMind DB")
        self._inicio_dados = 0
        meta, _ = self._ler(inicio + len(_MARCA_METADADOS), base=0)
        self.metadados: Dict[str, Any] = meta
        self._nos = int(meta["node_count"])
        self._registro = int(meta["record_size"])
        if self._registro not in (24, 28, 32):
            raise BaseInvalida(f"tamanho de registro não suportado: {self._registro}")
        self._bytes_no = self._registro // 4
        self._inicio_dados = self._nos * self._bytes_no + 16
        self._versao_ip = int(meta["ip_version"])
        self._no_ipv4 = 0
        if self._versao_ip == 6:  # IPv4 fica em ::a.b.c.d (96 bits zero)
            no = 0
            for _ in range(96):
                if no >= self._nos:
                    break
                no = self._registro_do_no(no, 0)
            self._no_ipv4 = no

    def fechar(self) -> None:
        self._dados.close()

    # ---------- árvore de busca ----------

    def _registro_do_no(self, no: int, bit: int) -> int:
        d, base = self._dados, no * self._bytes_no
        if self._registro == 24:
            o = base + bit * 3
            return (d[o] << 16) | (d[o + 1] << 8) | d[o + 2]
        if self._registro == 28:
            meio = d[base + 3]
            if bit == 0:
                return ((meio & 0xF0) << 20) | (d[base] << 16) | (d[base + 1] << 8) | d[base + 2]
            return ((meio & 0x0F) << 24) | (d[base + 4] << 16) | (d[base + 5] << 8) | d[base + 6]
        return struct.unpack_from(">I", d, base + bit * 4)[0]

    def procurar(self, ip: str) -> Optional[Dict[str, Any]]:
        endereco = ipaddress.ip_address(ip)
        if endereco.version == 6 and self._versao_ip == 4:
            return None
        inteiro, bits = int(endereco), endereco.max_prefixlen
        no = self._no_ipv4 if endereco.version == 4 else 0
        for i in range(bits - 1, -1, -1):
            if no >= self._nos:
                break
            no = self._registro_do_no(no, (inteiro >> i) & 1)
        if no == self._nos:
            return None  # sem dados para este IP
        if no < self._nos:
            raise BaseInvalida("árvore de busca inválida")
        valor, _ = self._ler(self._inicio_dados + (no - self._nos - 16), base=self._inicio_dados)
        return valor

    # ---------- seção de dados ----------

    def _inteiro(self, posicao: int, tamanho: int) -> int:
        return int.from_bytes(self._dados[posicao:posicao + tamanho], "big")

    def _ler(self, posicao: int, base: int) -> Tuple[Any, int]:
        d = self._dados
        controle = d[posicao]
        posicao += 1
        tipo = controle >> 5
        if tipo == 1:  # ponteiro (relativo ao início da seção de dados)
            ss, vvv = (controle >> 3) & 0x3, controle & 0x7
            if ss == 0:
                alvo, posicao = (vvv << 8) | d[posicao], posicao + 1
            elif ss == 1:
                alvo, posicao = ((vvv << 16) | self._inteiro(posicao, 2)) + 2048, posicao + 2
            elif ss == 2:
                alvo, posicao = ((vvv << 24) | self._inteiro(posicao, 3)) + 526336, posicao + 3
            else:
                alvo, posicao = self._inteiro(posicao, 4), posicao + 4
            valor, _ = self._ler(base + alvo, base)
            return valor, posicao
        if tipo == 0:  # tipo estendido
            tipo, posicao = 7 + d[posicao], posicao + 1
        tamanho = controle & 0x1F
        if tamanho >= 29:
            extra = tamanho - 28
            tamanho = (29, 285, 65821)[extra - 1] + self._inteiro(posicao, extra)
            posicao += extra
        if tipo == 2:
            return d[posicao:posicao + tamanho].decode("utf-8"), posicao + tamanho
        if tipo == 3:
            return struct.unpack_from(">d", d, posicao)[0], posicao + 8
        if tipo == 4:
            return bytes(d[posicao:posicao + tamanho]), posicao + tamanho
        if tipo in (5, 6, 9, 10):
            return self._inteiro(posicao, tamanho), posicao + tamanho
        if tipo == 7:
            mapa = {}
            for _ in range(tamanho):
                chave, posicao = self._ler(posicao, base)
                mapa[chave], posicao = self._ler(posicao, base)
            return mapa, posicao
        if tipo == 8:
            valor = self._inteiro(posicao, tamanho)
            if tamanho == 4 and valor & 0x80000000:
                valor -= 1 << 32
            return valor, posicao + tamanho
        if tipo == 11:
            lista = []
            for _ in range(tamanho):
                item, posicao = self._ler(posicao, base)
                lista.append(item)
            return lista, posicao
        if tipo == 14:
            return bool(tamanho), posicao
        if tipo == 15:
            return struct.unpack_from(">f", d, posicao)[0], posicao + 4
        raise BaseInvalida(f"tipo de dado desconhecido: {tipo}")


_trava = threading.Lock()
_leitor: Optional[LeitorMMDB] = None
_tentou = False
_assinatura: Optional[Tuple[int, int]] = None  # (mtime_ns, tamanho) do arquivo aberto
_conferido_em = 0.0
_CONFERIR_A_CADA = 600.0  # segundos: de quanto em quanto tempo a API olha se a base foi trocada


def _assinatura_do(caminho: Optional[Path]) -> Optional[Tuple[int, int]]:
    try:
        info = caminho.stat() if caminho else None
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size) if info else None


def _abrir() -> Optional[LeitorMMDB]:
    """O leitor da base; reabre sozinho quando o arquivo é trocado (o backup baixa a versão nova todo mês)."""
    global _leitor, _tentou, _assinatura, _conferido_em
    agora = time.monotonic()
    if _tentou and agora - _conferido_em < _CONFERIR_A_CADA:
        return _leitor
    with _trava:
        if _tentou and agora - _conferido_em < _CONFERIR_A_CADA:
            return _leitor
        caminho = Path(settings.geoip_arquivo) if settings.geoip_arquivo else None
        assinatura = _assinatura_do(caminho)
        if not _tentou or assinatura != _assinatura:
            novo: Optional[LeitorMMDB] = None
            if caminho and assinatura:
                try:
                    novo = LeitorMMDB(caminho)
                except (BaseInvalida, OSError, KeyError, ValueError):
                    logger.warning("Base de localização por IP inválida: %s", caminho, exc_info=True)
            # O leitor antigo não é fechado aqui: outra thread pode estar lendo dele agora; o coletor de lixo fecha.
            _leitor, _assinatura = novo, assinatura
            if _tentou:  # troca de verdade: as cidades guardadas em cache vinham da base antiga
                localizar.cache_clear()
                logger.info("Base de localização por IP recarregada: %s", caminho)
        _tentou, _conferido_em = True, agora
    return _leitor


def recarregar() -> None:
    """Depois de trocar o arquivo (ou settings.geoip_arquivo nos testes)."""
    global _leitor, _tentou, _assinatura
    with _trava:
        if _leitor is not None:
            _leitor.fechar()
        _leitor, _tentou, _assinatura = None, False, None
    localizar.cache_clear()


# ---------- download da base (DB-IP Lite, uma versão por mês) ----------

_URL_DBIP = "https://download.db-ip.com/free/dbip-city-lite-{mes}.mmdb.gz"
_LIMITE_BAIXADO = 300 * 1024 * 1024     # o .gz tem ~60 MB
_LIMITE_DESCOMPACTADO = 600 * 1024 * 1024  # a base tem ~130 MB; trava contra arquivo malicioso/defeituoso


class FalhaGeoip(Exception):
    pass


def _meses(hoje: date) -> Tuple[str, str]:
    anterior = date(hoje.year - (hoje.month == 1), 12 if hoje.month == 1 else hoje.month - 1, 1)
    return hoje.strftime("%Y-%m"), anterior.strftime("%Y-%m")


def _copiar_limitado(origem, destino, limite: int) -> None:
    total = 0
    while bloco := origem.read(1024 * 1024):
        total += len(bloco)
        if total > limite:
            raise FalhaGeoip("arquivo maior que o esperado")
        destino.write(bloco)


def baixar_base(destino: Optional[Path] = None, hoje: Optional[date] = None) -> Path:
    """Baixa a base do mês (ou do mês anterior, se a do mês ainda não saiu), confere e troca sem deixar a API
    sem base no meio (gravação num temporário e troca atômica)."""
    destino = destino or (Path(settings.geoip_arquivo) if settings.geoip_arquivo else None)
    if not destino:
        raise FalhaGeoip("GEOIP_ARQUIVO vazio")
    destino.parent.mkdir(parents=True, exist_ok=True)
    erros = []
    for mes in _meses(hoje or date.today()):
        url = _URL_DBIP.format(mes=mes)
        fd, temporario = tempfile.mkstemp(prefix=".geoip-", suffix=".mmdb", dir=destino.parent)
        try:
            with os.fdopen(fd, "wb") as saida, tempfile.TemporaryFile() as compactado:
                pedido = urllib.request.Request(url, headers={"User-Agent": "metvo-geoip/1"})
                with urllib.request.urlopen(pedido, timeout=120) as resposta:  # nosec B310
                    _copiar_limitado(resposta, compactado, _LIMITE_BAIXADO)
                compactado.seek(0)
                with gzip.GzipFile(fileobj=compactado) as gz:
                    _copiar_limitado(gz, saida, _LIMITE_DESCOMPACTADO)
            leitor = LeitorMMDB(Path(temporario))  # confere antes de trocar
            try:
                leitor.procurar("8.8.8.8")
            finally:
                leitor.fechar()
            os.chmod(temporario, 0o644)
            os.replace(temporario, destino)
            logger.info("Base de localização por IP atualizada (%s): %s", mes, destino)
            return destino
        except (OSError, EOFError, FalhaGeoip, BaseInvalida, KeyError, ValueError) as exc:
            erros.append(f"{mes}: {exc}")
        finally:
            if os.path.exists(temporario):
                os.unlink(temporario)
    raise FalhaGeoip("não foi possível baixar a base (" + "; ".join(erros) + ")")


def atualizar_se_preciso(dias: Optional[int] = None) -> Optional[Path]:
    """Baixa a base se ela falta ou passou da idade máxima. Nunca levanta erro (o mapa é opcional)."""
    if not settings.geoip_arquivo or not settings.geoip_atualizar:
        return None
    caminho = Path(settings.geoip_arquivo)
    limite = (dias if dias is not None else settings.geoip_idade_maxima_dias) * 86400
    try:
        if caminho.is_file() and time.time() - caminho.stat().st_mtime < limite:
            return None
        return baixar_base(caminho)
    except (FalhaGeoip, OSError) as exc:
        logger.warning("Base de localização por IP não atualizada: %s", exc)
        return None


def _nome(item: Optional[Dict[str, Any]]) -> Optional[str]:
    nomes = (item or {}).get("names") or {}
    return nomes.get("pt-BR") or nomes.get("en") or next(iter(nomes.values()), None)


def eh_publico(ip: Optional[str]) -> bool:
    try:
        return bool(ip) and ipaddress.ip_address(ip).is_global
    except ValueError:
        return False


@functools.lru_cache(maxsize=20_000)
def localizar(ip: Optional[str]) -> Optional[Local]:
    """Cidade aproximada de um IP público. Rede interna, IP inválido ou fora da base: None."""
    if not eh_publico(ip):
        return None
    leitor = _abrir()
    if leitor is None:
        return None
    try:
        dado = leitor.procurar(ip)
    except (BaseInvalida, ValueError, IndexError, struct.error):
        logger.warning("Falha ao localizar um IP na base", exc_info=True)
        return None
    if not dado or "location" not in dado:
        return None
    local = dado["location"]
    estados = dado.get("subdivisions") or []
    return Local(
        cidade=_nome(dado.get("city")), estado=_nome(estados[0]) if estados else None,
        pais=(dado.get("country") or {}).get("iso_code"),
        latitude=float(local["latitude"]), longitude=float(local["longitude"]),
    )

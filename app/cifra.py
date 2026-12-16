"""
Cifra dos dados dos clientes: AES-256-GCM, com uma chave por empresa.

- A CHAVE_MESTRA (variável de ambiente, fora do banco e fora dos backups) gera, por HKDF, a chave de
  cada empresa. Quem tem só o banco, um dump ou a pasta de anexos não lê nenhum texto de projeto.
- Texto no banco: "c1.<empresa>.<nonce+cifrado em base64>". O número da empresa vai junto (e é
  autenticado), então decifrar nunca depende de contexto: só de ter a chave mestra.
- Arquivos (anexos, modelos de slides, planilhas na fila, backups): cifrados em pedaços de 1 MB, cada um
  autenticado com a sua posição e a marca de "último pedaço" (trocar a ordem ou cortar o fim é detectado).
- Busca por igualdade (nomes de pilares e fases únicos no projeto): índice cego, um HMAC do nome
  normalizado. O banco sabe que dois nomes são iguais, mas não sabe qual é o nome.

IMPORTANTE: sem a CHAVE_MESTRA os dados não voltam. Guarde uma cópia dela num cofre de senhas, longe do
servidor e dos backups.
"""

import base64
import binascii
import functools
import hashlib
import hmac
import io
import json
import os
import struct
from typing import IO, Any, Iterator, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import LargeBinary, Text
from sqlalchemy.types import TypeDecorator

from app.config import settings

# "OMPY" (nome antigo do produto) em MAGICO, no sal do HKDF e na chave de dev é proposital: esses bytes entram
# na cifra e no cabeçalho dos arquivos já gravados. Trocar por "KRONO" deixaria anexos, backups e campos cifrados
# ilegíveis. São identificadores técnicos, como os serviços com.pmo.*, e não aparecem para ninguém.
PREFIXO = "c1."
KID_PLATAFORMA = 0  # dado sem empresa (ou gravado fora do ORM): chave da plataforma
MAGICO = b"OMPYC1"
PEDACO = 1024 * 1024
_CABECALHO = struct.Struct(">6sI8s")  # mágico, empresa, nonce base
_PEDACO = struct.Struct(">BI")  # último?, tamanho do cifrado


class ErroDeCifra(ValueError):
    """Dado adulterado ou chave mestra errada."""


# ---------- Chaves ----------


def _hkdf(material: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"ompy-dados-v1", info=info).derive(material)


@functools.lru_cache(maxsize=1)
def _mestra() -> bytes:
    if settings.chave_mestra:
        try:
            chave = base64.urlsafe_b64decode(settings.chave_mestra.encode())
        except (binascii.Error, ValueError) as exc:
            raise ValueError("CHAVE_MESTRA inválida: use 32 bytes em base64 (veja o README).") from exc
        if len(chave) != 32:
            raise ValueError("CHAVE_MESTRA inválida: use 32 bytes em base64 (veja o README).")
        return chave
    # Só em dev (em produção a config exige CHAVE_MESTRA): derivada da SECRET_KEY.
    return _hkdf(settings.secret_key.encode(), b"ompy-chave-mestra-dev")


@functools.lru_cache(maxsize=4096)
def chave_da_empresa(empresa_id: int) -> bytes:
    return _hkdf(_mestra(), f"empresa:{int(empresa_id)}".encode())


@functools.lru_cache(maxsize=1)
def _chave_indice() -> bytes:
    return _hkdf(_mestra(), b"indice-cego")


def limpar_cache() -> None:
    """Depois de trocar settings.chave_mestra (testes)."""
    _mestra.cache_clear()
    chave_da_empresa.cache_clear()
    _chave_indice.cache_clear()


def gerar_chave_mestra() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def indice(texto: str) -> str:
    """Índice cego (64 caracteres hex) de um texto já normalizado."""
    return hmac.new(_chave_indice(), texto.encode(), hashlib.sha256).hexdigest()


# ---------- Textos ----------


class Cifrado(str):
    """Texto JÁ cifrado (marcado para não cifrar de novo ao gravar)."""


class BytesCifrados(bytes):
    """Bytes JÁ cifrados."""


def eh_cifrado(valor: Any) -> bool:
    return isinstance(valor, str) and valor.startswith(PREFIXO)


def cifrar_texto(texto: str, empresa_id: Optional[int]) -> Cifrado:
    kid = int(empresa_id or KID_PLATAFORMA)
    nonce = os.urandom(12)
    dados = AESGCM(chave_da_empresa(kid)).encrypt(nonce, texto.encode(), f"{PREFIXO}{kid}".encode())
    return Cifrado(f"{PREFIXO}{kid}.{base64.urlsafe_b64encode(nonce + dados).decode().rstrip('=')}")


def empresa_do_texto(valor: str) -> int:
    return int(valor.split(".", 2)[1])


def decifrar_texto(valor: str) -> str:
    try:
        _, kid_texto, corpo = valor.split(".", 2)
        kid = int(kid_texto)
        bruto = base64.urlsafe_b64decode(corpo + "=" * (-len(corpo) % 4))
        return AESGCM(chave_da_empresa(kid)).decrypt(bruto[:12], bruto[12:], f"{PREFIXO}{kid}".encode()).decode()
    except (ValueError, InvalidTag, binascii.Error) as exc:
        raise ErroDeCifra("Não foi possível decifrar um dado (CHAVE_MESTRA errada ou dado adulterado).") from exc


# ---------- Arquivos (em pedaços) ----------


def cifrar_fluxo(origem: IO[bytes], destino: IO[bytes], empresa_id: Optional[int]) -> int:
    """Cifra `origem` em `destino`. Devolve quantos bytes ORIGINAIS leu."""
    kid = int(empresa_id or KID_PLATAFORMA)
    base = os.urandom(8)
    cabecalho = _CABECALHO.pack(MAGICO, kid, base)
    destino.write(cabecalho)
    aes = AESGCM(chave_da_empresa(kid))
    total, contador = 0, 0
    atual = origem.read(PEDACO)
    while True:
        proximo = origem.read(PEDACO) if atual else b""
        ultimo = not proximo
        total += len(atual)
        aad = cabecalho + struct.pack(">IB", contador, ultimo)
        dados = aes.encrypt(base + struct.pack(">I", contador), atual, aad)
        destino.write(_PEDACO.pack(ultimo, len(dados)) + dados)
        if ultimo:
            return total
        atual, contador = proximo, contador + 1


def arquivo_cifrado(cabeca: bytes) -> bool:
    return cabeca[:len(MAGICO)] == MAGICO


def decifrar_fluxo(origem: IO[bytes]) -> Iterator[bytes]:
    """Devolve o conteúdo original em pedaços. Arquivo sem o cabeçalho (de antes da cifra) sai como está."""
    inicio = origem.read(_CABECALHO.size)
    if not arquivo_cifrado(inicio):
        if inicio:
            yield inicio
        while pedaco := origem.read(PEDACO):
            yield pedaco
        return
    if len(inicio) < _CABECALHO.size:
        raise ErroDeCifra("Arquivo cifrado incompleto.")
    _, kid, base = _CABECALHO.unpack(inicio)
    aes = AESGCM(chave_da_empresa(kid))
    contador = 0
    while True:
        topo = origem.read(_PEDACO.size)
        if len(topo) < _PEDACO.size:
            raise ErroDeCifra("Arquivo cifrado cortado no meio.")
        ultimo, tamanho = _PEDACO.unpack(topo)
        dados = origem.read(tamanho)
        if len(dados) < tamanho or tamanho > PEDACO + 16:
            raise ErroDeCifra("Arquivo cifrado cortado no meio.")
        try:
            claro = aes.decrypt(base + struct.pack(">I", contador), dados, inicio + struct.pack(">IB", contador, ultimo))
        except InvalidTag as exc:
            raise ErroDeCifra("Arquivo cifrado adulterado (ou CHAVE_MESTRA errada).") from exc
        if claro:
            yield claro
        if ultimo:
            if origem.read(1):
                raise ErroDeCifra("Dados a mais depois do fim do arquivo cifrado.")
            return
        contador += 1


def cifrar_bytes(dados: bytes, empresa_id: Optional[int]) -> BytesCifrados:
    saida = io.BytesIO()
    cifrar_fluxo(io.BytesIO(dados), saida, empresa_id)
    return BytesCifrados(saida.getvalue())


def decifrar_bytes(dados: bytes) -> bytes:
    return b"".join(decifrar_fluxo(io.BytesIO(dados)))


def ler_arquivo(caminho: Any) -> bytes:
    with open(caminho, "rb") as f:
        return b"".join(decifrar_fluxo(f))


def gravar_arquivo(caminho: Any, dados: bytes, empresa_id: Optional[int]) -> None:
    with open(caminho, "wb") as f:
        cifrar_fluxo(io.BytesIO(dados), f, empresa_id)


def cifrar_arquivo_no_lugar(caminho: Any, empresa_id: Optional[int]) -> bool:
    """Arquivo antigo (sem cifra) vira cifrado. Devolve False se já estava."""
    with open(caminho, "rb") as f:
        if arquivo_cifrado(f.read(len(MAGICO))):
            return False
    temporario = f"{caminho}.cifrando"
    with open(caminho, "rb") as origem, open(temporario, "wb") as destino:
        cifrar_fluxo(origem, destino, empresa_id)
    os.chmod(temporario, 0o600)
    os.replace(temporario, caminho)
    return True


# ---------- Tipos de coluna ----------


class TextoCifrado(TypeDecorator):
    """
    Texto cifrado no banco. O ORM grava com a chave da empresa (app/cifra_orm.py troca o valor por um
    `Cifrado` antes do INSERT/UPDATE); qualquer outro caminho (UPDATE em massa, Core) cai na chave da
    plataforma: texto puro nunca chega ao banco. Não dá para filtrar nem ordenar por estas colunas no SQL.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, Cifrado):
            return str(value)
        return str(cifrar_texto(str(value), KID_PLATAFORMA))

    def process_result_value(self, value: Any, dialect: Any) -> Optional[str]:
        if value is None:
            return None
        return decifrar_texto(value) if eh_cifrado(value) else value


class JsonCifrado(TypeDecorator):
    """JSON (dict/list) cifrado como texto."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, Cifrado):
            return str(value)
        return str(cifrar_texto(json_texto(value), KID_PLATAFORMA))

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        return json.loads(decifrar_texto(value) if eh_cifrado(value) else value)


class BinarioCifrado(TypeDecorator):
    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Optional[bytes]:
        if value is None:
            return None
        if isinstance(value, BytesCifrados):
            return bytes(value)
        return bytes(cifrar_bytes(bytes(value), KID_PLATAFORMA))

    def process_result_value(self, value: Any, dialect: Any) -> Optional[bytes]:
        if value is None:
            return None
        return decifrar_bytes(bytes(value))


def json_texto(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False, default=str, separators=(",", ":"))


def cifrar_valor(tipo: Any, valor: Any, empresa_id: Optional[int]) -> Any:
    """O valor que vai para o banco, já cifrado com a chave da empresa, conforme o tipo da coluna."""
    if isinstance(tipo, BinarioCifrado):
        return cifrar_bytes(bytes(valor), empresa_id)
    if isinstance(tipo, JsonCifrado):
        return cifrar_texto(json_texto(valor), empresa_id)
    return cifrar_texto(str(valor), empresa_id)

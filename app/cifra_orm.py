"""
Liga a cifra (app/cifra.py) ao ORM: cada texto de projeto é gravado com a chave da EMPRESA do projeto.

Antes do INSERT/UPDATE, o valor em claro do objeto é trocado pelo cifrado (só nas colunas que mudaram);
logo depois, o valor em claro volta para o objeto, então o código da aplicação só vê texto normal. Ao ler,
o tipo da coluna decifra (o número da empresa vai dentro do próprio dado).
"""

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import event, inspect, text
from sqlalchemy.orm import Session, object_session
from sqlalchemy.orm.attributes import set_committed_value

from app import cifra

_CHAVE_CACHE = "krono_empresa_de"
_CHAVE_TROCAS = "krono_trocas_pendentes"


def _consultar(conexao: Any, sessao: Optional[Session], sql: str, ident: Optional[int]) -> Optional[int]:
    if ident is None:
        return None
    cache: Dict[Tuple[str, int], Optional[int]] = sessao.info.setdefault(_CHAVE_CACHE, {}) if sessao else {}
    chave = (sql, int(ident))
    if chave not in cache:
        cache[chave] = conexao.execute(text(sql), {"i": int(ident)}).scalar()
    return cache[chave]


_EMPRESA_DO_PROJETO = "SELECT empresa_id FROM projetos WHERE id = :i"
_EMPRESA_DO_USUARIO = "SELECT empresa_id FROM usuarios WHERE id = :i"
_PROJETO_DA_FASE = "SELECT projeto_id FROM fases WHERE id = :i"
_EMPRESA_DO_CHAMADO = "SELECT empresa_id FROM chamados WHERE id = :i"


def empresa_de(conexao: Any, alvo: Any) -> Optional[int]:
    """A empresa dona do registro (pelo projeto; sem projeto, pela pessoa)."""
    sessao = object_session(alvo)
    if getattr(alvo, "empresa_id", None) is not None:  # projetos, chamados
        return alvo.empresa_id
    if getattr(alvo, "chamado_id", None) is not None:
        return _consultar(conexao, sessao, _EMPRESA_DO_CHAMADO, alvo.chamado_id)
    projeto_id = getattr(alvo, "projeto_id", None)
    if projeto_id is None and getattr(alvo, "fase_id", None) is not None:
        projeto_id = _consultar(conexao, sessao, _PROJETO_DA_FASE, alvo.fase_id)
    empresa = _consultar(conexao, sessao, _EMPRESA_DO_PROJETO, projeto_id)
    if empresa is None:
        empresa = _consultar(conexao, sessao, _EMPRESA_DO_USUARIO, getattr(alvo, "usuario_id", None))
    return empresa


def _colunas_cifradas(mapper: Any) -> List[Tuple[str, Any]]:
    return [
        (atributo.key, atributo.columns[0].type) for atributo in mapper.column_attrs
        if isinstance(atributo.columns[0].type, (cifra.TextoCifrado, cifra.JsonCifrado, cifra.BinarioCifrado))
    ]


def _antes(mapper: Any, conexao: Any, alvo: Any) -> None:
    estado = inspect(alvo)
    claros: Dict[str, Any] = {}
    empresa: Any = ...
    for chave, tipo in _colunas_cifradas(mapper):
        novos = estado.attrs[chave].history.added
        if not novos:
            continue
        valor = novos[0]
        if valor is None or isinstance(valor, (cifra.Cifrado, cifra.BytesCifrados)):
            continue
        if empresa is ...:
            empresa = empresa_de(conexao, alvo)
        # Direto no dicionário do objeto: sem disparar @validates (que recalcularia o índice com o texto cifrado).
        # O flush lê daqui o valor do INSERT/UPDATE.
        estado.dict[chave] = cifra.cifrar_valor(tipo, valor, empresa)
        claros[chave] = valor
    if claros:
        alvo.__dict__["_krono_claros"] = claros
        sessao = object_session(alvo)
        if sessao is not None:
            sessao.info.setdefault(_CHAVE_TROCAS, []).append(alvo)


def _restaurar(alvo: Any) -> None:
    claros = alvo.__dict__.pop("_krono_claros", None)
    for chave, valor in (claros or {}).items():
        set_committed_value(alvo, chave, valor)


def _depois(_mapper: Any, _conexao: Any, alvo: Any) -> None:
    _restaurar(alvo)


def registrar(Base: Any) -> None:
    """Liga os eventos em todas as classes do modelo que têm coluna cifrada."""
    for mapper in Base.registry.mappers:
        if _colunas_cifradas(mapper):
            for nome, funcao in (("before_insert", _antes), ("before_update", _antes),
                                 ("after_insert", _depois), ("after_update", _depois)):
                if not event.contains(mapper, nome, funcao):
                    event.listen(mapper, nome, funcao)

    @event.listens_for(Session, "after_flush_postexec")
    def _limpar(sessao: Session, _contexto: Any) -> None:
        sessao.info.pop(_CHAVE_TROCAS, None)

    @event.listens_for(Session, "after_soft_rollback")
    def _desfazer(sessao: Session, _transacao: Any) -> None:
        # Flush que falhou no meio: o objeto não fica com o texto cifrado na mão da aplicação.
        for alvo in sessao.info.pop(_CHAVE_TROCAS, []):
            claros = alvo.__dict__.pop("_krono_claros", None)
            for chave, valor in (claros or {}).items():
                alvo.__dict__[chave] = valor
        sessao.info.pop(_CHAVE_CACHE, None)

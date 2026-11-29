"""cifra dos dados dos clientes (chave por empresa)

Revision ID: c1f7a0d2e9b4
Revises: 6bd353ebf51d
Create Date: 2026-11-29 12:00:00

"""
from typing import Dict, List, Optional, Sequence, Tuple, Union

from alembic import op
import sqlalchemy as sa

from app import cifra
from app.texto import normalizar


# revision identifiers, used by Alembic.
revision: str = 'c1f7a0d2e9b4'
down_revision: Union[str, Sequence[str], None] = '6bd353ebf51d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Empresa dona de cada linha (pelo projeto; na auditoria e na importação, pela pessoa).
_POR_PROJETO = "LEFT JOIN projetos p ON p.id = t.projeto_id"
_EMPRESA: Dict[str, Tuple[str, str]] = {
    "projetos": ("", "t.empresa_id"),
    "fases": (_POR_PROJETO, "p.empresa_id"),
    "tarefas": ("LEFT JOIN fases f ON f.id = t.fase_id LEFT JOIN projetos p ON p.id = f.projeto_id", "p.empresa_id"),
    "pilares": (_POR_PROJETO, "p.empresa_id"),
    "marcos_linha_tempo": (_POR_PROJETO, "p.empresa_id"),
    "itens_orcamento": (_POR_PROJETO, "p.empresa_id"),
    "lancamentos_orcamento": (_POR_PROJETO, "p.empresa_id"),
    "anexos_tarefas": (_POR_PROJETO, "p.empresa_id"),
    "comentarios": (_POR_PROJETO, "p.empresa_id"),
    "auditoria": (_POR_PROJETO + " LEFT JOIN usuarios u ON u.id = t.usuario_id", "COALESCE(p.empresa_id, u.empresa_id)"),
    "importacoes": ("LEFT JOIN usuarios u ON u.id = t.usuario_id", "u.empresa_id"),
}

# (tabela, coluna, tipo antigo, nulável). Todas viram TEXT, exceto importacoes.conteudo (continua binário).
_TEXTOS: List[Tuple[str, str, sa.types.TypeEngine, bool]] = [
    ("projetos", "nome_projeto", sa.String(200), False),
    ("fases", "titulo", sa.String(50), False),
    ("tarefas", "descricao", sa.String(500), False),
    ("tarefas", "responsavel", sa.String(150), True),
    ("pilares", "nome", sa.String(60), False),
    ("pilares", "status_texto", sa.Text(), True),
    ("marcos_linha_tempo", "titulo", sa.String(80), False),
    ("marcos_linha_tempo", "descricao", sa.String(500), True),
    ("itens_orcamento", "descricao", sa.String(150), False),
    ("lancamentos_orcamento", "descricao", sa.String(200), False),
    ("lancamentos_orcamento", "documento", sa.String(60), True),
    ("lancamentos_orcamento", "justificativa", sa.Text(), True),
    ("anexos_tarefas", "tarefa_descricao", sa.String(500), False),
    ("anexos_tarefas", "nome_original", sa.String(255), False),
    ("comentarios", "texto", sa.Text(), False),
    ("auditoria", "detalhes", sa.JSON(), True),
    ("importacoes", "nome_projeto", sa.String(200), False),
    ("importacoes", "arquivo_nome", sa.String(255), False),
    ("importacoes", "erros", sa.JSON(), True),
]


def _tipos_para_texto() -> None:
    por_tabela: Dict[str, List[Tuple[str, sa.types.TypeEngine, bool]]] = {}
    for tabela, coluna, antigo, nulavel in _TEXTOS:
        por_tabela.setdefault(tabela, []).append((coluna, antigo, nulavel))
    for tabela, colunas in por_tabela.items():
        with op.batch_alter_table(tabela) as batch:
            for coluna, antigo, nulavel in colunas:
                extra = {"postgresql_using": f"{coluna}::text"} if isinstance(antigo, sa.JSON) else {}
                batch.alter_column(coluna, existing_type=antigo, type_=sa.Text(), existing_nullable=nulavel, **extra)
    for tabela, coluna in (("fases", "titulo_chave"), ("pilares", "nome_chave")):
        with op.batch_alter_table(tabela) as batch:
            batch.alter_column(coluna, existing_type=sa.String(50 if tabela == "fases" else 60), type_=sa.String(64),
                               existing_nullable=False)


def _linhas(tabela: str, colunas: List[str]) -> List[Tuple]:
    juncao, empresa = _EMPRESA[tabela]
    lista = ", ".join(f"t.{c}" for c in colunas)
    return list(op.get_bind().execute(sa.text(f"SELECT t.id, {empresa}, {lista} FROM {tabela} t {juncao}")))  # nosec B608 (nomes fixos)


def _atualizar(tabela: str, mudancas: List[Dict]) -> None:
    if not mudancas:
        return
    colunas = [c for c in mudancas[0] if c != "_id"]
    sets = ", ".join(f"{c} = :{c}" for c in colunas)
    op.get_bind().execute(sa.text(f"UPDATE {tabela} SET {sets} WHERE id = :_id"), mudancas)  # nosec B608 (nomes fixos)


def _colunas_por_tabela() -> Dict[str, List[str]]:
    resultado: Dict[str, List[str]] = {}
    for tabela, coluna, _, _ in _TEXTOS:
        resultado.setdefault(tabela, []).append(coluna)
    return resultado


def _cifrar_tudo() -> None:
    for tabela, colunas in _colunas_por_tabela().items():
        mudancas = []
        for linha in _linhas(tabela, colunas):
            ident, empresa, valores = linha[0], linha[1], linha[2:]
            novo = {"_id": ident}
            for coluna, valor in zip(colunas, valores):
                novo[coluna] = valor if valor is None or cifra.eh_cifrado(valor) else str(cifra.cifrar_texto(valor, empresa))
            mudancas.append(novo)
        _atualizar(tabela, mudancas)
    # Planilha ainda na fila (normalmente vazio: o arquivo é apagado ao terminar).
    mudancas = [{"_id": i, "conteudo": bytes(cifra.cifrar_bytes(bytes(c), e))}
                for i, e, c in _linhas("importacoes", ["conteudo"]) if c is not None and not cifra.arquivo_cifrado(bytes(c))]
    _atualizar("importacoes", mudancas)
    # Nomes únicos (pilar/fase no projeto): o nome normalizado vira índice cego.
    for tabela, coluna in (("fases", "titulo_chave"), ("pilares", "nome_chave")):
        linhas = op.get_bind().execute(sa.text(f"SELECT id, {coluna} FROM {tabela}"))  # nosec B608 (nomes fixos)
        _atualizar(tabela, [{"_id": i, coluna: cifra.indice(v)} for i, v in linhas if len(v) != 64 or not _hex(v)])


def _hex(texto: str) -> bool:
    return all(c in "0123456789abcdef" for c in texto)


def upgrade() -> None:
    """
    Textos dos projetos, comentários, auditoria e planilhas na fila passam a ser gravados cifrados com a chave
    da empresa (app/cifra.py). As colunas viram TEXT (o texto cifrado é maior que o original; os limites de
    tamanho continuam valendo na API). Os arquivos no disco são cifrados com: python -m app.cli cifrar-arquivos
    """
    _tipos_para_texto()
    _cifrar_tudo()


def _decifrar_tudo() -> None:
    for tabela, colunas in _colunas_por_tabela().items():
        mudancas = []
        for linha in _linhas(tabela, colunas):
            novo: Dict[str, Optional[str]] = {"_id": linha[0]}
            for coluna, valor in zip(colunas, linha[2:]):
                novo[coluna] = cifra.decifrar_texto(valor) if cifra.eh_cifrado(valor) else valor
            mudancas.append(novo)
        _atualizar(tabela, mudancas)
    mudancas = [{"_id": i, "conteudo": cifra.decifrar_bytes(bytes(c))}
                for i, _, c in _linhas("importacoes", ["conteudo"]) if c is not None]
    _atualizar("importacoes", mudancas)
    for tabela, coluna, origem, tamanho in (("fases", "titulo_chave", "titulo", 50), ("pilares", "nome_chave", "nome", 60)):
        linhas = op.get_bind().execute(sa.text(f"SELECT id, {origem} FROM {tabela}"))  # nosec B608 (nomes fixos)
        _atualizar(tabela, [{"_id": i, coluna: "".join(normalizar(v).split())[:tamanho]} for i, v in linhas])


def downgrade() -> None:
    _decifrar_tudo()
    for tabela, coluna, tamanho in (("fases", "titulo_chave", 50), ("pilares", "nome_chave", 60)):
        with op.batch_alter_table(tabela) as batch:
            batch.alter_column(coluna, existing_type=sa.String(64), type_=sa.String(tamanho), existing_nullable=False)
    por_tabela: Dict[str, List[Tuple[str, sa.types.TypeEngine, bool]]] = {}
    for tabela, coluna, antigo, nulavel in _TEXTOS:
        por_tabela.setdefault(tabela, []).append((coluna, antigo, nulavel))
    for tabela, colunas in por_tabela.items():
        with op.batch_alter_table(tabela) as batch:
            for coluna, antigo, nulavel in colunas:
                extra = {"postgresql_using": f"{coluna}::json"} if isinstance(antigo, sa.JSON) else {}
                batch.alter_column(coluna, existing_type=sa.Text(), type_=antigo, existing_nullable=nulavel, **extra)

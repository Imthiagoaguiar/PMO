"""
Exportação para Excel organizada em abas (11/12/2026): Resumo, Cronograma (reimportável), Fases, Responsáveis,
Dependências, Pilares, Marcos, Prazo final, Equipe, Comentários e as abas do orçamento.
"""

import io
from datetime import date, datetime, timezone

import openpyxl
import pytest

from app import tempo
from app.integracoes import feriados
from app.models import PapelUsuario
from tests.conftest import postar_importacao

GERENTE, MEMBRO = "gerente@empresa.com.br", "membro@empresa.com.br"


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    monkeypatch.setattr(feriados, "feriados_nacionais", lambda ano: frozenset())
    monkeypatch.setattr(tempo, "agora_utc", lambda: datetime(2026, 3, 20, 15, tzinfo=timezone.utc))  # hoje: sex 20/03/2026


@pytest.fixture
def livro(client, criar_usuario, login):
    criar_usuario(GERENTE, PapelUsuario.GERENTE)
    membro = criar_usuario(MEMBRO)
    h = login(GERENTE)
    p = client.post("/projetos/manual", json={"prazo_final": "2026-04-10", "nome_projeto": "ERP", "data_inicio": "2026-03-02"},
                    headers=h).json()
    base = f"/projetos/{p['id']}"
    client.post(f"{base}/membros", json={"usuario_id": membro.id, "papel": "editor"}, headers=h)
    fase = p["fases"][0]["id"]

    def tarefa(descricao, **dados):
        r = client.post(f"{base}/fases/{fase}/tarefas", json={"descricao": descricao, **dados}, headers=h)
        assert r.status_code == 201, r.text
        return r.json()

    tarefa("Kickoff", data_inicio="2026-03-02", data_fim="2026-03-06", percentual_conclusao=100, responsavel_id=membro.id)
    tarefa("Levantamento", data_inicio="2026-03-09", data_fim="2026-03-13", percentual_conclusao=40, responsavel="Fornecedor X")
    a = tarefa("Configurar o ERP", data_inicio="2026-03-16", data_fim="2026-04-15", percentual_conclusao=20)
    b = tarefa("Código Nest")
    assert client.post(f"{base}/dependencias", json={"predecessora_id": a["id"], "sucessora_id": b["id"],
                                                    "tipo": "inicio_apos_fim"}, headers=h).status_code == 201
    tarefa("Sem datas ainda")
    client.post(f"{base}/marcos", json={"titulo": "Go-live", "data": "2026-04-10"}, headers=h)
    r = client.put(f"{base}/prazo-final", json={"prazo_final": "2026-04-30", "motivo": "Atraso do fornecedor"}, headers=h)
    assert r.status_code == 200, r.text
    client.post(f"{base}/comentarios", json={"texto": "Reunião com a diretoria"}, headers=h)

    r = client.get(f"{base}/exportar", headers=h)
    assert r.status_code == 200
    return {"livro": openpyxl.load_workbook(io.BytesIO(r.content)), "bytes": r.content, "h": h}


def _linhas(livro, aba):
    return list(livro[aba].iter_rows(values_only=True))


def _tabela(livro, aba):
    cabecalho, *linhas = _linhas(livro, aba)
    return [dict(zip(cabecalho, linha)) for linha in linhas]


def test_abas_na_ordem_com_o_resumo_primeiro(livro):
    assert livro["livro"].sheetnames == [
        "Resumo", "Cronograma", "Fases", "Responsáveis", "Dependências", "Pilares", "Marcos", "Prazo final", "Equipe",
        "Comentários",
    ]


def test_cronograma_traz_situacao_atraso_e_dependencia(livro):
    tarefas = {t["Descrição"]: t for t in _tabela(livro["livro"], "Cronograma")}
    assert tarefas["Kickoff"]["Situação"] == "Concluída" and tarefas["Kickoff"]["Responsável"] == "membro"
    assert tarefas["Levantamento"]["Situação"] == "Atrasada" and tarefas["Levantamento"]["Dias de atraso"] == 7
    assert tarefas["Configurar o ERP"]["Situação"] == "Em andamento"
    assert tarefas["Configurar o ERP"]["Dias úteis"] == 23
    nest = tarefas["Código Nest"]
    assert nest["Situação"] == "Aguardando" and nest["Depende de"] == "Configurar o ERP"
    assert nest["Data Início"].date() == date(2026, 4, 16)  # o dia útil seguinte ao término da outra
    assert tarefas["Sem datas ainda"]["Situação"] == "Sem data"
    aba = livro["livro"]["Cronograma"]
    assert aba.freeze_panes == "A2" and aba.auto_filter.ref == "A1:L6"
    assert aba["A1"].font.b and aba["A1"].fill.fgColor.rgb.endswith("1F4B5D")


def test_resumo_fases_e_responsaveis(livro):
    resumo = {}
    for linha in _linhas(livro["livro"], "Resumo"):  # a 1ª ocorrência: "Prazo final" também está no índice das abas
        if linha and linha[0]:
            resumo.setdefault(linha[0].strip(), linha[1])
    assert resumo["Tarefas"] == 5 and resumo["Concluída"] == 1 and resumo["Atrasada"] == 1
    assert resumo["Aguardando"] == 1 and resumo["Sem data"] == 1 and resumo["Em andamento"] == 1
    assert resumo["Prazo final"].date() == date(2026, 4, 30)
    assert resumo["Avanço geral"] == pytest.approx(0.32)  # (100 + 40 + 20 + 0 + 0) / 5
    assert resumo["Status"] and resumo["Dono"] == "gerente"

    fase = _tabela(livro["livro"], "Fases")[0]
    assert (fase["Tarefas"], fase["Concluídas"], fase["Atrasadas"], fase["Aguardando"]) == (5, 1, 1, 1)

    pessoas = {p["Responsável"]: p for p in _tabela(livro["livro"], "Responsáveis")}
    assert pessoas["Fornecedor X"]["Atrasadas"] == 1 and pessoas["Fornecedor X"]["Dias de atraso (soma)"] == 7
    assert pessoas["membro"]["Concluídas"] == 1
    assert list(pessoas)[-1] == "(sem responsável)"


def test_dependencias_marcos_prazo_equipe_e_comentarios(livro):
    dep = _tabela(livro["livro"], "Dependências")[0]
    assert dep["Tarefa"] == "Código Nest" and dep["Depende de"] == "Configurar o ERP"
    assert dep["Situação"] == "Aguardando (a outra está em 20%)"
    assert _tabela(livro["livro"], "Marcos")[0]["Marco"] == "Go-live"
    prazo = _tabela(livro["livro"], "Prazo final")
    assert prazo[-1]["Motivo"] == "Atraso do fornecedor" and prazo[-1]["Diferença (dias)"] == 20
    equipe = _tabela(livro["livro"], "Equipe")
    assert [(e["Nome"], e["Papel"]) for e in equipe] == [("gerente", "Dono"), ("membro", "Editor")]
    assert _tabela(livro["livro"], "Comentários")[0]["Comentário"] == "Reunião com a diretoria"


def test_planilha_nova_continua_reimportavel(client, livro):
    r = postar_importacao(client, "/projetos/importar", data={"prazo_final": "2027-12-31", "nome_projeto": "Cópia"},
                          files={"arquivo": ("erp.xlsx", livro["bytes"])}, headers=livro["h"])
    assert r.status_code == 201, r.text
    assert r.json()["total_tarefas_importadas"] == 5

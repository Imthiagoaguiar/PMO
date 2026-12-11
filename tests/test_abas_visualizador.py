"""
Abas liberadas para visualizadores (28/11/2026): por padrão o visualizador vê só cronograma, pilares e linha do tempo;
o editor/dono/admin libera as outras partes. Vale na API (não só na tela) e nas exportações (Excel, PDF, PowerPoint).
"""

import io
from datetime import datetime, timezone

import openpyxl
import pytest
from pptx import Presentation
from pypdf import PdfReader

from app import tempo
from app.integracoes import feriados
from app.models import PapelUsuario

DONO, EDITORA, LEITOR, ADMIN = "dono@empresa.com.br", "editora@empresa.com.br", "leitor@empresa.com.br", "admin@empresa.com.br"
TODAS = ["pilares", "orcamento", "linha_do_tempo", "curva_s", "gargalos", "comentarios", "arquivos", "membros", "historico"]


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    monkeypatch.setattr(feriados, "feriados_nacionais", lambda ano: frozenset())
    monkeypatch.setattr(tempo, "agora_utc", lambda: datetime(2026, 3, 20, 15, tzinfo=timezone.utc))


@pytest.fixture
def c(client, criar_usuario, login):
    criar_usuario(DONO, PapelUsuario.GERENTE)
    editora, leitor = criar_usuario(EDITORA), criar_usuario(LEITOR)
    criar_usuario(ADMIN, PapelUsuario.ADMIN)
    h = {"dono": login(DONO), "editora": login(EDITORA), "leitor": login(LEITOR), "admin": login(ADMIN)}
    p = client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "ERP", "orcamento_aprovado": "500000.00",
                                              "data_inicio": "2026-03-02"}, headers=h["dono"]).json()
    base = f"/projetos/{p['id']}"
    client.post(f"{base}/membros", json={"usuario_id": editora.id, "papel": "editor"}, headers=h["dono"])
    client.post(f"{base}/membros", json={"usuario_id": leitor.id}, headers=h["dono"])
    fase = p["fases"][0]["id"]
    client.post(f"{base}/fases/{fase}/tarefas", json={"descricao": "Kickoff", "data_inicio": "2026-03-02",
                                                      "data_fim": "2026-03-31", "percentual_conclusao": 50}, headers=h["dono"])
    item = client.post(f"{base}/orcamento/itens", json={"descricao": "Licenças", "valor_orcado": "1000.00",
                                                         "pilar_id": p["pilares"][0]["id"]}, headers=h["dono"]).json()
    client.post(f"{base}/orcamento/lancamentos", json={"item_id": item["id"], "valor": "400.00", "data": "2026-03-10",
                                                       "descricao": "NF"}, headers=h["dono"])
    client.post(f"{base}/comentarios", json={"texto": "Reunião com a diretoria"}, headers=h["dono"])
    return {"h": h, "base": base, "id": p["id"]}


def _liberar(client, c, secoes, quem="dono"):
    return client.put(f"{c['base']}/abas-visualizador", json={"secoes": secoes}, headers=c["h"][quem])


ROTAS = {
    "orcamento": "/orcamento", "linha_do_tempo": "/marcos", "curva_s": "/curva-s", "gargalos": "/gargalos",
    "comentarios": "/comentarios", "arquivos": "/anexos", "membros": "/membros", "historico": "/historico",
    "pilares": "/pilares",
}


def test_padrao_cronograma_pilares_e_linha_do_tempo(client, c):
    leitor = c["h"]["leitor"]
    projeto = client.get(c["base"], headers=leitor).json()
    assert projeto["permissoes"]["secoes"] == ["pilares", "linha_do_tempo"]
    assert projeto["permissoes"]["comentar"] is False and projeto["orcamento_aprovado"] is None  # sem orçamento liberado
    assert client.get(f"{c['base']}/tarefas", headers=leitor).status_code == 200  # cronograma: sempre
    for secao, rota in ROTAS.items():
        esperado = 200 if secao in ("pilares", "linha_do_tempo") else 403
        r = client.get(c["base"] + rota, headers=leitor)
        assert r.status_code == esperado, (secao, r.text)
    r = client.get(f"{c['base']}/orcamento", headers=leitor)
    assert "não foi liberada para visualizadores" in r.json()["detail"]
    # Comentar também depende dos comentários liberados.
    assert client.post(f"{c['base']}/comentarios", json={"texto": "oi"}, headers=leitor).status_code == 403
    # Pilares sem o financeiro (o orçamento não foi liberado).
    pilar = client.get(f"{c['base']}/pilares", headers=leitor).json()[0]
    assert pilar["valor_orcado"] is None and pilar["valor_realizado"] is None and pilar["percentual_conclusao"] is not None
    # Na lista de projetos, o valor aprovado também não vai.
    lista = client.get("/projetos", headers=leitor).json()["itens"]
    assert lista[0]["orcamento_aprovado"] is None


@pytest.mark.parametrize("quem", ["dono", "editora", "admin"])
def test_quem_edita_ve_tudo_e_define_as_abas(client, c, quem):
    projeto = client.get(c["base"], headers=c["h"][quem]).json()
    assert projeto["permissoes"]["secoes"] == TODAS and projeto["abas_visualizador"] == ["pilares", "linha_do_tempo"]
    r = _liberar(client, c, ["orcamento", "comentarios", "orcamento"], quem)  # repetido não duplica
    assert r.status_code == 200 and r.json()["secoes"] == ["orcamento", "comentarios"]
    leitor = c["h"]["leitor"]
    assert client.get(c["base"], headers=leitor).json()["permissoes"]["secoes"] == ["orcamento", "comentarios"]
    assert client.get(f"{c['base']}/orcamento", headers=leitor).status_code == 200
    assert client.get(f"{c['base']}/pilares", headers=leitor).status_code == 403  # tirou os pilares
    assert client.post(f"{c['base']}/comentarios", json={"texto": "oi"}, headers=leitor).status_code == 201
    historico = client.get(f"{c['base']}/historico", headers=c["h"]["dono"]).json()["itens"]
    assert any(h["acao"] == "projeto.abas_visualizador" for h in historico)


def test_visualizador_nao_define_as_abas_e_nomes_invalidos(client, c):
    assert _liberar(client, c, TODAS, "leitor").status_code == 403
    assert _liberar(client, c, ["cronograma"]).status_code == 422  # o cronograma é sempre visível: não é opção
    assert _liberar(client, c, ["tudo"]).status_code == 422


def test_curva_s_sem_orcamento_so_tem_o_fisico(client, c):
    _liberar(client, c, ["curva_s"])
    curva = client.get(f"{c['base']}/curva-s", headers=c["h"]["leitor"]).json()
    assert curva["com_orcamento"] is False and curva["realizado_rs_hoje"] is None
    assert all(p["planejado_rs"] is None and p["realizado_rs"] is None for p in curva["pontos"])
    assert curva["planejado_hoje"] is not None
    assert client.get(f"{c['base']}/curva-s", headers=c["h"]["dono"]).json()["com_orcamento"] is True


def test_exportacoes_so_com_o_que_o_visualizador_pode_ver(client, c):
    leitor = c["h"]["leitor"]
    # Excel: o cronograma e o que sai dele, mais as partes liberadas (pilares e linha do tempo), sem o financeiro.
    livro = openpyxl.load_workbook(io.BytesIO(client.get(f"{c['base']}/exportar", headers=leitor).content))
    assert {"Resumo", "Cronograma", "Fases", "Responsáveis"} <= set(livro.sheetnames)
    assert not {"Equipe", "Comentários", "Resumo do orçamento", "Lançamentos"} & set(livro.sheetnames)
    if "Pilares" in livro.sheetnames:
        assert "Orçado" not in next(livro["Pilares"].iter_rows(values_only=True))
    assert "Orçamento aprovado" not in [linha[0] for linha in livro["Resumo"].iter_rows(values_only=True)]
    # PDF: sem orçamento, histórico e comentários.
    r = client.get(f"{c['base']}/relatorio", headers=leitor)
    texto = " ".join(pg.extract_text() for pg in PdfReader(io.BytesIO(r.content)).pages)
    assert "Pilares" in texto and "Linha do tempo" in texto
    assert "Orçado (itens)" not in texto and "Histórico recente" not in texto and "Comentários recentes" not in texto
    assert "Reunião com a diretoria" not in texto and "R$ 500.000,00" not in texto
    # PowerPoint: os slides das partes não liberadas saem; pedir só eles é recusado.
    prs = Presentation(io.BytesIO(client.get(f"{c['base']}/apresentacao", headers=leitor).content))
    titulos = {sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame}
    assert "Orçamento" not in titulos and "Gargalos" not in titulos and "Curva S: planejado x realizado" not in titulos
    r = client.post(f"{c['base']}/apresentacao", json={"slides": [{"tipo": "orcamento"}]}, headers=leitor)
    assert r.status_code == 422
    # O dono continua exportando tudo.
    livro = openpyxl.load_workbook(io.BytesIO(client.get(f"{c['base']}/exportar", headers=c["h"]["dono"]).content))
    assert {"Resumo do orçamento", "Equipe", "Comentários"} <= set(livro.sheetnames)

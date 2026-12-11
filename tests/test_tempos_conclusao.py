"""
Tempo de conclusão (04/12/2026): quantos dias úteis cada pessoa levou para concluir as tarefas, e a média dela.
Início real = 1ª vez que saiu de 0% (histórico); sem isso, o início planejado. Dono e admin veem todos; os
demais, só os próprios números.
"""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import update

from app import tempo, tempos
from app.database import SessionLocal
from app.integracoes import feriados
from app.models import Auditoria, PapelUsuario, Tarefa

GERENTE, EDITORA, LEITOR, ADMIN, FORA = ("gerente@empresa.com.br", "editora@empresa.com.br", "leitor@empresa.com.br",
                                         "admin@empresa.com.br", "fora@empresa.com.br")
HOJE = datetime(2026, 3, 20, 15, tzinfo=timezone.utc)
SEXTA_SANTA = date(2026, 4, 3)


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    monkeypatch.setattr(feriados, "feriados_nacionais", lambda ano: frozenset({SEXTA_SANTA}) if ano == 2026 else frozenset())
    monkeypatch.setattr(tempo, "agora_utc", lambda: HOJE)


@pytest.fixture
def c(client, criar_usuario, login):
    criar_usuario(GERENTE, PapelUsuario.GERENTE)
    editora, leitor = criar_usuario(EDITORA), criar_usuario(LEITOR)
    criar_usuario(ADMIN, PapelUsuario.ADMIN)
    criar_usuario(FORA, PapelUsuario.GERENTE)
    h = {"gerente": login(GERENTE), "editora": login(EDITORA), "leitor": login(LEITOR), "admin": login(ADMIN), "fora": login(FORA)}
    p = client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "ERP", "data_inicio": "2026-03-02"}, headers=h["gerente"]).json()
    client.post(f"/projetos/{p['id']}/membros", json={"usuario_id": editora.id, "papel": "editor"}, headers=h["gerente"])
    client.post(f"/projetos/{p['id']}/membros", json={"usuario_id": leitor.id}, headers=h["gerente"])
    fase = p["fases"][2]["id"]

    def tarefa(descricao, **dados):
        r = client.post(f"/projetos/{p['id']}/fases/{fase}/tarefas", json={"descricao": descricao, **dados}, headers=h["gerente"])
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return {"h": h, "id": p["id"], "tarefa": tarefa, "editora": editora.id}


def _em(dia: str) -> datetime:
    return datetime.fromisoformat(f"{dia}T15:00:00+00:00")  # meio-dia em Brasília


def _historico(projeto_id, tarefa_id, dia, antes, depois):
    with SessionLocal() as db:
        db.add(Auditoria(acao="tarefa.atualizada", entidade="tarefa", entidade_id=tarefa_id, projeto_id=projeto_id,
                         detalhes={"percentual_conclusao": [antes, depois]}, criado_em=_em(dia)))
        db.commit()


def _concluir(tarefa_id, dia):
    with SessionLocal() as db:
        db.execute(update(Tarefa).where(Tarefa.id == tarefa_id).values(
            percentual_conclusao=100, concluida_em=_em(dia) if dia else None))
        db.commit()


def _cenario(c):
    ed, pid = c["editora"], c["id"]
    # Começou seg 02/03 (saiu de 0%), concluiu sex 06/03: 5 dias úteis (planejado 5).
    a = c["tarefa"]("Levantamento", responsavel_id=ed, data_inicio="2026-03-02", data_fim="2026-03-06")
    _historico(pid, a, "2026-03-02", 0, 30)
    _historico(pid, a, "2026-03-06", 30, 100)
    _concluir(a, "2026-03-06")
    # Começou qua 04/03, concluiu ter 10/03: qua, qui, sex, seg, ter = 5 (planejado 3: 02 a 04/03).
    b = c["tarefa"]("Desenho", responsavel_id=ed, data_inicio="2026-03-02", data_fim="2026-03-04")
    _historico(pid, b, "2026-03-04", 0, 50)
    _concluir(b, "2026-03-10")
    # Pulou de 0% direto para 100%: começo real desconhecido -> usa o planejado (09 a 13/03 = 5 dias).
    d = c["tarefa"]("Testes", responsavel_id=ed, data_inicio="2026-03-09", data_fim="2026-03-13")
    _historico(pid, d, "2026-03-13", 0, 100)
    _concluir(d, "2026-03-13")
    # Fornecedor X (sem conta), já nasceu em andamento em 11/03 (vale a criação), concluiu 12/03: 2 dias.
    f = c["tarefa"]("Compra", responsavel="Fornecedor X", data_inicio="2026-03-11", data_fim="2026-03-11",
                    percentual_conclusao=40)
    with SessionLocal() as db:
        db.execute(update(Auditoria).where(Auditoria.acao == "tarefa.criada", Auditoria.entidade_id == f).values(criado_em=_em("2026-03-11")))
        db.commit()
    _historico(pid, f, "2026-03-12", 40, 100)
    _concluir(f, "2026-03-12")
    # Fora das contas: concluída sem data (importada pronta) e concluída sem início nenhum.
    _concluir(c["tarefa"]("Importada pronta", responsavel_id=ed, data_inicio="2026-03-02", data_fim="2026-03-03"), None)
    _concluir(c["tarefa"]("Sem datas", responsavel_id=ed), "2026-03-12")
    # Em aberto: não entra.
    c["tarefa"]("Em andamento", responsavel_id=ed, data_inicio="2026-03-16", data_fim="2026-03-20", percentual_conclusao=50)


def test_dias_uteis_sem_fim_de_semana_e_feriado():
    assert tempos.dias_uteis(date(2026, 3, 6), date(2026, 3, 9)) == 2  # sexta a segunda
    assert tempos.dias_uteis(date(2026, 3, 9), date(2026, 3, 9)) == 1  # no mesmo dia
    assert tempos.dias_uteis(date(2026, 3, 7), date(2026, 3, 8)) == 1  # só fim de semana: mínimo 1
    assert tempos.dias_uteis(date(2026, 3, 10), date(2026, 3, 9)) == 1  # datas invertidas
    assert tempos.dias_uteis(date(2026, 3, 30), date(2026, 4, 6)) == 5  # semana da Sexta-feira Santa
    assert tempos.dias_uteis(date(2026, 3, 2), date(2026, 3, 27)) == 20  # 4 semanas cheias


def test_tempo_de_cada_pessoa_e_do_projeto(client, c):
    _cenario(c)
    r = client.get(f"/projetos/{c['id']}/tempos", headers=c["h"]["gerente"])
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["so_os_meus"] is False and t["concluidas"] == 4
    assert t["sem_data_conclusao"] == 1 and t["sem_inicio"] == 1 and t["com_inicio_planejado"] == 1
    pessoas = {p["nome"]: p for p in t["pessoas"]}
    editora, fornecedor = pessoas["editora"], pessoas["Fornecedor X"]
    assert [p["nome"] for p in t["pessoas"]] == ["editora", "Fornecedor X"]  # quem concluiu mais primeiro

    por_tarefa = {x["descricao"]: x for x in editora["tarefas"]}
    assert por_tarefa["Levantamento"]["dias_uteis"] == 5 and por_tarefa["Levantamento"]["inicio_real"] is True
    assert por_tarefa["Desenho"]["inicio"] == "2026-03-04" and por_tarefa["Desenho"]["dias_uteis"] == 5
    assert por_tarefa["Desenho"]["planejado_dias_uteis"] == 3
    assert por_tarefa["Testes"]["inicio_real"] is False and por_tarefa["Testes"]["dias_uteis"] == 5
    assert editora["concluidas"] == 3 and editora["media_dias"] == 5.0 and editora["mediana_dias"] == 5.0
    assert editora["mais_rapida"] == 5 and editora["mais_lenta"] == 5
    assert editora["media_planejada"] == 4.3 and editora["variacao_planejado"] == 15  # 15 dias reais / 13 planejados
    assert editora["comparacao"] == "Leva em média 15% a mais que o planejado (projeto: +21%)."

    assert fornecedor["concluidas"] == 1 and fornecedor["tarefas"][0]["inicio"] == "2026-03-11"
    assert fornecedor["media_dias"] == 2.0 and fornecedor["variacao_planejado"] == 100  # planejado: 1 dia
    assert fornecedor["comparacao"] is None  # 1 tarefa só: não julga
    assert t["media_dias"] == 4.2 and t["mediana_dias"] == 5.0 and t["variacao_planejado"] == 21  # 17 / 14


def test_cada_um_ve_so_os_proprios_numeros(client, c):
    _cenario(c)
    editora = client.get(f"/projetos/{c['id']}/tempos", headers=c["h"]["editora"]).json()
    assert editora["so_os_meus"] is True and [p["nome"] for p in editora["pessoas"]] == ["editora"]
    assert editora["concluidas"] == 4  # as médias do projeto continuam (números agregados, sem nomes)
    leitor = client.get(f"/projetos/{c['id']}/tempos", headers=c["h"]["leitor"]).json()
    assert leitor["so_os_meus"] is True and leitor["pessoas"] == []
    assert client.get(f"/projetos/{c['id']}/tempos", headers=c["h"]["admin"]).json()["so_os_meus"] is False
    assert client.get(f"/projetos/{c['id']}/tempos", headers=c["h"]["fora"]).status_code == 404


def test_projeto_sem_concluidas(client, c):
    c["tarefa"]("Aberta", responsavel_id=c["editora"], data_inicio="2026-03-02", data_fim="2026-03-06")
    t = client.get(f"/projetos/{c['id']}/tempos", headers=c["h"]["gerente"]).json()
    assert t["concluidas"] == 0 and t["media_dias"] is None and t["variacao_planejado"] is None and t["pessoas"] == []


def test_reaberta_e_concluida_de_novo_conta_desde_o_primeiro_inicio(client, c):
    pid = c["id"]
    x = c["tarefa"]("Ajuste", responsavel_id=c["editora"], data_inicio="2026-03-02", data_fim="2026-03-03")
    for dia, antes, depois in [("2026-03-02", 0, 20), ("2026-03-03", 20, 100), ("2026-03-05", 100, 60), ("2026-03-06", 60, 100)]:
        _historico(pid, x, dia, antes, depois)
    _concluir(x, "2026-03-06")
    tarefa = client.get(f"/projetos/{pid}/tempos", headers=c["h"]["gerente"]).json()["pessoas"][0]["tarefas"][0]
    assert tarefa["inicio"] == "2026-03-02" and tarefa["concluida"] == "2026-03-06" and tarefa["dias_uteis"] == 5

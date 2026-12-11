"""
Prazo final do projeto (10/12/2026): obrigatório ao criar; muda durante o projeto, mas só pelo PMO que o criou
(o admin só na fase de testes) e sempre com motivo. Cada mudança fica registrada (quem, quando, de quanto para
quanto e por quê) e aparece na linha do tempo; nada é apagado.
"""

import pytest
from sqlalchemy import delete, text, update

from app.config import settings
from app.database import SessionLocal, engine
from app.models import AlteracaoPrazo, PapelUsuario, Projeto, Usuario

ADMIN, DONO, EDITOR, LEITOR, OUTRO_PMO, FORA = (
    "admin@empresa.com.br", "dono@empresa.com.br", "editor@empresa.com.br", "leitor@empresa.com.br",
    "outro.pmo@empresa.com.br", "fora@empresa.com.br",
)


@pytest.fixture
def cenario(client, criar_usuario, login):
    u = {
        "admin": criar_usuario(ADMIN, PapelUsuario.ADMIN),
        "dono": criar_usuario(DONO, PapelUsuario.GERENTE),
        "editor": criar_usuario(EDITOR),
        "leitor": criar_usuario(LEITOR),
        "outro_pmo": criar_usuario(OUTRO_PMO, PapelUsuario.GERENTE),
        "fora": criar_usuario(FORA, PapelUsuario.GERENTE),
    }
    h = {k: login(e) for k, e in (("admin", ADMIN), ("dono", DONO), ("editor", EDITOR), ("leitor", LEITOR),
                                  ("outro_pmo", OUTRO_PMO), ("fora", FORA))}
    p = client.post("/projetos/manual", json={
        "nome_projeto": "ERP", "data_inicio": "2026-03-02", "prazo_final": "2026-06-30",
        "fases": [{"fase": "Execução", "tarefas": [{"descricao": "Migrar", "duracao_dias_uteis": 10}]}],
    }, headers=h["dono"])
    assert p.status_code == 201, p.text
    p = p.json()
    url_membros = f"/projetos/{p['id']}/membros"
    client.post(url_membros, json={"usuario_id": u["editor"].id, "papel": "editor"}, headers=h["dono"])
    client.post(url_membros, json={"usuario_id": u["outro_pmo"].id, "papel": "editor"}, headers=h["dono"])
    client.post(url_membros, json={"usuario_id": u["leitor"].id}, headers=h["dono"])  # visualizador
    return p, u, h


def _prazo(client, p, h, quem="dono"):
    return client.get(f"/projetos/{p['id']}/prazo-final", headers=h[quem])


def _mudar(client, p, h, quem="dono", **corpo):
    return client.put(f"/projetos/{p['id']}/prazo-final", json=corpo, headers=h[quem])


# ---------- Criação ----------


def test_prazo_final_e_obrigatorio_ao_criar(client, criar_usuario, login):
    criar_usuario(DONO, PapelUsuario.GERENTE)
    h = login(DONO)
    sem = client.post("/projetos/manual", json={"nome_projeto": "ERP"}, headers=h)
    assert sem.status_code == 422 and "prazo_final" in sem.text
    vazio = client.post("/projetos/manual", json={"nome_projeto": "ERP", "prazo_final": ""}, headers=h)
    assert vazio.status_code == 422
    antes = client.post("/projetos/manual", json={"nome_projeto": "ERP", "data_inicio": "2026-03-02",
                                                  "prazo_final": "2026-03-01"}, headers=h)
    assert antes.status_code == 422 and "antes da data de início" in antes.text
    # No mesmo dia do início vale (projeto de um dia).
    assert client.post("/projetos/manual", json={"nome_projeto": "ERP", "data_inicio": "2026-03-02",
                                                 "prazo_final": "2026-03-02"}, headers=h).status_code == 201


def test_criacao_registra_o_prazo_original(client, cenario):
    p, _, h = cenario
    assert p["prazo_final"] == "2026-06-30"
    prazo = _prazo(client, p, h).json()
    assert prazo["prazo_final"] == prazo["prazo_original"] == "2026-06-30"
    assert prazo["fim_do_cronograma"] == "2026-03-13"  # 10 dias úteis a partir de 02/03
    assert prazo["dias_alem_do_prazo"] is None
    [inicial] = prazo["alteracoes"]
    assert inicial["prazo_anterior"] is None and inicial["prazo_novo"] == "2026-06-30"
    assert inicial["dias"] is None and inicial["motivo"] is None and inicial["alterado_por"]
    # Também na lista de projetos.
    lista = client.get("/projetos", headers=h["dono"]).json()
    itens = lista["itens"] if isinstance(lista, dict) else lista
    assert next(i for i in itens if i["id"] == p["id"])["prazo_final"] == "2026-06-30"


def test_importacao_exige_e_grava_o_prazo(client, criar_usuario, login):
    from tests.conftest import postar_importacao

    criar_usuario(DONO, PapelUsuario.GERENTE)
    h = login(DONO)
    csv = "Fase,Tarefa,Início,Fim\nExecução,Migrar,02/03/2026,06/03/2026\n".encode()
    sem = client.post("/projetos/importar", data={"nome_projeto": "Importado"},
                      files={"arquivo": ("plano.csv", csv)}, headers=h)
    assert sem.status_code == 422
    r = postar_importacao(client, "/projetos/importar", data={"nome_projeto": "Importado", "prazo_final": "2026-12-18"},
                          files={"arquivo": ("plano.csv", csv)}, headers=h)
    assert r.status_code == 201, r.text
    projeto = r.json()["projeto"]
    assert projeto["prazo_final"] == "2026-12-18"
    assert [a["prazo_novo"] for a in client.get(f"/projetos/{projeto['id']}/prazo-final", headers=h).json()["alteracoes"]] \
        == ["2026-12-18"]


# ---------- Mudança ----------


def test_mudar_exige_motivo_e_fica_registrado(client, cenario):
    p, _, h = cenario
    sem_motivo = _mudar(client, p, h, prazo_final="2026-07-31")
    assert sem_motivo.status_code == 422 and sem_motivo.json()["detail"] == "Diga o motivo da mudança do prazo final."
    so_espacos = _mudar(client, p, h, prazo_final="2026-07-31", motivo="   ")
    assert so_espacos.status_code == 422
    igual = _mudar(client, p, h, prazo_final="2026-06-30", motivo="nada")
    assert igual.status_code == 422 and igual.json()["detail"] == "O prazo final já é esta data."
    antes_do_inicio = _mudar(client, p, h, prazo_final="2026-02-27", motivo="erro")
    assert antes_do_inicio.status_code == 422

    r = _mudar(client, p, h, prazo_final="2026-07-31", motivo="  Fornecedor   atrasou a entrega ")
    assert r.status_code == 200, r.text
    r = _mudar(client, p, h, prazo_final="2026-07-15", motivo="Escopo reduzido")
    assert r.status_code == 200, r.text
    prazo = r.json()
    assert prazo["prazo_final"] == "2026-07-15" and prazo["prazo_original"] == "2026-06-30"
    assert [(a["prazo_anterior"], a["prazo_novo"], a["dias"], a["motivo"]) for a in prazo["alteracoes"]] == [
        (None, "2026-06-30", None, None),
        ("2026-06-30", "2026-07-31", 31, "Fornecedor atrasou a entrega"),
        ("2026-07-31", "2026-07-15", -16, "Escopo reduzido"),
    ]
    assert client.get(f"/projetos/{p['id']}", headers=h["dono"]).json()["prazo_final"] == "2026-07-15"

    historico = client.get(f"/projetos/{p['id']}/historico?limite=100", headers=h["dono"]).json()["itens"]
    mudancas = [e["detalhes"] for e in historico if e["acao"] == "projeto.prazo_mudado"]
    assert {"prazo_final": ["2026-07-31", "2026-07-15"], "motivo": "Escopo reduzido"} in mudancas
    assert len(mudancas) == 2


def test_motivo_fica_cifrado_no_banco(client, cenario):
    p, _, h = cenario
    assert _mudar(client, p, h, prazo_final="2026-08-31", motivo="Fusão com a Acme atrasou").status_code == 200
    with engine.connect() as c:
        motivos = [m for (m,) in c.execute(text("SELECT motivo FROM alteracoes_prazo WHERE motivo IS NOT NULL"))]
        auditoria = " ".join(str(d) for (d,) in c.execute(text("SELECT detalhes FROM auditoria")))
    assert motivos and all(m.startswith("c1.") for m in motivos)
    assert "Acme" not in " ".join(motivos) and "Acme" not in auditoria
    assert _prazo(client, p, h).json()["alteracoes"][-1]["motivo"] == "Fusão com a Acme atrasou"


def test_so_o_pmo_que_criou_muda_o_prazo(client, cenario, monkeypatch):
    p, u, h = cenario
    for quem in ("editor", "leitor", "outro_pmo"):
        r = _mudar(client, p, h, quem, prazo_final="2026-09-30", motivo="tentativa")
        assert r.status_code == 403 and r.json()["detail"] == "Só o PMO que criou o projeto pode mudar o prazo final.", quem
        assert client.get(f"/projetos/{p['id']}", headers=h[quem]).json()["permissoes"]["prazo"] is False, quem
    assert _mudar(client, p, h, "fora", prazo_final="2026-09-30", motivo="x").status_code == 404

    # Admin: só na fase de testes (OPERADOR_VE_CONTEUDO).
    monkeypatch.setattr(settings, "operador_ve_conteudo", False)
    assert _mudar(client, p, h, "admin", prazo_final="2026-09-30", motivo="x").status_code in (403, 404)
    monkeypatch.undo()
    assert _mudar(client, p, h, "admin", prazo_final="2026-09-30", motivo="teste do admin").status_code == 200

    # O TI/RH tirou o cargo PMO do dono: ele deixa de poder mudar o prazo.
    with SessionLocal() as db:
        db.execute(update(Usuario).where(Usuario.id == u["dono"].id).values(papel=PapelUsuario.MEMBRO))
        db.commit()
    assert _mudar(client, p, h, prazo_final="2026-10-30", motivo="x").status_code == 403
    assert _prazo(client, p, h).json()["prazo_final"] == "2026-09-30"


def test_projeto_encerrado_e_versao_desatualizada(client, cenario):
    p, _, h = cenario
    versao = client.get(f"/projetos/{p['id']}", headers=h["dono"]).json()["versao"]
    assert _mudar(client, p, h, prazo_final="2026-07-31", motivo="a", versao=versao).status_code == 200
    velha = _mudar(client, p, h, prazo_final="2026-08-31", motivo="b", versao=versao)
    assert velha.status_code == 409

    novo = client.get(f"/projetos/{p['id']}", headers=h["dono"]).json()["versao"]
    assert client.patch(f"/projetos/{p['id']}", json={"status": "Cancelado", "versao": novo},
                        headers=h["dono"]).status_code == 200
    encerrado = _mudar(client, p, h, prazo_final="2026-08-31", motivo="c")
    assert encerrado.status_code == 409 and "reabra" in encerrado.json()["detail"]


def test_inicio_nao_passa_do_prazo(client, cenario):
    p, _, h = cenario
    r = client.patch(f"/projetos/{p['id']}", json={"data_inicio": "2026-07-01"}, headers=h["dono"])
    assert r.status_code == 422 and r.json()["detail"] == "A data de início não pode ser depois do prazo final do projeto."
    assert client.patch(f"/projetos/{p['id']}", json={"data_inicio": "2026-06-30"}, headers=h["dono"]).status_code == 200


def test_cronograma_alem_do_prazo_e_avisado(client, cenario):
    p, _, h = cenario
    assert _mudar(client, p, h, prazo_final="2026-03-10", motivo="Diretoria antecipou").status_code == 200
    prazo = _prazo(client, p, h).json()
    assert prazo["fim_do_cronograma"] == "2026-03-13" and prazo["dias_alem_do_prazo"] == 3


def test_projeto_antigo_sem_prazo_define_o_primeiro_sem_motivo(client, cenario):
    p, _, h = cenario
    with SessionLocal() as db:  # como ficam os projetos criados antes do prazo final existir
        db.execute(delete(AlteracaoPrazo).where(AlteracaoPrazo.projeto_id == p["id"]))
        db.execute(update(Projeto).where(Projeto.id == p["id"]).values(prazo_final=None))
        db.commit()
    prazo = _prazo(client, p, h).json()
    assert prazo["prazo_final"] is None and prazo["prazo_original"] is None and prazo["alteracoes"] == []
    assert client.get(f"/projetos/{p['id']}", headers=h["dono"]).json()["prazo_final"] is None
    # Sem prazo, o início muda livremente.
    assert client.patch(f"/projetos/{p['id']}", json={"data_inicio": "2026-03-09"}, headers=h["dono"]).status_code == 200

    r = _mudar(client, p, h, prazo_final="2026-12-18")
    assert r.status_code == 200, r.text
    assert r.json()["prazo_original"] == "2026-12-18"
    historico = client.get(f"/projetos/{p['id']}/historico?limite=100", headers=h["dono"]).json()["itens"]
    assert any(e["acao"] == "projeto.prazo_definido" for e in historico)
    # A partir daí, mudar exige motivo.
    assert _mudar(client, p, h, prazo_final="2026-12-30").status_code == 422


def test_visualizador_ve_o_prazo_so_com_a_linha_do_tempo_liberada(client, cenario):
    p, _, h = cenario
    assert _prazo(client, p, h, "leitor").status_code == 200  # a linha do tempo é liberada por padrão
    assert client.put(f"/projetos/{p['id']}/abas-visualizador", json={"secoes": ["pilares"]},
                      headers=h["dono"]).status_code == 200
    assert _prazo(client, p, h, "leitor").status_code == 403
    assert _prazo(client, p, h, "editor").status_code == 200
    assert _prazo(client, p, h, "fora").status_code == 404

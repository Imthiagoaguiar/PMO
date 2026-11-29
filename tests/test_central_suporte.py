"""
Central de suporte (29/11/2026): agentes de monitoramento por computador, chamados (app e SAC), acesso de suporte
SÓ com autorização de quem edita o projeto (só leitura, com prazo), mapa por IP e indicadores do operador.
"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from app import geoip
from app.config import settings
from app.database import SessionLocal, engine
from app.main import app
from app.models import AcessoSuporte, Empresa, Ocorrencia, PapelUsuario, Presenca
from app.security import agora_utc

IP_SP, IP_FORTALEZA = "177.71.207.1", "200.147.67.142"
LOCAIS = {
    IP_SP: geoip.Local("São Paulo", "São Paulo", "BR", -23.55, -46.63),
    IP_FORTALEZA: geoip.Local("Fortaleza", "Ceará", "BR", -3.73, -38.52),
}


@pytest.fixture(autouse=True)
def ips_falsos(monkeypatch):
    """O TestClient não tem IP público: cada teste escolhe de onde vem (sem precisar da base de 127 MB)."""
    origem = {"ip": IP_SP}
    monkeypatch.setattr(geoip, "localizar", lambda ip: LOCAIS.get(ip))
    monkeypatch.setattr(geoip, "eh_publico", lambda ip: ip in LOCAIS)
    monkeypatch.setattr(geoip, "_abrir", lambda: object())
    for modulo in ("app.deps", "app.routers.agentes", "app.routers.suporte"):
        monkeypatch.setattr(f"{modulo}.ip_de", lambda request: origem["ip"])
    return origem


@pytest.fixture
def cenario(client, criar_usuario, login):
    with SessionLocal() as db:
        outra = Empresa(nome="Outra SA", cnpj=None, dominios=["outra.com.br"])
        db.add(outra)
        db.commit()
        outra_id = outra.id
    criar_usuario("operador@ompy.com.br", PapelUsuario.ADMIN)
    criar_usuario("pmo@empresa.com.br", PapelUsuario.GERENTE)
    criar_usuario("leitor@empresa.com.br")
    criar_usuario("colega@empresa.com.br")
    criar_usuario("ti@empresa.com.br", PapelUsuario.ACESSOS)
    criar_usuario("ti@outra.com.br", PapelUsuario.ACESSOS, empresa_id=outra_id)
    h = {nome: login(email) for nome, email in {
        "op": "operador@ompy.com.br", "pmo": "pmo@empresa.com.br", "leitor": "leitor@empresa.com.br",
        "colega": "colega@empresa.com.br", "ti": "ti@empresa.com.br", "ti_outra": "ti@outra.com.br"}.items()}
    for cabecalho in h.values():  # o app chama /auth/me logo depois de entrar: é aí que a pessoa fica "online"
        assert client.get("/auth/me", headers=cabecalho).status_code == 200
    projeto = client.post("/projetos/manual", json={"nome_projeto": "Projeto Sigiloso"}, headers=h["pmo"]).json()
    leitor_id = client.get("/auth/me", headers=h["leitor"]).json()["id"]
    assert client.post(f"/projetos/{projeto['id']}/membros", json={"usuario_id": leitor_id, "papel": "visualizador"},
                       headers=h["pmo"]).status_code == 201
    return {"h": h, "projeto": projeto, "outra_id": outra_id}


def _instalar(client, h_ti, nome="NOTE-FINANCEIRO"):
    codigo = client.post("/acessos/agentes/codigo", headers=h_ti)
    assert codigo.status_code == 201, codigo.text
    r = client.post("/agentes/registrar", json={"codigo": codigo.json()["codigo"].lower().replace("-", " - "),
                                                 "nome": nome, "sistema": "macOS 26", "versao": "0.1.0"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["agente_id"]


# ---------- Agentes ----------


def test_agente_instala_com_codigo_e_manda_status(client, cenario, ips_falsos):
    h = cenario["h"]
    assert client.post("/acessos/agentes/codigo", headers=h["pmo"]).status_code == 403  # só o TI/RH
    assert client.post("/agentes/registrar", json={"codigo": "OMPY-XXXX-XXXX-XXXX", "nome": "x", "sistema": "x",
                                                   "versao": "1"}).status_code == 401
    token, agente_id = _instalar(client, h["ti"])
    ok = client.post("/agentes/status", json={"metricas": {"cpu_pct": 12, "memoria_pct": 40, "disco_pct": 55,
                                                           "latencia_ms": 80}, "api_ok": True}, headers=token)
    assert ok.status_code == 200 and ok.json() == {"intervalo_segundos": settings.agente_intervalo_segundos, "situacao": "ok"}

    ips_falsos["ip"] = IP_FORTALEZA  # o notebook viajou
    for _ in range(3):  # o mesmo problema seguido vira UMA ocorrência
        r = client.post("/agentes/status", json={"api_ok": True, "erros": ["Falha ao abrir o OMPY: tempo esgotado"]},
                        headers=token)
        assert r.json()["situacao"] == "erro"
    agentes = client.get("/acessos/agentes", headers=h["ti"]).json()
    assert [(a["id"], a["situacao"], a["cidade"], a["ultimo_erro"]) for a in agentes] == [
        (agente_id, "erro", "Fortaleza", "Falha ao abrir o OMPY: tempo esgotado")]
    ocorrencias = client.get("/central/ocorrencias", headers=h["op"]).json()
    assert [(o["tipo"], o["cidade"], o["agente_nome"]) for o in ocorrencias] == [("agente.erro", "Fortaleza", "NOTE-FINANCEIRO")]

    # Outra empresa não vê nem desliga; o TI/RH dela desliga e o token para de valer.
    assert client.get("/acessos/agentes", headers=h["ti_outra"]).json() == []
    assert client.delete(f"/acessos/agentes/{agente_id}", headers=h["ti_outra"]).status_code == 404
    assert client.delete(f"/acessos/agentes/{agente_id}", headers=h["ti"]).status_code == 204
    assert client.post("/agentes/status", json={}, headers=token).status_code == 401
    assert client.post("/agentes/status", json={}, headers={"Authorization": "Bearer qualquer"}).status_code == 401


def test_agente_sem_noticia_aparece_desligado(client, cenario):
    token, agente_id = _instalar(client, cenario["h"]["ti"])
    with SessionLocal() as db:
        from app.models import Agente

        db.execute(update(Agente).values(visto_em=agora_utc() - timedelta(minutes=10)))
        db.commit()
    resumo = client.get("/central/resumo", headers=cenario["h"]["op"]).json()
    assert (resumo["agentes_total"], resumo["agentes_online"], resumo["agentes_desligados"]) == (1, 0, 1)


def test_recursos_no_limite_viram_alerta(client, cenario):
    token, _ = _instalar(client, cenario["h"]["ti"])
    r = client.post("/agentes/status", json={"metricas": {"disco_pct": 97}}, headers=token)
    assert r.json()["situacao"] == "alerta"
    agente = client.get("/central/agentes", headers=cenario["h"]["op"]).json()[0]
    assert agente["situacao"] == "alerta" and "disco" in agente["ultimo_erro"]


# ---------- Central: indicadores, mapa, IPs ----------


def test_central_so_para_o_operador(client, cenario):
    for rota in ("/central/resumo", "/central/mapa", "/central/ips", "/central/agentes", "/central/chamados",
                 "/central/ocorrencias", "/central/pessoas-online"):
        assert client.get(rota, headers=cenario["h"]["pmo"]).status_code == 403
        assert client.get(rota, headers=cenario["h"]["ti"]).status_code == 403
        assert client.get(rota, headers=cenario["h"]["op"]).status_code == 200


def test_indicadores_mapa_e_ips(client, cenario, ips_falsos):
    h = cenario["h"]
    token, _ = _instalar(client, h["ti"])
    client.post("/agentes/status", json={"api_ok": False}, headers=token)
    resumo = client.get("/central/resumo", headers=h["op"]).json()
    assert resumo["logados_agora"] == 6 and resumo["agentes_com_problema"] == 1 and resumo["ips_publicos_24h"] == 1
    assert resumo["tempo_medio_minutos_7d"] is not None and resumo["mapa_disponivel"] is True

    mapa = client.get("/central/mapa", headers=h["op"]).json()
    tipos = {p["tipo"] for p in mapa}
    assert tipos == {"agente", "pessoas", "ocorrencia"}
    pessoas = [p for p in mapa if p["tipo"] == "pessoas"]
    assert sum(p["quantidade"] for p in pessoas) == 6 and all(p["rotulo"] == "São Paulo, São Paulo" for p in pessoas)
    assert not any(nome in str(pessoas) for nome in ("colega", "leitor", "operador", "@"))  # o mapa mostra onde, não quem

    ips = client.get("/central/ips", headers=h["op"]).json()
    assert [(i["ip"], i["cidade"], i["agentes"], i["pessoas_agora"]) for i in ips] == [(IP_SP, "São Paulo", 1, 6)]
    online = client.get("/central/pessoas-online", headers=h["op"]).json()
    assert {p["cidade"] for p in online} == {"São Paulo"} and len(online) == 6


def test_sair_encerra_a_presenca(client, cenario):
    h = cenario["h"]
    client.cookies.clear()
    client.post("/auth/logout")  # sem cookie: nada muda
    with SessionLocal() as db:
        abertas = db.query(Presenca).filter(Presenca.encerrada.is_(False)).count()
    assert abertas == 6
    r = client.post("/auth/login", data={"username": "colega@empresa.com.br", "password": "SenhaForte!2026"})
    client.cookies.update(r.cookies)
    assert client.post("/auth/logout").status_code == 204
    resumo = client.get("/central/resumo", headers=h["op"]).json()
    assert resumo["logados_agora"] == 5


def test_erro_no_servidor_e_na_tela_viram_ocorrencia(client, cenario):
    def quebra():
        raise RuntimeError("detalhe interno que não vai para a central")

    app.add_api_route("/teste-erro-central", quebra, methods=["GET"])
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            r = c.get("/teste-erro-central")
        assert r.status_code == 500 and "suporte" in r.json()["detail"]
    finally:
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", "") != "/teste-erro-central"]
    assert client.post("/suporte/erros", json={"mensagem": "TypeError: x is undefined", "rota": "/projetos/3"},
                       headers=cenario["h"]["pmo"]).status_code == 204
    ocorrencias = client.get("/central/ocorrencias", headers=cenario["h"]["op"]).json()
    assert [(o["origem"], o["tipo"]) for o in ocorrencias] == [("app", "erro_na_tela"), ("servidor", "erro_no_servidor")]
    assert "detalhe interno" not in str(ocorrencias)
    assert ocorrencias[0]["cidade"] == "São Paulo" and ocorrencias[0]["empresa_nome"] == "Empresa de teste"
    r = client.post(f"/central/ocorrencias/{ocorrencias[0]['id']}/resolver", headers=cenario["h"]["op"])
    assert r.json()["resolvida_em"] is not None
    assert len(client.get("/central/ocorrencias", headers=cenario["h"]["op"]).json()) == 1


# ---------- Chamados e acesso de suporte ----------


@pytest.fixture
def sem_conteudo(monkeypatch):
    """Como vai ser no lançamento: o operador só entra com autorização."""
    monkeypatch.setattr(settings, "operador_ve_conteudo", False)


def test_chamado_do_app_e_consentimento(client, cenario, sem_conteudo):
    h, pid = cenario["h"], cenario["projeto"]["id"]
    # Operador sem autorização: não vê o projeto, nem na lista.
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 404
    assert client.get("/projetos", headers=h["op"]).json()["total"] == 0

    # Quem só visualiza não autoriza.
    negado = client.post("/suporte/chamados", json={"titulo": "Erro ao exportar", "descricao": "Dá erro 500",
                                                    "projeto_id": pid, "autorizar_horas": 24}, headers=h["leitor"])
    assert negado.status_code == 403
    aberto = client.post("/suporte/chamados", json={"titulo": "Erro ao exportar", "descricao": "Dá erro 500",
                                                    "gravidade": "alta", "projeto_id": pid}, headers=h["leitor"])
    assert aberto.status_code == 201, aberto.text
    chamado = aberto.json()
    assert chamado["pode_autorizar"] is False and chamado["projeto_nome"] == "Projeto Sigiloso"

    # O operador vê o chamado, mas não o nome do projeto (sem autorização).
    no_op = client.get(f"/central/chamados/{chamado['id']}", headers=h["op"]).json()
    assert no_op["titulo"] == "Erro ao exportar" and no_op["projeto_nome"] is None
    pedido = client.post(f"/central/chamados/{chamado['id']}/pedir-acesso", json={"projeto_id": pid}, headers=h["op"])
    assert pedido.status_code == 201 and pedido.json()["status"] == "aguardando_cliente"
    assert [a["situacao"] for a in pedido.json()["acessos"]] == ["pedido"]
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 404  # pedir não é ter

    # Quem edita (o PMO dono) vê o chamado do projeto e autoriza por 4 h.
    lista_pmo = client.get("/suporte/chamados", headers=h["pmo"]).json()
    assert [c["id"] for c in lista_pmo] == [chamado["id"]]
    assert client.get("/suporte/chamados", headers=h["colega"]).json() == []  # colega sem relação: nada
    assert client.get(f"/suporte/chamados/{chamado['id']}", headers=h["colega"]).status_code == 404
    autorizado = client.post(f"/suporte/chamados/{chamado['id']}/autorizar", json={"projeto_id": pid, "horas": 4},
                             headers=h["pmo"])
    assert autorizado.status_code == 200, autorizado.text
    assert [a["situacao"] for a in autorizado.json()["acessos"]] == ["ativo"]

    # Agora o suporte VÊ (tudo), mas não altera nada.
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 200
    assert client.get(f"/projetos/{pid}/comentarios", headers=h["op"]).status_code == 200
    assert client.patch(f"/projetos/{pid}", json={"nome_projeto": "Mexido"}, headers=h["op"]).status_code == 403
    assert client.get(f"/central/chamados/{chamado['id']}", headers=h["op"]).json()["projeto_nome"] == "Projeto Sigiloso"
    historico = client.get(f"/projetos/{pid}/historico", headers=h["pmo"]).json()["itens"]
    acoes = [i["acao"] for i in historico]
    assert "suporte.abriu_projeto" in acoes and "suporte.acesso_autorizado" in acoes
    client.get(f"/projetos/{pid}", headers=h["op"])
    assert [i["acao"] for i in client.get(f"/projetos/{pid}/historico", headers=h["pmo"]).json()["itens"]].count(
        "suporte.abriu_projeto") == 1  # uma vez por dia, não a cada clique

    # O cliente corta antes do prazo.
    acesso_id = autorizado.json()["acessos"][0]["id"]
    assert client.post(f"/suporte/acessos/{acesso_id}/encerrar", headers=h["leitor"]).status_code == 404
    assert client.post(f"/suporte/acessos/{acesso_id}/encerrar", headers=h["pmo"]).status_code == 200
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 404


def test_acesso_vence_sozinho_e_resolver_encerra(client, cenario, sem_conteudo):
    h, pid = cenario["h"], cenario["projeto"]["id"]
    chamado = client.post("/suporte/chamados", json={"titulo": "Lentidão", "descricao": "Muito lento", "projeto_id": pid,
                                                     "autorizar_horas": 24}, headers=h["pmo"]).json()
    assert chamado["acessos"][0]["situacao"] == "ativo"
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 200
    with SessionLocal() as db:
        db.execute(update(AcessoSuporte).values(expira_em=agora_utc() - timedelta(minutes=1)))
        db.commit()
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 404
    assert client.get(f"/suporte/chamados/{chamado['id']}", headers=h["pmo"]).json()["acessos"][0]["situacao"] == "expirado"

    client.post(f"/suporte/chamados/{chamado['id']}/autorizar", json={"projeto_id": pid, "horas": 72}, headers=h["pmo"])
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 200
    resolvido = client.patch(f"/central/chamados/{chamado['id']}", json={"status": "resolvido"}, headers=h["op"])
    assert resolvido.json()["status"] == "resolvido" and resolvido.json()["resolvido_em"]
    assert client.get(f"/projetos/{pid}", headers=h["op"]).status_code == 404  # resolvido: acesso encerrado


def test_conversa_no_chamado(client, cenario):
    h = cenario["h"]
    chamado = client.post("/suporte/chamados", json={"titulo": "Dúvida", "descricao": "Como exporto?"}, headers=h["colega"]).json()
    r = client.post(f"/central/chamados/{chamado['id']}/mensagens", json={"texto": "Pelo botão Exportar."}, headers=h["op"])
    assert r.json()["status"] == "em_atendimento"
    client.patch(f"/central/chamados/{chamado['id']}", json={"status": "aguardando_cliente"}, headers=h["op"])
    r = client.post(f"/suporte/chamados/{chamado['id']}/mensagens", json={"texto": "Obrigado!"}, headers=h["colega"])
    assert r.json()["status"] == "aberto"  # a resposta do cliente volta para a fila
    assert [(m["autor_nome"], m["do_suporte"]) for m in r.json()["historico"]] == [("Suporte OMPY", True), ("colega", False)]
    # TI/RH da empresa vê todos os chamados dela; o de outra empresa, nenhum.
    assert [c["id"] for c in client.get("/suporte/chamados", headers=h["ti"]).json()] == [chamado["id"]]
    assert client.get("/suporte/chamados", headers=h["ti_outra"]).json() == []
    # Texto do chamado cifrado com a chave da empresa.
    with engine.connect() as c:
        titulo, = c.execute(text("SELECT titulo FROM chamados")).one()
        textos = [t for (t,) in c.execute(text("SELECT texto FROM mensagens_chamados"))]
    assert titulo.startswith("c1.1.") and all(t.startswith("c1.1.") for t in textos)


def test_chamado_registrado_pelo_sac(client, cenario):
    h = cenario["h"]
    pessoas = client.get("/central/empresas/1/pessoas", headers=h["op"]).json()
    colega = next(p for p in pessoas if p["email"] == "colega@empresa.com.br")
    r = client.post("/central/chamados", json={"empresa_id": 1, "aberto_por_id": colega["id"], "canal": "telefone",
                                               "titulo": "Ligou: não entra", "descricao": "Senha não funciona",
                                               "gravidade": "critica"}, headers=h["op"])
    assert r.status_code == 201 and r.json()["canal"] == "telefone"
    assert client.post("/central/chamados", json={"empresa_id": cenario["outra_id"], "aberto_por_id": colega["id"],
                                                  "titulo": "Errado", "descricao": "x"}, headers=h["op"]).status_code == 422
    assert client.get("/suporte/chamados", headers=h["colega"]).json()[0]["titulo"] == "Ligou: não entra"
    resumo = client.get("/central/resumo", headers=h["op"]).json()
    assert (resumo["chamados_abertos"], resumo["chamados_criticos"], resumo["chamados_esperando_suporte"]) == (1, 1, 1)
    lista = client.get("/central/chamados", headers=h["op"]).json()
    assert lista[0]["gravidade"] == "critica"


def test_operador_que_ainda_ve_tudo_continua_vendo(client, cenario):
    """Enquanto OPERADOR_VE_CONTEUDO (o padrão agora, para os testes do dono da plataforma)."""
    assert client.get(f"/projetos/{cenario['projeto']['id']}", headers=cenario["h"]["op"]).status_code == 200


def test_auditoria_global_sem_conteudo_de_projeto(client, cenario, sem_conteudo):
    itens = client.get("/auditoria?limite=100", headers=cenario["h"]["op"]).json()["itens"]
    assert itens and all(i["projeto_id"] is None for i in itens)


def test_ocorrencia_sem_empresa_nao_quebra(client, cenario):
    with SessionLocal() as db:
        db.add(Ocorrencia(origem="servidor", tipo="x", mensagem="y"))
        db.commit()
    assert client.get("/central/ocorrencias", headers=cenario["h"]["op"]).json()[0]["empresa_nome"] is None


BASE_REAL = __import__("pathlib").Path("dados/geoip/dbip-city-lite.mmdb")


@pytest.mark.skipif(not BASE_REAL.is_file(), reason="base DB-IP não baixada (scripts/baixar-geoip.sh)")
def test_leitor_da_base_de_ips_real():
    leitor = geoip.LeitorMMDB(BASE_REAL)
    try:
        assert leitor.metadados["ip_version"] == 6
        sp = leitor.procurar("177.71.207.1")
        assert sp["country"]["iso_code"] == "BR" and -35 < sp["location"]["latitude"] < 6
        assert leitor.procurar("2804:14c::1")["country"]["iso_code"] == "BR"  # IPv6
    finally:
        leitor.fechar()

"""
SaaS (28/11/2026): empresas isoladas, áreas (PMO de TI x PMO de ADM) que não se enxergam, cadastro com CNPJ +
e-mail do domínio, aprovação pelo TI/RH (que não vê projetos) e o painel de empresas do operador.
"""

import pytest

from app import cnpj
from app.models import PapelUsuario

SENHA_NOVA = "Gaveta-Laranja-Ponte-4821"


def _cnpj(base: str) -> str:
    """CNPJ válido a partir de 12 dígitos (calcula os verificadores)."""
    for d1 in "0123456789":
        for d2 in "0123456789":
            if cnpj.valido(base + d1 + d2):
                return base + d1 + d2
    raise AssertionError("sem CNPJ válido")


CNPJ_A, CNPJ_B = _cnpj("112223330001"), _cnpj("445556660001")


@pytest.fixture
def mundo(client, criar_usuario, login):
    criar_usuario("operador@empresa.com.br", PapelUsuario.ADMIN)
    op = login("operador@empresa.com.br")

    def empresa(nome, numero, dominio, areas):
        r = client.post("/empresas", json={"nome": nome, "cnpj": numero, "dominios": [dominio], "areas": areas}, headers=op)
        assert r.status_code == 201, r.text
        return r.json()

    a = empresa("Empresa A", CNPJ_A, "empresaa.com.br", ["PMO de TI", "PMO de ADM"])
    b = empresa("Empresa B", CNPJ_B, "empresab.com.br", ["PMO"])
    areas = {x["nome"]: x["id"] for x in a["areas"]}

    def pessoa(empresa_id, email, papel, area_ids):
        r = client.post(f"/empresas/{empresa_id}/pessoas", json={
            "nome": email.split("@")[0].title(), "email": email, "senha_provisoria": "Provisoria-Azul-2026", "papel": papel,
            "area_ids": area_ids}, headers=op)
        assert r.status_code == 201, r.text
        # Senha provisória: troca obrigatória no primeiro login.
        h = login(email, "Provisoria-Azul-2026")
        assert client.get("/projetos", headers=h).status_code == 403
        assert client.post("/auth/alterar-senha", json={"senha_atual": "Provisoria-Azul-2026", "nova_senha": SENHA_NOVA},
                           headers=h).status_code == 204
        return login(email, SENHA_NOVA)

    h = {
        "op": op,
        "ti_rh": pessoa(a["id"], "ti@empresaa.com.br", "acessos", []),
        "pmo_ti": pessoa(a["id"], "pmo.ti@empresaa.com.br", "gerente", [areas["PMO de TI"]]),
        "colega_ti": pessoa(a["id"], "colega.ti@empresaa.com.br", "membro", [areas["PMO de TI"]]),
        "pmo_adm": pessoa(a["id"], "pmo.adm@empresaa.com.br", "gerente", [areas["PMO de ADM"]]),
        "pmo_b": pessoa(b["id"], "pmo@empresab.com.br", "gerente", [b["areas"][0]["id"]]),
    }
    projeto = client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Rede nova"}, headers=h["pmo_ti"]).json()
    return {"h": h, "a": a, "b": b, "areas": areas, "projeto": projeto, "op": op}


def _ids(client, h):
    return [p["id"] for p in client.get("/projetos", headers=h).json()["itens"]]


def test_areas_e_empresas_isoladas(client, mundo):
    h, p = mundo["h"], mundo["projeto"]
    assert p["area_id"] == mundo["areas"]["PMO de TI"] and p["area_nome"] == "PMO de TI"
    # Colega da mesma área vê, como visualizador (e só as partes liberadas).
    assert _ids(client, h["colega_ti"]) == [p["id"]]
    visto = client.get(f"/projetos/{p['id']}", headers=h["colega_ti"]).json()
    assert visto["permissoes"]["editar"] is False and visto["permissoes"]["secoes"] == ["pilares", "linha_do_tempo"]
    assert client.patch(f"/projetos/{p['id']}", json={"nome_projeto": "invadido"}, headers=h["colega_ti"]).status_code == 403
    # Outra área da mesma empresa e outra empresa: não veem nem sabem que existe.
    for quem in ("pmo_adm", "pmo_b", "ti_rh"):
        assert _ids(client, h[quem]) == [], quem
        assert client.get(f"/projetos/{p['id']}", headers=h[quem]).status_code == 404, quem


def test_convite_abre_outra_area_mas_nunca_outra_empresa(client, mundo):
    h, p = mundo["h"], mundo["projeto"]
    diretorio = client.get("/usuarios/diretorio?busca=pmo", headers=h["pmo_ti"]).json()
    assert {u["email"] for u in diretorio} == {"pmo.ti@empresaa.com.br", "pmo.adm@empresaa.com.br"}  # sem a empresa B
    adm = next(u for u in diretorio if u["email"] == "pmo.adm@empresaa.com.br")
    assert client.post(f"/projetos/{p['id']}/membros", json={"usuario_id": adm["id"], "papel": "editor"},
                       headers=h["pmo_ti"]).status_code == 201
    assert client.get(f"/projetos/{p['id']}", headers=h["pmo_adm"]).json()["permissoes"]["editar"] is True
    pmo_b = client.get("/auth/me", headers=h["pmo_b"]).json()["id"]
    r = client.post(f"/projetos/{p['id']}/membros", json={"usuario_id": pmo_b}, headers=h["pmo_ti"])
    assert r.status_code == 404  # de outra empresa: "não encontrado"


def test_so_pmo_cria_projeto_e_na_propria_area(client, mundo, criar_usuario, login):
    h, areas = mundo["h"], mundo["areas"]
    assert client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Do membro"}, headers=h["colega_ti"]).status_code == 403
    assert client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Do TI/RH"}, headers=h["ti_rh"]).status_code == 403
    r = client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Em área alheia", "area_id": areas["PMO de ADM"]}, headers=h["pmo_ti"])
    assert r.status_code == 422
    # Em duas áreas: precisa escolher.
    rh = mundo["h"]["ti_rh"]
    pmo = next(x for x in client.get("/acessos/pessoas", headers=rh).json() if x["email"] == "pmo.ti@empresaa.com.br")
    client.patch(f"/acessos/pessoas/{pmo['id']}", json={"area_ids": list(areas.values())}, headers=rh)
    assert client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Sem área"}, headers=h["pmo_ti"]).status_code == 422
    r = client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Do ADM", "area_id": areas["PMO de ADM"]}, headers=h["pmo_ti"])
    assert r.status_code == 201 and r.json()["area_id"] == areas["PMO de ADM"]
    assert [a["nome"] for a in client.get("/areas/minhas", headers=h["pmo_ti"]).json()] == ["PMO de ADM", "PMO de TI"]


def test_cadastro_com_cnpj_e_aprovacao_pelo_ti_rh(client, mundo, login):
    h = mundo["h"]
    corpo = {"cnpj": CNPJ_A, "nome": "Nova Pessoa", "email": "nova@empresaa.com.br", "senha": SENHA_NOVA}
    assert client.post("/auth/cadastro", json={**corpo, "cnpj": "11.222.333/0001-00"}).status_code == 422  # dígito errado
    assert client.post("/auth/cadastro", json={**corpo, "cnpj": _cnpj("999888770001")}).status_code == 422  # não é cliente
    r = client.post("/auth/cadastro", json={**corpo, "email": "nova@gmail.com"})
    assert r.status_code == 422 and "@empresaa.com.br" in r.json()["detail"]
    r = client.post("/auth/cadastro", json={**corpo, "cnpj": cnpj.formatar(CNPJ_A)})  # com pontuação também vale
    assert r.status_code == 202 and "TI/RH" in r.json()["mensagem"]
    # Pendente: não entra (a mensagem só aparece com a senha certa).
    r = client.post("/auth/login", data={"username": "nova@empresaa.com.br", "password": SENHA_NOVA})
    assert r.status_code == 403 and "aguarda a aprovação" in r.json()["detail"]
    assert client.post("/auth/login", data={"username": "nova@empresaa.com.br", "password": "errada-errada-1"}).status_code == 401
    # E-mail repetido: mesma resposta, nenhuma conta nova.
    assert client.post("/auth/cadastro", json=corpo).status_code == 202
    pendentes = client.get("/acessos/pessoas?pendentes=true", headers=h["ti_rh"]).json()
    assert [x["email"] for x in pendentes] == ["nova@empresaa.com.br"]
    # Outra empresa não aprova (nem enxerga).
    assert client.post(f"/acessos/pessoas/{pendentes[0]['id']}/aprovar", json={}, headers=h["pmo_b"]).status_code == 403
    r = client.post(f"/acessos/pessoas/{pendentes[0]['id']}/aprovar",
                    json={"papel": "membro", "area_ids": [mundo["areas"]["PMO de TI"]]}, headers=h["ti_rh"])
    assert r.status_code == 200 and r.json()["aguardando_aprovacao"] is False
    nova = login("nova@empresaa.com.br", SENHA_NOVA)
    assert _ids(client, nova) == [mundo["projeto"]["id"]]  # entrou na área de TI


def test_recusar_e_desativar(client, mundo, login):
    h = mundo["h"]
    client.post("/auth/cadastro", json={"cnpj": CNPJ_A, "nome": "Estranho", "email": "x@empresaa.com.br", "senha": SENHA_NOVA})
    pendente = client.get("/acessos/pessoas?pendentes=true", headers=h["ti_rh"]).json()[0]
    assert client.delete(f"/acessos/pessoas/{pendente['id']}/recusar", headers=h["ti_rh"]).status_code == 204
    assert client.get("/acessos/pessoas?pendentes=true", headers=h["ti_rh"]).json() == []
    # Saiu da empresa: o TI/RH desativa e a sessão cai na hora.
    colega = next(x for x in client.get("/acessos/pessoas", headers=h["ti_rh"]).json() if x["email"] == "colega.ti@empresaa.com.br")
    assert client.patch(f"/acessos/pessoas/{colega['id']}", json={"ativo": False}, headers=h["ti_rh"]).status_code == 200
    assert client.get("/projetos", headers=h["colega_ti"]).status_code == 401
    # O TI/RH não tira o próprio acesso.
    eu = client.get("/auth/me", headers=h["ti_rh"]).json()["id"]
    assert client.patch(f"/acessos/pessoas/{eu}", json={"ativo": False}, headers=h["ti_rh"]).status_code == 422


def test_ti_rh_ve_areas_e_quantidades_nunca_projetos(client, mundo):
    h = mundo["h"]
    areas = {a["nome"]: a for a in client.get("/acessos/areas", headers=h["ti_rh"]).json()}
    assert areas["PMO de TI"]["projetos"] == 1 and areas["PMO de TI"]["pessoas"] == 2
    assert client.delete(f"/acessos/areas/{areas['PMO de TI']['id']}", headers=h["ti_rh"]).status_code == 409  # tem projeto
    nova = client.post("/acessos/areas", json={"nome": "PMO de RH"}, headers=h["ti_rh"])
    assert nova.status_code == 201
    assert client.post("/acessos/areas", json={"nome": "PMO de RH"}, headers=h["ti_rh"]).status_code == 409
    assert client.delete(f"/acessos/areas/{nova.json()['id']}", headers=h["ti_rh"]).status_code == 204
    # Área de outra empresa: 404; e só TI/RH usa o portal.
    area_b = mundo["b"]["areas"][0]["id"]
    assert client.patch(f"/acessos/areas/{area_b}", json={"nome": "Invasão"}, headers=h["ti_rh"]).status_code == 404
    assert client.get("/acessos/pessoas", headers=h["pmo_ti"]).status_code == 403


def test_painel_de_empresas_so_para_o_operador(client, mundo):
    h = mundo["h"]
    for quem in ("ti_rh", "pmo_ti"):
        assert client.get("/empresas", headers=h[quem]).status_code == 403
    lista = {e["nome"]: e for e in client.get("/empresas", headers=mundo["op"]).json()}
    assert lista["Empresa A"]["pessoas"] == 4 and lista["Empresa A"]["cnpj"] == CNPJ_A
    r = client.post("/empresas", json={"nome": "Repetida", "cnpj": CNPJ_A, "dominios": ["x.com"]}, headers=mundo["op"])
    assert r.status_code == 409
    # Conta só com e-mail do domínio da empresa.
    r = client.post(f"/empresas/{mundo['a']['id']}/pessoas", json={"nome": "Fulano", "email": "f@gmail.com",
                    "senha_provisoria": "Provisoria-Azul-2026"}, headers=mundo["op"])
    assert r.status_code == 422


def test_modelos_de_apresentacao_por_empresa(client, mundo):
    import io

    from pptx import Presentation

    buffer = io.BytesIO()
    Presentation().save(buffer)
    h = mundo["h"]
    r = client.post("/modelos-apresentacao", data={"nome": "Modelo A"}, files={"arquivo": ("m.pptx", buffer.getvalue())},
                    headers=h["pmo_ti"])
    assert r.status_code == 201
    assert [m["nome"] for m in client.get("/modelos-apresentacao", headers=h["pmo_adm"]).json()] == ["Modelo A"]
    assert client.get("/modelos-apresentacao", headers=h["pmo_b"]).json() == []
    assert client.delete(f"/modelos-apresentacao/{r.json()['id']}", headers=h["pmo_b"]).status_code == 404

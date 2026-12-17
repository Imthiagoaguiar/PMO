"""
Cadastro de empresa pelo site (15/12/2026) e planos: a empresa se cadastra escolhendo o plano, fica aguardando a
ativação do operador, e o login (e-mail e senha) diz ao sistema qual é a empresa e o plano de quem entrou. O plano
limita quantas pessoas têm acesso ativo.
"""

from unittest.mock import patch

import pytest
from sqlalchemy import select

from app import cnpj
from app.database import SessionLocal
from app.models import Empresa, PapelUsuario, Usuario

SENHA_TI = "Gaveta-Laranja-Ponte-4821"


def _cnpj(base: str) -> str:
    for d1 in "0123456789":
        for d2 in "0123456789":
            if cnpj.valido(base + d1 + d2):
                return base + d1 + d2
    raise AssertionError("sem CNPJ válido")


CNPJ = _cnpj("998887770001")


def _cadastro(**trocas):
    corpo = {"empresa": "Construtora Horizonte", "cnpj": CNPJ, "plano": "essencial", "nome": "Rita Souza",
             "email": "rita@horizonte.com.br", "senha": SENHA_TI, "aceite_termos": True}
    corpo.update(trocas)
    return corpo


def _entrar(client, email, senha=SENHA_TI):
    return client.post("/auth/login", data={"username": email, "password": senha})


@pytest.fixture
def operador(client, criar_usuario, login):
    criar_usuario("operador@empresa.com.br", PapelUsuario.ADMIN)
    return login("operador@empresa.com.br")


def _empresa_nova(client, operador):
    return next(e for e in client.get("/empresas", headers=operador).json() if e["nome"] == "Construtora Horizonte")


def test_planos_sao_publicos(client):
    r = client.get("/auth/planos")
    assert r.status_code == 200
    assert [(p["codigo"], p["limite_pessoas"], p["preco_mensal_centavos"], p["sob_consulta"]) for p in r.json()] == [
        ("essencial", 20, 89990, False), ("empresarial", None, None, True)]


def test_empresarial_e_sob_consulta_e_nao_se_cadastra_pelo_site(client):
    r = client.post("/auth/cadastro-empresa", json=_cadastro(plano="empresarial"))
    assert r.status_code == 422 and "fale com o KRONO" in r.json()["detail"]
    # O plano que saiu não é aceito.
    assert client.post("/auth/cadastro-empresa", json=_cadastro(plano="profissional")).status_code == 422


def test_cadastro_pelo_site_ate_o_login_com_o_plano(client, operador):
    with patch("app.integracoes.notificacoes.enviar_empresa_pendente") as aviso:
        r = client.post("/auth/cadastro-empresa", json=_cadastro())
    assert r.status_code == 202, r.text
    aviso.assert_called_once()
    assert aviso.call_args.args[2:] == ("Construtora Horizonte", "Essencial")

    # Antes da ativação ninguém entra, mas quem acertou a senha fica sabendo o porquê.
    r = _entrar(client, "rita@horizonte.com.br")
    assert r.status_code == 403 and "aguarda a ativação" in r.json()["detail"]
    assert _entrar(client, "rita@horizonte.com.br", "senha-errada-123").status_code == 401

    empresa = _empresa_nova(client, operador)
    assert empresa["ativa"] is False and empresa["aguardando_ativacao"] is True
    assert empresa["plano"] == "essencial" and empresa["limite_pessoas"] == 20
    assert empresa["dominios"] == ["horizonte.com.br"] and empresa["pessoas_ativas"] == 1

    with patch("app.integracoes.notificacoes.enviar_empresa_ativada") as ativada:
        r = client.patch(f"/empresas/{empresa['id']}", json={"ativa": True}, headers=operador)
    assert r.status_code == 200 and r.json()["aguardando_ativacao"] is False
    ativada.assert_called_once()
    assert ativada.call_args.args[0] == "rita@horizonte.com.br"

    # Login com e-mail e senha: o sistema descobre a empresa e o plano.
    r = _entrar(client, "rita@horizonte.com.br")
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    eu = client.get("/auth/me", headers=h).json()
    assert eu["papel"] == "acessos"
    assert eu["empresa"] == {"nome": "Construtora Horizonte", "plano": "essencial", "plano_nome": "Essencial",
                             "limite_pessoas": 20, "pessoas_ativas": 1}
    # Quem cadastrou é o TI/RH: já cuida das áreas e das contas.
    assert client.post("/acessos/areas", json={"nome": "PMO de Obras"}, headers=h).status_code == 201


def test_limite_do_plano_ao_criar_aprovar_e_reativar(client, operador):
    client.post("/auth/cadastro-empresa", json=_cadastro())
    empresa = _empresa_nova(client, operador)
    client.patch(f"/empresas/{empresa['id']}", json={"ativa": True}, headers=operador)
    h = {"Authorization": f"Bearer {_entrar(client, 'rita@horizonte.com.br').json()['access_token']}"}

    # Essencial = 20 pessoas: a Rita + 19.
    for i in range(19):
        r = client.post("/acessos/pessoas", json={"nome": f"Pessoa {i}", "email": f"p{i}@horizonte.com.br",
                                                  "senha_provisoria": "Provisoria-Azul-2026", "papel": "membro"}, headers=h)
        assert r.status_code == 201, r.text
    r = client.post("/acessos/pessoas", json={"nome": "Sobra", "email": "sobra@horizonte.com.br",
                                              "senha_provisoria": "Provisoria-Azul-2026", "papel": "membro"}, headers=h)
    assert r.status_code == 409 and "plano Essencial permite até 20" in r.json()["detail"]

    # Pedido de conta pelo sistema entra (fica pendente, não ocupa vaga), mas aprovar não cabe.
    assert client.post("/auth/cadastro", json={"cnpj": CNPJ, "nome": "Novo", "email": "novo@horizonte.com.br",
                                               "senha": "Outra-Senha-Forte-77"}).status_code == 202
    pendente = next(p for p in client.get("/acessos/pessoas?pendentes=true", headers=h).json())
    r = client.post(f"/acessos/pessoas/{pendente['id']}/aprovar", json={"papel": "membro", "area_ids": []}, headers=h)
    assert r.status_code == 409

    # Desativar alguém libera a vaga; reativar ocupa de novo.
    p0 = next(p for p in client.get("/acessos/pessoas", headers=h).json() if p["email"] == "p0@horizonte.com.br")
    assert client.patch(f"/acessos/pessoas/{p0['id']}", json={"ativo": False}, headers=h).status_code == 200
    assert client.post(f"/acessos/pessoas/{pendente['id']}/aprovar", json={"papel": "membro", "area_ids": []},
                       headers=h).status_code == 200
    assert client.patch(f"/acessos/pessoas/{p0['id']}", json={"ativo": True}, headers=h).status_code == 409

    # Mudar para o Empresarial (sem limite, combinado com o KRONO) libera.
    assert client.patch(f"/empresas/{empresa['id']}", json={"plano": "empresarial"}, headers=operador).status_code == 200
    assert client.patch(f"/acessos/pessoas/{p0['id']}", json={"ativo": True}, headers=h).status_code == 200
    assert client.get("/auth/me", headers=h).json()["empresa"]["pessoas_ativas"] == 21


def test_desativar_a_empresa_derruba_quem_esta_dentro(client, operador):
    client.post("/auth/cadastro-empresa", json=_cadastro())
    empresa = _empresa_nova(client, operador)
    client.patch(f"/empresas/{empresa['id']}", json={"ativa": True}, headers=operador)
    r = _entrar(client, "rita@horizonte.com.br")
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cookie = r.cookies

    assert client.patch(f"/empresas/{empresa['id']}", json={"ativa": False}, headers=operador).status_code == 200
    assert client.get("/auth/me", headers=h).status_code == 401  # o token que ela tinha parou na hora
    client.cookies = cookie
    assert client.post("/auth/refresh").status_code == 401  # e não renova
    r = _entrar(client, "rita@horizonte.com.br")
    assert r.status_code == 403 and "suspenso" in r.json()["detail"]


def test_cadastro_recusa_o_que_nao_serve(client, operador):
    assert client.post("/auth/cadastro-empresa", json=_cadastro(email="rita@gmail.com")).status_code == 422
    assert client.post("/auth/cadastro-empresa", json=_cadastro(cnpj="11111111111111")).status_code == 422
    assert client.post("/auth/cadastro-empresa", json=_cadastro(plano="ouro")).status_code == 422
    assert client.post("/auth/cadastro-empresa", json=_cadastro(aceite_termos=False)).status_code == 422
    assert client.post("/auth/cadastro-empresa", json=_cadastro(senha="Senha@12345678")).status_code == 422

    assert client.post("/auth/cadastro-empresa", json=_cadastro()).status_code == 202
    # Mesmo CNPJ, ou outro CNPJ com o mesmo domínio de e-mail: não cria uma segunda empresa.
    r = client.post("/auth/cadastro-empresa", json=_cadastro(email="outra@horizonte.com.br"))
    assert r.status_code == 409 and "CNPJ" in r.json()["detail"]
    r = client.post("/auth/cadastro-empresa", json=_cadastro(cnpj=_cnpj("123123120001"), email="outra@horizonte.com.br"))
    assert r.status_code == 409 and "domínio" in r.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(Empresa).where(Empresa.nome == "Construtora Horizonte")) is not None
        assert len(list(db.scalars(select(Empresa)))) == 2  # a de teste + a Horizonte


def test_cadastro_nao_revela_email_existente_nem_aceita_robo(client, criar_usuario):
    criar_usuario("ja@existe.com.br")
    r = client.post("/auth/cadastro-empresa", json=_cadastro(email="ja@existe.com.br", cnpj=_cnpj("777666550001")))
    assert r.status_code == 202  # mesma resposta de sucesso...
    r = client.post("/auth/cadastro-empresa", json=_cadastro(site="http://spam.example"))
    assert r.status_code == 202
    with SessionLocal() as db:  # ...mas nada foi criado nas duas
        assert db.scalar(select(Empresa).where(Empresa.nome == "Construtora Horizonte")) is None
        assert db.scalar(select(Usuario).where(Usuario.email == "rita@horizonte.com.br")) is None


def test_empresas_antigas_e_do_painel_ficam_sem_limite(client, operador):
    r = client.post("/empresas", json={"nome": "Antiga", "cnpj": _cnpj("555444330001"), "dominios": ["antiga.com.br"]},
                    headers=operador)
    assert r.status_code == 201 and r.json()["plano"] == "empresarial" and r.json()["limite_pessoas"] is None
    with SessionLocal() as db:
        assert db.get(Empresa, 1).plano == "empresarial"


def test_cadastro_tem_limite_por_ip(client):
    codigos = [client.post("/auth/cadastro-empresa", json=_cadastro(email="x@gmail.com")).status_code for _ in range(11)]
    assert codigos[:10] == [422] * 10 and codigos[-1] == 429

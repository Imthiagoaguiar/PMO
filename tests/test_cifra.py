"""
Cifra dos dados dos clientes (29/11/2026): os textos dos projetos ficam cifrados no banco com a chave da
EMPRESA dona do projeto; arquivos no disco e backups também. A API continua devolvendo o texto normal.
"""

import io

import pytest
from sqlalchemy import text, update

from app import cifra
from app.config import settings
from app.database import SessionLocal, engine
from app.models import Empresa, PapelUsuario, Pilar, Tarefa, chave_do_pilar


def _bruto(sql: str, **params):
    with engine.connect() as c:
        return c.execute(text(sql), params).all()


@pytest.fixture
def projeto(client, criar_usuario, login):
    criar_usuario("pmo@empresa.com.br", PapelUsuario.GERENTE)
    h = login("pmo@empresa.com.br")
    p = client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Fusão Confidencial"}, headers=h).json()
    fase = p["fases"][0]["id"]
    t = client.post(f"/projetos/{p['id']}/fases/{fase}/tarefas",
                    json={"descricao": "Negociar com a Acme", "responsavel": "Diretora Ana"}, headers=h)
    assert t.status_code == 201, t.text
    assert client.post(f"/projetos/{p['id']}/pilares", json={"nome": "Jurídico"}, headers=h).status_code == 201
    assert client.post(f"/projetos/{p['id']}/comentarios", json={"texto": "Valor da proposta: 12 milhões"},
                       headers=h).status_code == 201
    return {"id": p["id"], "h": h, "tarefa": t.json()}


def test_textos_ficam_cifrados_no_banco_e_legiveis_na_api(client, projeto):
    linhas = [
        *_bruto("SELECT nome_projeto FROM projetos"),
        *_bruto("SELECT descricao, responsavel FROM tarefas"),
        *_bruto("SELECT nome FROM pilares"),
        *_bruto("SELECT texto FROM comentarios"),
        *_bruto("SELECT titulo FROM fases"),
    ]
    valores = [v for linha in linhas for v in linha]
    assert valores and all(v.startswith("c1.1.") for v in valores)  # empresa 1 (a do projeto)
    tudo = " ".join(valores) + " ".join(str(d) for (d,) in _bruto("SELECT detalhes FROM auditoria"))
    for segredo in ("Fusão", "Acme", "Ana", "Jurídico", "milhões", "Iniciação"):
        assert segredo not in tudo
    # Nome do pilar: índice cego (não é o nome normalizado).
    (chave,) = _bruto("SELECT nome_chave FROM pilares")[0]
    assert len(chave) == 64 and "juridico" not in chave

    detalhe = client.get(f"/projetos/{projeto['id']}", headers=projeto["h"]).json()
    assert detalhe["nome_projeto"] == "Fusão Confidencial"
    assert detalhe["fases"][0]["tarefas"][0]["descricao"] == "Negociar com a Acme"
    comentarios = client.get(f"/projetos/{projeto['id']}/comentarios", headers=projeto["h"]).json()
    assert "12 milhões" in str(comentarios)
    historico = client.get(f"/projetos/{projeto['id']}/historico", headers=projeto["h"])
    assert historico.status_code == 200 and "Negociar com a Acme" in historico.text


def test_cada_empresa_usa_a_sua_chave(client, criar_usuario, login, projeto):
    with SessionLocal() as db:
        outra = Empresa(nome="Outra", cnpj=None, dominios=["outra.com.br"])
        db.add(outra)
        db.commit()
        outra_id = outra.id
    criar_usuario("pmo@outra.com.br", PapelUsuario.GERENTE, empresa_id=outra_id)
    client.post("/projetos/manual", json={"prazo_final": "2027-12-31", "nome_projeto": "Projeto da outra"}, headers=login("pmo@outra.com.br"))
    empresas = {cifra.empresa_do_texto(v) for (v,) in _bruto("SELECT nome_projeto FROM projetos")}
    assert empresas == {1, outra_id}
    # A chave de uma empresa não abre o dado da outra.
    (dado,) = _bruto("SELECT nome_projeto FROM projetos WHERE empresa_id = :e", e=outra_id)[0]
    adulterado = dado.replace(f"c1.{outra_id}.", "c1.1.", 1)
    with pytest.raises(cifra.ErroDeCifra):
        cifra.decifrar_texto(adulterado)


def test_busca_por_nome_e_nome_repetido_continuam_funcionando(client, projeto):
    h = projeto["h"]
    achados = client.get("/projetos?busca=fusao", headers=h).json()  # sem acento e sem caixa
    assert [p["id"] for p in achados["itens"]] == [projeto["id"]]
    assert client.get("/projetos?busca=inexistente", headers=h).json()["total"] == 0
    r = client.post(f"/projetos/{projeto['id']}/pilares", json={"nome": " juridico "}, headers=h)
    assert r.status_code == 409


def test_planilha_e_gargalos_com_responsavel_cifrado(client, projeto):
    h = projeto["h"]
    r = client.get(f"/projetos/{projeto['id']}/exportar", headers=h)
    assert r.status_code == 200
    import openpyxl

    linhas = list(openpyxl.load_workbook(io.BytesIO(r.content))["Cronograma"].iter_rows(values_only=True))
    assert any("Diretora Ana" in [str(c) for c in linha] for linha in linhas)


def test_gravacao_fora_do_orm_nunca_fica_em_claro(projeto):
    with SessionLocal() as db:
        db.execute(update(Tarefa).values(responsavel="Em massa"))
        db.commit()
    (bruto,) = _bruto("SELECT responsavel FROM tarefas")[0]
    assert bruto.startswith("c1.0.")  # chave da plataforma
    with SessionLocal() as db:
        assert db.get(Tarefa, projeto["tarefa"]["id"]).responsavel == "Em massa"


def test_objeto_continua_em_claro_depois_do_flush(projeto):
    with SessionLocal() as db:
        pilar = db.query(Pilar).filter(Pilar.nome_chave == chave_do_pilar("Jurídico")).one()
        pilar.status_texto = "Tudo certo"
        db.commit()
        assert pilar.nome == "Jurídico" and pilar.status_texto == "Tudo certo"
    assert _bruto("SELECT status_texto FROM pilares WHERE id = :i", i=pilar.id)[0][0].startswith("c1.1.")


def test_dado_adulterado_ou_chave_errada_e_recusado(monkeypatch):
    valor = cifra.cifrar_texto("segredo", 7)
    assert cifra.decifrar_texto(valor) == "segredo"
    corpo = valor.rsplit(".", 1)[1]
    trocado = valor[: -len(corpo)] + ("A" if corpo[0] != "A" else "B") + corpo[1:]
    with pytest.raises(cifra.ErroDeCifra):
        cifra.decifrar_texto(trocado)
    monkeypatch.setattr(settings, "chave_mestra", cifra.gerar_chave_mestra())
    cifra.limpar_cache()
    try:
        with pytest.raises(cifra.ErroDeCifra):
            cifra.decifrar_texto(valor)
    finally:
        monkeypatch.undo()
        cifra.limpar_cache()


def test_chave_mestra_invalida(monkeypatch):
    monkeypatch.setattr(settings, "chave_mestra", "curta")
    cifra.limpar_cache()
    try:
        with pytest.raises(ValueError):
            cifra.cifrar_texto("x", 1)
    finally:
        monkeypatch.undo()
        cifra.limpar_cache()


@pytest.mark.parametrize("tamanho", [0, 1, cifra.PEDACO - 1, cifra.PEDACO, 2 * cifra.PEDACO + 5])
def test_arquivo_cifrado_em_pedacos(tamanho):
    original = bytes(range(256)) * (tamanho // 256) + b"x" * (tamanho % 256)
    saida = io.BytesIO()
    assert cifra.cifrar_fluxo(io.BytesIO(original), saida, 3) == tamanho
    cifrado = saida.getvalue()
    assert cifrado.startswith(cifra.MAGICO) and (tamanho < 16 or original[:16] not in cifrado)
    assert b"".join(cifra.decifrar_fluxo(io.BytesIO(cifrado))) == original


def test_arquivo_cortado_ou_alterado_e_recusado():
    original = b"a" * (cifra.PEDACO + 10)
    cifrado = cifra.cifrar_bytes(original, 1)
    for estragado in (cifrado[:-5], cifrado[: cifra._CABECALHO.size + cifra._PEDACO.size + cifra.PEDACO + 16],
                      cifrado[:40] + bytes([cifrado[40] ^ 1]) + cifrado[41:], cifrado + b"lixo"):
        with pytest.raises(cifra.ErroDeCifra):
            cifra.decifrar_bytes(estragado)
    assert cifra.decifrar_bytes(b"arquivo antigo sem cifra") == b"arquivo antigo sem cifra"


def test_cifrar_arquivos_antigos(tmp_path):
    arquivo = tmp_path / "antigo.pdf"
    arquivo.write_bytes(b"%PDF antigo")
    assert cifra.cifrar_arquivo_no_lugar(arquivo, 1) is True
    assert cifra.cifrar_arquivo_no_lugar(arquivo, 1) is False  # já estava
    assert arquivo.read_bytes().startswith(cifra.MAGICO)
    assert cifra.ler_arquivo(arquivo) == b"%PDF antigo"


def test_producao_exige_chave_mestra(monkeypatch):
    from app.config import Settings

    base = dict(ambiente="prod", cookie_secure=True, cors_origens=["https://krono.com.br"], chave_2fa="x",
                secret_key="s" * 64)
    with pytest.raises(ValueError, match="CHAVE_MESTRA"):
        Settings(**base, chave_mestra=None)

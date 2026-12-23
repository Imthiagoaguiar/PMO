"""Base do mapa da central: download conferido, troca atômica, atualização por idade e recarga sem reiniciar."""

import gzip
import io
import os
import time
import urllib.error
from datetime import date
from pathlib import Path

import pytest

from app import geoip
from app.config import settings


def _base_minima() -> bytes:
    """Uma base MaxMind DB mínima e válida: IPv4, 1 nó, todo IP aponta para um registro vazio ({})."""
    nos, bytes_no = 1, 6
    registro = (nos + 16).to_bytes(3, "big")
    arvore = registro + registro
    dados = bytes([0xE0])  # mapa vazio

    def texto(t: str) -> bytes:
        b = t.encode()
        return bytes([(2 << 5) | len(b)]) + b

    meta = (bytes([0xE3])
            + texto("node_count") + bytes([(6 << 5) | 1, nos])
            + texto("record_size") + bytes([(5 << 5) | 1, 24])
            + texto("ip_version") + bytes([(5 << 5) | 1, 4]))
    assert len(arvore) == nos * bytes_no
    return arvore + bytes(16) + dados + geoip._MARCA_METADADOS + meta


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


@pytest.fixture
def base_em(tmp_path, monkeypatch):
    caminho = tmp_path / "geoip" / "base.mmdb"
    monkeypatch.setattr(settings, "geoip_arquivo", str(caminho))
    monkeypatch.setattr(settings, "geoip_atualizar", True)
    geoip.recarregar()
    yield caminho
    geoip.recarregar()


def _servir(monkeypatch, por_mes):
    pedidos = []

    def abrir(pedido, timeout=None):
        url = pedido.full_url
        pedidos.append(url)
        for mes, conteudo in por_mes.items():
            if mes in url:
                return _Resposta(conteudo)
        raise urllib.error.HTTPError(url, 404, "não existe", {}, None)

    monkeypatch.setattr(geoip.urllib.request, "urlopen", abrir)
    return pedidos


def test_baixa_a_do_mes_anterior_quando_a_do_mes_ainda_nao_saiu(base_em, monkeypatch):
    pedidos = _servir(monkeypatch, {"2026-11": gzip.compress(_base_minima())})
    assert geoip.baixar_base(hoje=date(2026, 12, 1)) == base_em
    assert [u.rsplit("-lite-", 1)[1] for u in pedidos] == ["2026-12.mmdb.gz", "2026-11.mmdb.gz"]
    assert all(u.startswith("https://download.db-ip.com/") for u in pedidos)
    assert geoip.LeitorMMDB(base_em).procurar("8.8.8.8") == {}
    assert not [p for p in base_em.parent.iterdir() if p.name.startswith(".geoip-")]  # sem temporário largado


def test_janeiro_procura_dezembro_do_ano_anterior():
    assert geoip._meses(date(2027, 1, 15)) == ("2027-01", "2026-12")


def test_arquivo_ruim_nao_substitui_a_base_que_ja_funciona(base_em, monkeypatch):
    base_em.parent.mkdir(parents=True)
    base_em.write_bytes(_base_minima())
    antes = base_em.read_bytes()
    _servir(monkeypatch, {"2026-12": gzip.compress(b"isto nao e uma base"), "2026-11": b"nem gzip"})
    with pytest.raises(geoip.FalhaGeoip):
        geoip.baixar_base(hoje=date(2026, 12, 20))
    assert base_em.read_bytes() == antes
    assert [p.name for p in base_em.parent.iterdir()] == [base_em.name]


def test_arquivo_gigante_e_recusado(base_em, monkeypatch):
    monkeypatch.setattr(geoip, "_LIMITE_DESCOMPACTADO", 1000)
    _servir(monkeypatch, {"2026-12": gzip.compress(bytes(5000))})
    with pytest.raises(geoip.FalhaGeoip, match="maior que o esperado"):
        geoip.baixar_base(hoje=date(2026, 12, 20))
    assert not base_em.exists()


def test_atualiza_so_quando_falta_ou_esta_velha(base_em, monkeypatch):
    baixou = []
    monkeypatch.setattr(geoip, "baixar_base", lambda destino=None, hoje=None: baixou.append(destino) or destino)
    assert geoip.atualizar_se_preciso() == base_em  # falta
    base_em.parent.mkdir(parents=True)
    base_em.write_bytes(_base_minima())
    assert geoip.atualizar_se_preciso() is None  # nova
    velho = time.time() - 40 * 86400
    os.utime(base_em, (velho, velho))
    assert geoip.atualizar_se_preciso() == base_em  # passou de 35 dias
    monkeypatch.setattr(settings, "geoip_atualizar", False)
    assert geoip.atualizar_se_preciso() is None
    assert len(baixou) == 2


def test_falha_no_download_so_vira_aviso(base_em, monkeypatch):
    _servir(monkeypatch, {})
    assert geoip.atualizar_se_preciso() is None


def test_api_passa_a_usar_a_base_nova_sem_reiniciar(base_em, monkeypatch):
    monkeypatch.setattr(geoip, "_CONFERIR_A_CADA", 0.0)
    assert geoip._abrir() is None
    base_em.parent.mkdir(parents=True)
    temporario = base_em.parent / "nova.mmdb"
    temporario.write_bytes(_base_minima())
    os.replace(temporario, base_em)
    assert geoip._abrir() is not None
    base_em.unlink()
    assert geoip._abrir() is None


def test_entre_conferencias_nao_olha_o_disco(base_em, monkeypatch):
    assert geoip._abrir() is None
    base_em.parent.mkdir(parents=True)
    base_em.write_bytes(_base_minima())
    assert geoip._abrir() is None  # só confere de novo depois de _CONFERIR_A_CADA
    assert isinstance(Path(base_em), Path)

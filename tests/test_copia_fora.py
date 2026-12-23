"""Cópia do backup fora do servidor (Cloudflare R2 / S3): assinatura, envio, retenção, falhas e o vigia."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest
from pydantic import ValidationError

from app import backup, copia_fora
from app.config import Settings, settings
from app.vigia import regras

# ---------- Assinatura SigV4: exemplos oficiais da documentação da AWS ----------
# https://docs.aws.amazon.com/AmazonS3/latest/API/sig-v4-header-based-auth.html
AWS = dict(chave_id="AKIAIOSFODNN7EXAMPLE", segredo="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", regiao="us-east-1",
           agora=datetime(2013, 5, 24, tzinfo=timezone.utc))


def _assinatura(cabecalhos):
    return re.search(r"Signature=([0-9a-f]{64})", cabecalhos["Authorization"]).group(1)


def test_assinatura_do_get_de_objeto_igual_ao_exemplo_da_aws():
    c = copia_fora.assinar("GET", "https://examplebucket.s3.amazonaws.com/test.txt", {"Range": "bytes=0-9"},
                           copia_fora.HASH_VAZIO, **AWS)
    assert _assinatura(c) == "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    assert "SignedHeaders=host;range;x-amz-content-sha256;x-amz-date," in c["Authorization"]


def test_assinatura_da_listagem_igual_ao_exemplo_da_aws():
    c = copia_fora.assinar("GET", "https://examplebucket.s3.amazonaws.com/?max-keys=2&prefix=J", {},
                           copia_fora.HASH_VAZIO, **AWS)
    assert _assinatura(c) == "34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7"


# ---------- Um bucket de mentira, no lugar do R2 ----------

class BucketFalso:
    def __init__(self):
        self.objetos = {}
        self.pedidos = []
        self.recusar = None  # código HTTP para recusar tudo (credencial errada etc.)
        self.falhas_temporarias = 0  # quantos pedidos respondem 503 antes de voltar ao normal

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        self.pedidos.append(pedido)
        assert pedido.headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=chave-id/")
        assert pedido.url.scheme == "https"
        if self.falhas_temporarias:
            self.falhas_temporarias -= 1
            return httpx.Response(503)
        if self.recusar:
            return httpx.Response(self.recusar, text="<Error><Code>AccessDenied</Code><Message>Negado</Message></Error>")
        caminho = unquote(urlsplit(str(pedido.url)).path)
        assert caminho.startswith("/backups-metvo")
        chave = caminho[len("/backups-metvo/"):]
        if pedido.method == "PUT":
            self.objetos[chave] = pedido.read()
            return httpx.Response(200)
        if pedido.method == "DELETE":
            self.objetos.pop(chave, None)
            return httpx.Response(204)
        if pedido.method == "GET" and not chave:
            prefixo = parse_qs(pedido.url.query.decode()).get("prefix", [""])[0]
            itens = "".join(f"<Contents><Key>{k}</Key><Size>{len(v)}</Size><LastModified>2026-12-22T02:00:00Z"
                            f"</LastModified></Contents>" for k, v in sorted(self.objetos.items()) if k.startswith(prefixo))
            return httpx.Response(200, text='<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/'
                                            f'2006-03-01/"><IsTruncated>false</IsTruncated>{itens}</ListBucketResult>')
        if pedido.method == "GET":
            return httpx.Response(200, content=self.objetos[chave]) if chave in self.objetos else httpx.Response(404)
        return httpx.Response(405)


@pytest.fixture
def bucket(monkeypatch, tmp_path):
    falso = BucketFalso()
    original = httpx.Client
    monkeypatch.setattr(copia_fora.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(falso), **kw))
    monkeypatch.setattr(copia_fora.time, "sleep", lambda s: None)
    for nome, valor in {"backup_fora_endpoint": "https://conta.r2.cloudflarestorage.com",
                        "backup_fora_bucket": "backups-metvo", "backup_fora_chave_id": "chave-id",
                        "backup_fora_chave_secreta": "segredo", "backup_fora_retencao": 2,
                        "backup_dir": str(tmp_path)}.items():
        monkeypatch.setattr(settings, nome, valor)
    return falso


def _backup(pasta: Path, nome: str, conteudo: bytes = b"cifrado") -> Path:
    arquivo = pasta / nome
    arquivo.write_bytes(conteudo)
    return arquivo


def test_manda_o_backup_e_os_anexos_novos_e_aplica_a_retencao(bucket, tmp_path):
    anexo = tmp_path / "anexos" / "7" / "abc123.bin"
    anexo.parent.mkdir(parents=True)
    anexo.write_bytes(b"anexo cifrado")

    resumo = copia_fora.enviar(_backup(tmp_path, "pmo-20261220-020000.dump", b"dump 1"))
    assert resumo["anexos_enviados"] == 1 and resumo["removidos"] == []
    assert bucket.objetos == {"metvo/banco/pmo-20261220-020000.dump": b"dump 1", "metvo/anexos/7/abc123.bin": b"anexo cifrado"}

    # Anexo já mandado não vai de novo; com retenção 2, o backup mais velho sai do bucket.
    copia_fora.enviar(_backup(tmp_path, "pmo-20261221-020000.dump"))
    resumo = copia_fora.enviar(_backup(tmp_path, "pmo-20261222-020000.dump"))
    assert resumo["anexos_enviados"] == 0 and resumo["removidos"] == ["metvo/banco/pmo-20261220-020000.dump"]
    assert sorted(k for k in bucket.objetos if "/banco/" in k) == [
        "metvo/banco/pmo-20261221-020000.dump", "metvo/banco/pmo-20261222-020000.dump"]
    assert "metvo/anexos/7/abc123.bin" in bucket.objetos  # a retenção não toca nos anexos
    assert sum(1 for p in bucket.pedidos if p.method == "PUT" and "anexos" in str(p.url)) == 1

    estado = copia_fora.ler_estado(tmp_path)
    assert estado["ok"] is True and estado["arquivo"] == "pmo-20261222-020000.dump"
    assert copia_fora.horas_desde_o_ultimo_ok(tmp_path) < 0.1


def test_credencial_errada_falha_sem_insistir_e_fica_registrado(bucket, tmp_path):
    copia_fora.enviar(_backup(tmp_path, "pmo-20261221-020000.dump"))
    bucket.recusar = 403
    bucket.pedidos.clear()
    with pytest.raises(copia_fora.FalhaCopiaFora, match="AccessDenied Negado"):
        copia_fora.enviar(_backup(tmp_path, "pmo-20261222-020000.dump"))
    assert len(bucket.pedidos) == 1  # 403 não se resolve tentando de novo
    estado = json.loads((tmp_path / copia_fora.ARQUIVO_ESTADO).read_text())
    assert estado["ok"] is False and "AccessDenied" in estado["erro"]
    assert estado["ultimo_ok"]  # guarda quando foi a última que deu certo


def test_erro_do_servidor_tenta_de_novo(bucket, tmp_path):
    bucket.falhas_temporarias = 2  # a 3ª tentativa passa
    copia_fora.enviar(_backup(tmp_path, "pmo-20261222-020000.dump"))
    assert "metvo/banco/pmo-20261222-020000.dump" in bucket.objetos


def test_listar_e_baixar_para_restaurar_num_servidor_novo(bucket, tmp_path, capsys):
    bucket.objetos.update({"metvo/banco/pmo-20261222-020000.dump": b"dump", "metvo/anexos/7/a.bin": b"um",
                           "metvo/anexos/8/b.bin": b"dois", "metvo/anexos/../fora.bin": b"x"})
    assert backup.main(["--listar-fora"]) == 0
    assert "pmo-20261222-020000.dump" in capsys.readouterr().out

    destino = tmp_path / "baixado.dump"
    assert backup.main(["--baixar-fora", "pmo-20261222-020000.dump", str(destino)]) == 0
    assert destino.read_bytes() == b"dump"

    pasta = tmp_path / "anexos-restaurados"
    assert backup.main(["--baixar-anexos-fora", str(pasta)]) == 0
    assert sorted(str(p.relative_to(pasta)) for p in pasta.rglob("*") if p.is_file()) == ["7/a.bin", "8/b.bin"]
    assert not (tmp_path / "fora.bin").exists()


def test_enviar_fora_pela_linha_de_comando(bucket, tmp_path, capsys):
    assert backup.main(["--enviar-fora"]) == 1  # nenhum backup local ainda
    _backup(tmp_path, "pmo-20261222-020000.dump")
    assert backup.main(["--enviar-fora"]) == 0
    assert "metvo/banco/pmo-20261222-020000.dump" in bucket.objetos


def test_configuracao_pela_metade_ou_sem_https_e_recusada():
    base = dict(secret_key="x" * 40)
    with pytest.raises(ValidationError, match="BACKUP_FORA_BUCKET"):
        Settings(**base, backup_fora_endpoint="https://conta.r2.cloudflarestorage.com")
    with pytest.raises(ValidationError, match="https://"):
        Settings(**base, backup_fora_endpoint="http://conta.r2.cloudflarestorage.com", backup_fora_bucket="b",
                 backup_fora_chave_id="i", backup_fora_chave_secreta="s")
    ok = Settings(**base, backup_fora_endpoint="https://conta.r2.cloudflarestorage.com/", backup_fora_bucket="b",
                  backup_fora_chave_id="i", backup_fora_chave_secreta="s")
    assert ok.backup_fora_endpoint == "https://conta.r2.cloudflarestorage.com"


# ---------- Vigia ----------

def _sinais(fora):
    from tests.test_backup import _sinais as sinais_do_backup
    return sinais_do_backup(configurado=True, horas_desde_o_ultimo=3.0, copia_externa=True, copia_fora=fora)


@pytest.mark.parametrize("fora, cobra", [
    ({"configurada": True, "horas_desde_a_ultima": 3.0, "ultima_falhou": False}, False),
    ({"configurada": True, "horas_desde_a_ultima": None, "ultima_falhou": False}, True),
    ({"configurada": True, "horas_desde_a_ultima": 60.0, "ultima_falhou": False}, True),
    ({"configurada": True, "horas_desde_a_ultima": 3.0, "ultima_falhou": True, "erro": "HTTP 403"}, True),
    ({"configurada": False}, False),
])
def test_vigia_cobra_a_copia_de_fora(fora, cobra):
    achados = [a for a in regras.avaliar(_sinais(fora)) if a["codigo"] == "backup_fora_atrasado"]
    assert bool(achados) is cobra


def test_sonda_le_o_estado_da_copia_de_fora(bucket, tmp_path):
    from app.vigia import sondas

    assert sondas.backup()["copia_fora"]["horas_desde_a_ultima"] is None
    copia_fora.enviar(_backup(tmp_path, "pmo-20261222-020000.dump"))
    estado = sondas.backup()
    assert estado["copia_externa"] is True
    assert estado["copia_fora"]["ultima_falhou"] is False and estado["copia_fora"]["horas_desde_a_ultima"] < 0.1

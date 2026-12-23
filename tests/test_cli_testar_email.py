"""python -m app.cli testar-email: confere o domínio no Resend e manda um e-mail de teste."""

from unittest.mock import patch

from app import cli
from app.config import settings


def test_sem_chave_avisa_e_falha(monkeypatch, capsys):
    monkeypatch.setattr(settings, "resend_api_key", None)
    assert cli.testar_email("voce@metvo.com.br") == 1
    assert "RESEND_API_KEY" in capsys.readouterr().out


def test_dominio_verificado_e_envio(monkeypatch, capsys):
    monkeypatch.setattr(settings, "resend_api_key", "re_teste")
    monkeypatch.setattr(settings, "email_remetente", "METVO <nao-responda@metvo.com.br>")
    with patch("resend.Domains.list", return_value={"data": [{"name": "metvo.com.br", "status": "verified"}]}), \
         patch("resend.Emails.send", return_value={"id": "abc"}) as envio:
        assert cli.testar_email("voce@metvo.com.br") == 0
    saida = capsys.readouterr().out
    assert "metvo.com.br no Resend: verified" in saida and "id abc" in saida
    assert envio.call_args.args[0]["from"] == "METVO <nao-responda@metvo.com.br>"


def test_remetente_de_teste_e_dominio_pendente_avisam(monkeypatch, capsys):
    monkeypatch.setattr(settings, "resend_api_key", "re_teste")
    monkeypatch.setattr(settings, "email_remetente", "METVO <onboarding@resend.dev>")
    with patch("resend.Domains.list", return_value={"data": []}), patch("resend.Emails.send", return_value={"id": "x"}):
        cli.testar_email("voce@metvo.com.br")
    assert "só entrega para o dono da conta" in capsys.readouterr().out

    monkeypatch.setattr(settings, "email_remetente", "METVO <nao-responda@metvo.com.br>")
    with patch("resend.Domains.list", return_value={"data": [{"name": "metvo.com.br", "status": "pending"}]}), \
         patch("resend.Emails.send", side_effect=Exception("domain is not verified")):
        assert cli.testar_email("voce@metvo.com.br") == 1
    saida = capsys.readouterr().out
    assert "ainda não verificado" in saida and "FALHOU: domain is not verified" in saida

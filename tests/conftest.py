import os
import shutil
import tempfile

# Configuração precisa existir ANTES de importar a aplicação.
# Padrão: SQLite em memória (rápido, some ao fim da execução; chaves estrangeiras ligadas em app/database.py).
# Use TEST_DATABASE_URL para rodar contra um Postgres descartável (NUNCA o banco real: as tabelas são apagadas).
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite://")
os.environ["SECRET_KEY"] = "chave-de-teste-" + "x" * 40
os.environ["COOKIE_SECURE"] = "false"  # o TestClient usa http://
os.environ["AMBIENTE"] = "dev"
os.environ["VERIFICAR_SENHAS_VAZADAS"] = "false"  # nenhum teste acessa a internet
os.environ["EXIGIR_2FA_ADMIN"] = "false"
os.environ["LOG_ARQUIVO"] = ""  # os testes não escrevem em logs/pmo.log
os.environ["LOG_ARQUIVO_TRABALHADOR"] = ""
os.environ["LOG_ARQUIVO_LIMPEZA"] = ""
os.environ["LOG_ARQUIVO_BACKUP"] = ""
os.environ["ANEXOS_DIR"] = tempfile.mkdtemp(prefix="pmo-anexos-teste-")  # apagada no fim da sessão
os.environ["BACKUP_DIR"] = ""  # o vigia não cobra backup nos testes (tests/test_backup.py liga)
os.environ["LIMITES_BACKEND"] = "memoria"  # tests/test_limites_redis.py testa o Redis
# Integrações externas DESLIGADAS, mesmo com chaves no .env: os testes nunca mandam e-mail (Resend),
# nunca gastam tokens (Groq) nem falam com o Clerk. Quem testa uma integração liga com monkeypatch.
# Validade máxima: num notebook na bateria o Mac pode dormir no meio da suíte e o token de 15 min
# venceria entre um passo e outro (aconteceu em 16/11/2026). Os testes de expiração controlam o relógio.
os.environ["ACCESS_TOKEN_MINUTOS"] = "60"
os.environ["RESEND_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["CLERK_EMISSOR"] = ""
os.environ["FILA_SINCRONA"] = "true"  # importação roda na hora (fakeredis): sem Redis nem worker  # ligado só nos testes de 2FA (test_dois_fatores.py)

from typing import Callable, Dict, Optional  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Empresa, PapelUsuario, Usuario  # noqa: E402
from app import presenca  # noqa: E402
from app.rate_limit import resetar_todos  # noqa: E402
from app.security import gerar_hash_senha  # noqa: E402

SENHA = "SenhaForte!2026"
EMPRESA_TESTE = 1


@pytest.fixture(autouse=True)
def banco_limpo():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    resetar_todos()
    presenca.limpar()
    # SaaS: todo usuário de teste é da "Empresa de teste" (id 1), sem áreas: cada um só vê os projetos em que é
    # membro (como antes das empresas). Os testes de empresas/áreas criam as suas (tests/test_empresas_areas.py).
    with SessionLocal() as db:
        empresa = Empresa(nome="Empresa de teste", cnpj=None, dominios=["empresa.com.br"])
        db.add(empresa)
        db.commit()
        # Id gerado pelo banco (com id fixo, o Postgres não avançaria a sequência e a próxima empresa colidiria).
        assert empresa.id == EMPRESA_TESTE
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def criar_usuario() -> Callable[..., Usuario]:
    def _criar(email: str, papel: PapelUsuario = PapelUsuario.MEMBRO, ativo: bool = True,
               empresa_id: Optional[int] = EMPRESA_TESTE) -> Usuario:
        with SessionLocal() as db:
            usuario = Usuario(
                email=email, nome=email.split("@")[0], senha_hash=gerar_hash_senha(SENHA),
                papel=papel, ativo=ativo, empresa_id=empresa_id,
            )
            db.add(usuario)
            db.commit()
            return usuario

    return _criar


@pytest.fixture
def login(client) -> Callable[[str], Dict[str, str]]:
    def _login(email: str, senha: str = SENHA) -> Dict[str, str]:
        r = client.post("/auth/login", data={"username": email, "password": senha})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return _login


class _RespostaImportacao:
    """Resposta no formato antigo (síncrono) de POST /projetos/importar, para os testes de PLANILHA."""

    def __init__(self, status_code: int, corpo: dict, headers) -> None:
        self.status_code, self._corpo, self.headers = status_code, corpo, headers
        self.text = str(corpo)

    def json(self) -> dict:
        return self._corpo


def postar_importacao(client, url: str, **kwargs):
    """
    POST /projetos/importar agora responde 202 e processa na fila (síncrona nos testes: o job já
    terminou quando a resposta chega). Converte para o formato antigo: 201 + projeto, ou 422 + erros.
    Os testes da FILA em si (202, andamento, falhas) estão em tests/test_importacao_fila.py.
    """
    r = client.post(url, **kwargs)
    if r.status_code != 202:
        return r
    imp = r.json()
    if imp["status"] == "concluida":
        projeto = client.get(f"/projetos/{imp['projeto_id']}", headers=kwargs.get("headers")).json()
        return _RespostaImportacao(201, {"projeto": projeto, "total_tarefas_importadas": imp["total_linhas"],
                                         "importacao": imp}, r.headers)
    if imp["status"] == "falhou":
        return _RespostaImportacao(422, {"detail": {"mensagem": imp["mensagem"], "erros": imp["erros"]},
                                         "importacao": imp}, r.headers)
    return r


@pytest.fixture(scope="session", autouse=True)
def _pasta_de_anexos_temporaria():
    yield
    shutil.rmtree(os.environ["ANEXOS_DIR"], ignore_errors=True)

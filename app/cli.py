"""
Comandos administrativos.

    python -m app.cli criar-admin --email admin@empresa.com.br --nome "Administrador"
    python -m app.cli limpar-tokens
    python -m app.cli redefinir-senha --email admin@empresa.com.br [--desligar-2fa]
    python -m app.cli gerar-chave-mestra
    python -m app.cli cifrar-arquivos
    python -m app.cli mente-configurar
    python -m app.cli testar-email --para voce@metvo.com.br

`criar-admin` pede a senha no terminal (não fica no histórico do shell).
`redefinir-senha` é a saída para quem esqueceu a senha e não recebe o e-mail de "Esqueci minha senha" (ex.: o único
admin): pede a nova senha no terminal, desbloqueia a conta e derruba as sessões abertas. `--desligar-2fa` também
desliga a verificação em duas etapas (celular perdido); um admin terá de ativá-la de novo ao entrar.
`gerar-chave-mestra` mostra uma CHAVE_MESTRA nova (só no primeiro uso: trocar depois torna os dados ilegíveis).
`cifrar-arquivos` cifra os anexos e modelos de slides gravados antes da cifra (os novos já nascem cifrados).
`mente-configurar` cria (ou atualiza) na Anthropic o agente e o ambiente da mente pensante e mostra os ids para o .env.
`testar-email` manda um e-mail de teste pelo Resend e mostra se o domínio do remetente já está verificado (sem
isso o Resend só entrega para o dono da conta).
`limpar-tokens` apaga refresh tokens vencidos ou revogados — agende para rodar 1x por dia (cron).
"""

import argparse
import getpass
import sys
from datetime import timedelta

from pydantic import ValidationError
from sqlalchemy import delete, or_, select

from app import auditoria, dois_fatores, senhas, services
from app.database import SessionLocal
from app.models import PapelUsuario, ProvedorAuth, RefreshToken, Usuario
from app.schemas import SENHA_MAX, SENHA_MIN, UsuarioCreate
from app.security import agora_utc, gerar_hash_senha

# Tokens revogados são mantidos por um tempo para a detecção de reuso continuar funcionando.
RETENCAO_REVOGADOS = timedelta(days=30)


def criar_admin(email: str, nome: str) -> None:
    senha = getpass.getpass("Senha (mín. 12 caracteres): ")
    if senha != getpass.getpass("Confirme a senha: "):
        sys.exit("As senhas não conferem.")

    try:
        dados = UsuarioCreate(email=email, nome=nome, senha=senha, papel=PapelUsuario.ADMIN)
    except ValidationError as exc:
        sys.exit(f"Dados inválidos:\n{exc}")

    try:
        senhas.validar_senha(senha, dados.email, dados.nome)
    except senhas.SenhaFraca as exc:
        sys.exit(str(exc))

    with SessionLocal() as db:
        if db.scalar(select(Usuario).where(Usuario.email == dados.email)):
            sys.exit("Já existe um usuário com este e-mail.")
        db.add(
            Usuario(
                email=dados.email,
                nome=dados.nome,
                senha_hash=gerar_hash_senha(dados.senha),
                papel=PapelUsuario.ADMIN,
            )
        )
        db.commit()
    print(f"Administrador {dados.email} criado.")


def redefinir_senha(email: str, desligar_2fa: bool) -> None:
    with SessionLocal() as db:
        usuario = db.scalar(select(Usuario).where(Usuario.email == email.strip().lower()))
        if usuario is None:
            sys.exit("Nenhum usuário com este e-mail.")
        if usuario.provedor_auth != ProvedorAuth.LOCAL:
            sys.exit("Este usuário entra pelo Clerk: a senha é trocada lá.")
        senha = getpass.getpass("Nova senha (mín. 12 caracteres): ")
        if senha != getpass.getpass("Confirme a nova senha: "):
            sys.exit("As senhas não conferem.")
        if not SENHA_MIN <= len(senha) <= SENHA_MAX:
            sys.exit(f"A senha precisa ter de {SENHA_MIN} a {SENHA_MAX} caracteres.")
        try:
            senhas.validar_senha(senha, usuario.email, usuario.nome)
        except senhas.SenhaFraca as exc:
            sys.exit(str(exc))
        usuario.senha_hash = gerar_hash_senha(senha)
        usuario.trocar_senha = False
        usuario.tentativas_falhas, usuario.bloqueado_ate = 0, None
        if desligar_2fa and usuario.totp_ativo:
            dois_fatores.desativar(db, usuario)
        services.derrubar_sessoes(db, usuario)
        auditoria.registrar(db, "usuario.senha_redefinida_cli", "usuario", usuario.id,
                            detalhes={"email": usuario.email, "2fa_desligado": desligar_2fa})
        db.commit()
        avisos = " A verificação em duas etapas foi desligada." if desligar_2fa else (
            " A verificação em duas etapas continua ativa: tenha o app autenticador à mão." if usuario.totp_ativo else "")
    print(f"Senha de {email} redefinida.{avisos}")


def limpar_tokens() -> None:
    agora = agora_utc()
    with SessionLocal() as db:
        resultado = db.execute(
            delete(RefreshToken).where(
                or_(
                    RefreshToken.expira_em < agora,
                    RefreshToken.revogado_em < agora - RETENCAO_REVOGADOS,
                )
            )
        )
        db.commit()
    print(f"{resultado.rowcount} refresh token(s) removido(s).")


def cifrar_arquivos() -> None:
    """Anexos e modelos de slides de antes da cifra: cada um com a chave da empresa dele."""
    from app import anexos, cifra, modelos_pptx
    from app.models import AnexoTarefa, ModeloApresentacao, Projeto

    cifrados = 0
    with SessionLocal() as db:
        empresas = dict(db.execute(select(Projeto.id, Projeto.empresa_id)).all())
        for projeto_id, chave in db.execute(select(AnexoTarefa.projeto_id, AnexoTarefa.chave)):
            arquivo = anexos.caminho(projeto_id, chave)
            if arquivo.is_file() and cifra.cifrar_arquivo_no_lugar(arquivo, empresas.get(projeto_id)):
                cifrados += 1
        for empresa_id, chave in db.execute(select(ModeloApresentacao.empresa_id, ModeloApresentacao.chave)):
            arquivo = modelos_pptx.caminho(chave)
            if arquivo.is_file() and cifra.cifrar_arquivo_no_lugar(arquivo, empresa_id):
                cifrados += 1
    print(f"{cifrados} arquivo(s) cifrado(s).")


def testar_email(destinatario: str) -> int:
    import resend

    from app.config import settings

    if not settings.resend_api_key:
        print("RESEND_API_KEY não configurada: nenhum e-mail sai.")
        return 1
    remetente = settings.email_remetente
    dominio = remetente.rsplit("@", 1)[-1].strip(" >").lower()
    print(f"Remetente: {remetente}")
    if dominio == "resend.dev":
        print("AVISO: remetente de teste do Resend (resend.dev). Ele só entrega para o dono da conta do Resend. "
              "Verifique o seu domínio no Resend e troque EMAIL_REMETENTE (ex.: METVO <nao-responda@metvo.com.br>).")
    resend.api_key = settings.resend_api_key
    try:
        dominios = resend.Domains.list().get("data", [])
        situacao = next((d.get("status") for d in dominios if d.get("name", "").lower() == dominio), None)
        if situacao:
            print(f"Domínio {dominio} no Resend: {situacao}" + ("" if situacao == "verified" else
                  " (ainda não verificado: confira os registros DNS que o Resend mostra)"))
        elif dominio != "resend.dev":
            print(f"Domínio {dominio} não está cadastrado no Resend: adicione em resend.com/domains.")
    except Exception as exc:  # chave só de envio não pode listar domínios: segue para o envio
        print(f"(Não deu para conferir o domínio: {getattr(exc, 'message', exc)})")
    try:
        resposta = resend.Emails.send({
            "from": remetente, "to": [destinatario], "subject": "Teste de e-mail do METVO",
            "text": "Se você recebeu esta mensagem, o envio de e-mails do METVO está funcionando.",
            "html": "<p>Se você recebeu esta mensagem, o envio de e-mails do METVO está funcionando.</p>",
        })
    except Exception as exc:
        print(f"FALHOU: {getattr(exc, 'message', exc)}")
        return 1
    print(f"Enviado (id {resposta.get('id')}). Confira a caixa de entrada (e o spam) de {destinatario}.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="python3 -m app.cli")
    sub = parser.add_subparsers(dest="comando", required=True)
    admin = sub.add_parser("criar-admin", help="Cria um usuário administrador")
    admin.add_argument("--email", required=True)
    admin.add_argument("--nome", required=True)
    sub.add_parser("limpar-tokens", help="Remove refresh tokens vencidos/revogados")
    redefinir = sub.add_parser("redefinir-senha", help="Define uma nova senha (pedida no terminal) para um usuário")
    redefinir.add_argument("--email", required=True)
    redefinir.add_argument("--desligar-2fa", action="store_true", help="Também desliga a verificação em duas etapas")
    sub.add_parser("gerar-chave-mestra", help="Mostra uma CHAVE_MESTRA nova para o .env (só no primeiro uso)")
    sub.add_parser("cifrar-arquivos", help="Cifra os anexos e modelos gravados antes da cifra")
    sub.add_parser("mente-configurar", help="Cria/atualiza o agente e o ambiente da mente pensante (Claude)")
    sub.add_parser("baixar-geoip", help="Baixa agora a base de localização por IP do mapa da central (DB-IP Lite)")
    teste = sub.add_parser("testar-email", help="Manda um e-mail de teste e confere o domínio no Resend")
    teste.add_argument("--para", required=True)

    args = parser.parse_args()
    if args.comando == "criar-admin":
        criar_admin(args.email, args.nome)
    elif args.comando == "redefinir-senha":
        redefinir_senha(args.email, args.desligar_2fa)
    elif args.comando == "limpar-tokens":
        limpar_tokens()
    elif args.comando == "gerar-chave-mestra":
        from app.cifra import gerar_chave_mestra

        print(gerar_chave_mestra())
    elif args.comando == "testar-email":
        sys.exit(testar_email(args.para))
    elif args.comando == "cifrar-arquivos":
        cifrar_arquivos()
    elif args.comando == "baixar-geoip":
        from app import geoip

        try:
            caminho = geoip.baixar_base()
        except geoip.FalhaGeoip as exc:
            sys.exit(f"Não baixou: {exc}")
        print(f"Base gravada em {caminho}. A API passa a usar em até 10 minutos, sem reiniciar.")
    elif args.comando == "mente-configurar":
        from app import mente

        try:
            ids = mente.configurar()
        except mente.MenteIndisponivel as exc:
            sys.exit(str(exc))
        print("Pronto. Coloque (ou confira) no .env e reinicie a API:")
        for chave, valor in ids.items():
            print(f"{chave}={valor}")


if __name__ == "__main__":
    main()

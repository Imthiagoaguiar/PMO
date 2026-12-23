"""
E-mails transacionais com o Resend.

Roda como BackgroundTask DEPOIS da resposta: o e-mail nunca atrasa nem derruba a criação
do projeto. Falhas vão só para o log.
"""

import html
import logging

import resend

from app.config import settings

logger = logging.getLogger(__name__)


def _linha_unica(texto: str) -> str:
    # Quebras de linha no assunto não têm uso legítimo (e já foram vetor de injeção de cabeçalho).
    return " ".join(texto.split())


def _enviar(destinatario: str, assunto: str, corpo_html: str, corpo_texto: str, tipo: str) -> bool:
    if not settings.resend_api_key:
        logger.info("RESEND_API_KEY não configurada: e-mail de %s não enviado", tipo)
        return False
    resend.api_key = settings.resend_api_key
    try:
        resend.Emails.send({
            "from": settings.email_remetente,
            "to": [destinatario],
            "subject": _linha_unica(assunto),
            "html": corpo_html,
            "text": corpo_texto,
        })
    except resend.exceptions.ResendError as exc:
        # Inclui falhas de rede: o SDK converte erros do requests em ResendError.
        logger.error("Resend recusou o e-mail de %s (%s): %s", tipo, exc.code, exc.message)
        return False
    except Exception:
        logger.exception("Falha inesperada ao enviar e-mail de %s pelo Resend", tipo)
        return False
    return True


def enviar_projeto_iniciado(destinatario: str, nome_destinatario: str, nome_projeto: str) -> bool:
    nome = _linha_unica(nome_projeto)
    # O nome do projeto é digitado pelo usuário: escapa antes de pôr no HTML.
    nome_html, pessoa_html = html.escape(nome), html.escape(_linha_unica(nome_destinatario))
    return _enviar(
        destinatario,
        f"O Projeto {nome} foi iniciado com sucesso",
        f"<p>Olá, {pessoa_html}.</p>"
        f"<p>O Projeto <strong>{nome_html}</strong> foi iniciado com sucesso, "
        "já com as 5 fases do Waterfall.</p>",
        f"Olá, {nome_destinatario}.\n\nO Projeto {nome} foi iniciado com sucesso.",
        "projeto iniciado",
    )


def enviar_redefinicao_senha(destinatario: str, nome_destinatario: str, link: str) -> bool:
    """O link vale por pouco tempo e uma vez só; quem não pediu pode ignorar (a senha não muda)."""
    if not settings.resend_api_key and settings.ambiente == "dev":
        # Sem e-mail configurado, em desenvolvimento, o link sai no log para dar para testar.
        # Em produção, NUNCA: o log não pode virar um jeito de entrar na conta de alguém.
        logger.warning("RESEND_API_KEY não configurada (dev): link de redefinição de senha: %s", link)
        return False
    minutos = settings.redefinicao_senha_minutos
    pessoa_html, link_html = html.escape(_linha_unica(nome_destinatario)), html.escape(link, quote=True)
    return _enviar(
        destinatario,
        "Redefinição de senha do METVO",
        f"<p>Olá, {pessoa_html}.</p>"
        "<p>Recebemos um pedido para redefinir a sua senha do METVO.</p>"
        f'<p><a href="{link_html}">Criar uma nova senha</a></p>'
        f"<p>O link vale por {minutos} minutos e só pode ser usado uma vez. "
        "Se você não pediu, ignore este e-mail: a sua senha continua a mesma.</p>",
        f"Olá, {nome_destinatario}.\n\nRecebemos um pedido para redefinir a sua senha do METVO.\n"
        f"Crie uma nova senha em: {link}\n\nO link vale por {minutos} minutos e só pode ser usado uma vez. "
        "Se você não pediu, ignore este e-mail: a sua senha continua a mesma.",
        "redefinição de senha",
    )


def enviar_conta_pendente(destinatario: str, nome_destinatario: str, nome_pessoa: str, email_pessoa: str) -> bool:
    """Para o TI/RH da empresa: alguém pediu uma conta e espera a aprovação."""
    link = f"{settings.url_do_front}/acessos"
    pessoa_html, quem_html = html.escape(_linha_unica(nome_destinatario)), html.escape(_linha_unica(nome_pessoa))
    email_html = html.escape(_linha_unica(email_pessoa))
    return _enviar(
        destinatario,
        "METVO: conta nova esperando aprovação",
        f"<p>Olá, {pessoa_html}.</p><p><strong>{quem_html}</strong> ({email_html}) pediu acesso ao METVO da sua empresa.</p>"
        f'<p><a href="{html.escape(link, quote=True)}">Aprovar ou recusar</a></p>'
        "<p>Só aprove quem você reconhece como funcionário da empresa.</p>",
        f"Olá, {nome_destinatario}.\n\n{nome_pessoa} ({email_pessoa}) pediu acesso ao METVO da sua empresa.\n"
        f"Aprove ou recuse em: {link}\n\nSó aprove quem você reconhece como funcionário da empresa.",
        "conta pendente",
    )


def enviar_conta_aprovada(destinatario: str, nome_destinatario: str) -> bool:
    link = f"{settings.url_do_front}/login"
    pessoa_html = html.escape(_linha_unica(nome_destinatario))
    return _enviar(
        destinatario,
        "METVO: sua conta foi aprovada",
        f"<p>Olá, {pessoa_html}.</p><p>O TI/RH da sua empresa aprovou o seu acesso ao METVO.</p>"
        f'<p><a href="{html.escape(link, quote=True)}">Entrar</a></p>',
        f"Olá, {nome_destinatario}.\n\nO TI/RH da sua empresa aprovou o seu acesso ao METVO.\nEntre em: {link}",
        "conta aprovada",
    )


def enviar_empresa_pendente(destinatario: str, nome_destinatario: str, nome_empresa: str, nome_plano: str) -> bool:
    """Para o operador da plataforma: uma empresa se cadastrou pelo site e espera a ativação."""
    link = f"{settings.url_do_front}/empresas"
    pessoa_html, empresa_html = html.escape(_linha_unica(nome_destinatario)), html.escape(_linha_unica(nome_empresa))
    plano_html = html.escape(_linha_unica(nome_plano))
    return _enviar(
        destinatario,
        "METVO: empresa nova esperando ativação",
        f"<p>Olá, {pessoa_html}.</p><p><strong>{empresa_html}</strong> se cadastrou pelo site no plano {plano_html}.</p>"
        f'<p><a href="{html.escape(link, quote=True)}">Conferir e ativar</a></p>',
        f"Olá, {nome_destinatario}.\n\n{nome_empresa} se cadastrou pelo site no plano {nome_plano}.\n"
        f"Confira e ative em: {link}",
        "empresa pendente",
    )


def enviar_empresa_ativada(destinatario: str, nome_destinatario: str, nome_empresa: str) -> bool:
    """Para o TI/RH da empresa: o acesso foi ativado; já dá para entrar e aprovar os colegas."""
    link = f"{settings.url_do_front}/login"
    pessoa_html, empresa_html = html.escape(_linha_unica(nome_destinatario)), html.escape(_linha_unica(nome_empresa))
    return _enviar(
        destinatario,
        "METVO: o acesso da sua empresa foi ativado",
        f"<p>Olá, {pessoa_html}.</p><p>O METVO da <strong>{empresa_html}</strong> está ativo. Entre com o seu e-mail e "
        "senha. Os colegas pedem conta pela tela de cadastro do sistema, com o CNPJ da empresa, e você aprova.</p>"
        f'<p><a href="{html.escape(link, quote=True)}">Entrar</a></p>',
        f"Olá, {nome_destinatario}.\n\nO METVO da {nome_empresa} está ativo. Entre com o seu e-mail e senha.\n"
        "Os colegas pedem conta pela tela de cadastro do sistema, com o CNPJ da empresa, e você aprova.\n"
        f"Entre em: {link}",
        "empresa ativada",
    )


def enviar_lembrete_atrasadas(destinatario: str, nome_destinatario: str, tarefas: list) -> bool:
    """
    Um e-mail com TODAS as tarefas atrasadas da pessoa (lista de dicts: tarefa, projeto, prazo, dias,
    percentual). Textos digitados por usuários (tarefa, projeto) vão escapados no HTML.
    """
    from app.config import settings as _s

    quantidade = len(tarefas)
    link = f"{_s.url_do_front}/minhas-tarefas"
    pessoa = _linha_unica(nome_destinatario)
    linhas_html = "".join(
        f"<tr><td>{html.escape(_linha_unica(t['tarefa']))}</td><td>{html.escape(_linha_unica(t['projeto']))}</td>"
        f"<td>{t['prazo']:%d/%m/%Y}</td><td style='color:#b91c1c'>{t['dias']} dia(s)</td><td>{t['percentual']}%</td></tr>"
        for t in tarefas[:50]
    )
    linhas_texto = "\n".join(
        f"- {_linha_unica(t['tarefa'])} ({_linha_unica(t['projeto'])}): prazo {t['prazo']:%d/%m/%Y}, "
        f"{t['dias']} dia(s) de atraso, {t['percentual']}%"
        for t in tarefas[:50]
    )
    mais = f"<p>…e mais {quantidade - 50} tarefa(s).</p>" if quantidade > 50 else ""
    rodape = ("Você recebe este lembrete a cada 4 horas em dias úteis enquanto houver tarefas atrasadas. "
              "Para pausar por um dia: no METVO, menu do seu nome → Silenciar lembretes.")
    return _enviar(
        destinatario,
        f"METVO: você tem {quantidade} tarefa(s) atrasada(s)",
        f"<p>Olá, {html.escape(pessoa)}.</p><p>Estas tarefas sob sua responsabilidade passaram do prazo:</p>"
        "<table cellpadding='6' style='border-collapse:collapse'><tr><th align='left'>Tarefa</th>"
        "<th align='left'>Projeto</th><th align='left'>Prazo</th><th align='left'>Atraso</th><th align='left'>Feito</th></tr>"
        f"{linhas_html}</table>{mais}"
        f'<p><a href="{html.escape(link, quote=True)}">Abrir minhas tarefas</a></p><p style="color:#64748b">{rodape}</p>',
        f"Olá, {pessoa}.\n\nEstas tarefas sob sua responsabilidade passaram do prazo:\n{linhas_texto}\n\n"
        f"Abrir minhas tarefas: {link}\n\n{rodape}",
        "lembrete de tarefas atrasadas",
    )

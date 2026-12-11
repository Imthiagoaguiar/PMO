"""
Dados dos testes de navegador (frontend/e2e). Roda num banco DESCARTÁVEL criado pelo scripts/e2e.sh.
Recusa rodar se o banco não for o SQLite temporário do E2E: nunca semeia o banco de verdade.
"""

import os
from datetime import date
import sys

from app.database import Base, SessionLocal, engine
from app.models import Area, Empresa, PapelProjeto, PapelUsuario, ProjetoMembro, Tarefa, Usuario
from app.security import gerar_hash_senha
from app import services

SENHA = "Ponte-Azul-Gaveta-2919"

if not os.environ.get("DATABASE_URL", "").startswith("sqlite:///") or "e2e" not in os.environ["DATABASE_URL"]:
    sys.exit("semear_e2e.py só roda no banco temporário do E2E (scripts/e2e.sh)")



def _central_de_demonstracao(db, empresa, pessoas):
    """
    Central de suporte (central.spec.ts): pessoas online e bugs com IP público e cidade. No E2E tudo vem de localhost
    (sem cidade), então o mapa ganha pontos semeados. `fim` no futuro: continuam "ao vivo" a suíte toda.
    """
    from datetime import timedelta

    from app.models import Bug, MensagemSac, Ocorrencia, Presenca
    from app.security import agora_utc

    norte = Empresa(nome="Comercial Norte", cnpj="45555666000144", dominios=["norte.com"])
    db.add(norte)
    db.flush()
    daqui_a_pouco = agora_utc() + timedelta(hours=2)
    for pessoa, (cidade, estado, lat, lon, ip) in zip(pessoas, [("São Paulo", "São Paulo", -23.5558, -46.6396, "177.71.207.1"),
                                                                ("São Paulo", "São Paulo", -23.5558, -46.6396, "177.71.207.1"),
                                                                ("Rio de Janeiro", "Rio de Janeiro", -22.9068, -43.1729, "189.40.2.2")]):
        db.add(Presenca(usuario_id=pessoa.id, empresa_id=empresa.id, inicio=agora_utc() - timedelta(minutes=47),
                        fim=daqui_a_pouco, ip=ip, cidade=cidade, estado=estado, pais="BR", latitude=lat, longitude=lon))
    bug = Bug(assinatura="demo-exportar", origem="servidor", tipo="KeyError", titulo="KeyError: GET /projetos/{projeto_id}/exportar",
              onde="app/services.py:612 em exportar_planilha: linha[\"pilar\"]", ocorrencias=7, ultima_versao="1.0.0",
              pilha=["app/routers/projetos.py:470 em exportar_projeto: return services.exportar_planilha(db, projeto)",
                     "app/services.py:612 em exportar_planilha: linha[\"pilar\"]"])
    db.add(bug)
    db.flush()
    for dona, cidade, estado, lat, lon, ip in ((norte, "Recife", "Pernambuco", -8.0476, -34.877, "200.150.1.9"),
                                               (empresa, "Campinas", "São Paulo", -22.9056, -47.0608, "177.71.10.20")):
        db.add(Ocorrencia(empresa_id=dona.id, bug_id=bug.id, origem="servidor", tipo="KeyError", mensagem=bug.titulo,
                          rota="/projetos/{projeto_id}/exportar", versao="1.0.0", ip=ip, cidade=cidade, estado=estado, pais="BR",
                          latitude=lat, longitude=lon))
    db.add(MensagemSac(remetente="desconhecido@gmail.com", assunto="Não consigo entrar",
                       texto="Bom dia, não consigo entrar no sistema desde ontem."))


Base.metadata.create_all(engine)
with SessionLocal() as db:
    hash_ = gerar_hash_senha(SENHA)
    # SaaS: todos na "Empresa E2E" (CNPJ válido, domínio e2e.com). Sem áreas para os de sempre: cada um só vê
    # os projetos em que é membro. A área "PMO de Teste" é do teste de cadastro/aprovação (acessos.spec.ts).
    empresa = Empresa(nome="Empresa E2E", cnpj="11222333000181", dominios=["e2e.com"])
    empresa.areas = [Area(nome="PMO de Teste")]
    db.add(empresa)
    db.flush()
    gil = Usuario(email="gerente@e2e.com", nome="Gil Gerente", senha_hash=hash_, papel=PapelUsuario.GERENTE)
    eva = Usuario(email="editora@e2e.com", nome="Eva Editora", senha_hash=hash_, papel=PapelUsuario.MEMBRO)
    lia = Usuario(email="leitora@e2e.com", nome="Lia Leitora", senha_hash=hash_, papel=PapelUsuario.MEMBRO)
    # Só para o teste de "Esqueci minha senha" (ele troca a senha dela; os outros testes não a usam).
    rui = Usuario(email="esqueceu@e2e.com", nome="Rui Esquecido", senha_hash=hash_, papel=PapelUsuario.MEMBRO)
    # Admin só para a varredura das telas de administração (Usuários, Auditoria, Vigia).
    ana = Usuario(email="admin@e2e.com", nome="Ana Admin", senha_hash=hash_, papel=PapelUsuario.ADMIN)
    # TI/RH da empresa: aprova as contas criadas pelo cadastro (não vê projetos).
    rh = Usuario(email="rh@e2e.com", nome="Rita RH", senha_hash=hash_, papel=PapelUsuario.ACESSOS)
    for u in (gil, eva, lia, rui, ana, rh):
        u.empresa_id = empresa.id
    db.add_all([gil, eva, lia, rui, ana, rh])
    db.flush()
    projeto = services.criar_projeto_com_fases(db, gil, "Implantação ERP", prazo_final=date(2027, 12, 31))
    db.flush()
    projeto.membros += [ProjetoMembro(usuario=eva, papel=PapelProjeto.EDITOR),
                        ProjetoMembro(usuario=lia, papel=PapelProjeto.VISUALIZADOR)]
    projeto.fases[0].tarefas += [Tarefa(descricao="Termo de Abertura"), Tarefa(descricao="Tarefa de concorrência")]
    # Segundo projeto do Gil: para trocar de projeto pelo painel lateral. Sem prazo final, como os projetos de
    # antes do prazo existir (mostra o aviso "ainda não tem prazo final").
    services.criar_projeto_com_fases(db, gil, "Expansão da Filial")
    _central_de_demonstracao(db, empresa, [gil, eva, lia])
    db.commit()
print("E2E: banco semeado (Gil gerente, Eva editora, Lia leitora; projetos Implantação ERP e Expansão da Filial)")

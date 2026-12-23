# METVO

Gestão de projetos, da ideia à entrega (PMO para projetos Waterfall). Paleta Ocean Blue (#1F4B5D), Aqua (#68CFEB), Soft White (#FAFAFA) e Charcoal (#1F1E19), no sistema, no PDF e no
PowerPoint (as variáveis ficam em `frontend/src/index.css`); a logo são dois blocos animados, "Medida" (na cor do texto) e "Estratégia" (Aqua) (`frontend/src/components/Logo.tsx`, `frontend/public/favicon.svg`; o site repete a regra em `site/src/style.css`).
Os nomes técnicos continuam `pmo` (pasta, pacote do front, serviços `com.pmo.*`): trocar só a marca não exige migrar nada.
O produto se chamava OMPY: o nome antigo ficou só nos identificadores da criptografia (`app/cifra.py`), que não podem
mudar sem deixar os arquivos e campos já cifrados ilegíveis.

- `app/` — API: FastAPI + SQLAlchemy (PostgreSQL) + Pandas
- `frontend/` — React + TypeScript (Vite, Tailwind, shadcn/ui, TanStack Query)

- Projetos criados manualmente, por planilha (.xlsx/.csv) ou com sugestão de escopo por IA (Groq).
- **Fases editáveis**: o projeto nasce com as 5 do Waterfall (Iniciação... Encerramento) ou em branco; o editor renomeia,
  reordena, exclui (escolhendo para onde vão as tarefas) e cria fases, e decide se o projeto segue a ordem delas.
  A planilha aceita fases próprias (criadas na ordem em que aparecem).
- **Dependências entre tarefas**: "B só começa depois que A terminar" ou "C só termina depois de A". O sistema bloqueia
  o avanço que quebraria a regra, recusa ciclos e empurra as datas das sucessoras (dias úteis, em cascata).
  Ao criar uma tarefa, o campo **"Depende de"** já liga as duas: o início da nova vira o dia útil seguinte ao término
  da outra (a duração em dias úteis conta dali). Um início informado antes disso é empurrado; um mais tarde fica.
  Ligar a dependência numa tarefa que ainda não tem início também preenche o início do mesmo jeito.
- **SaaS com empresas isoladas** (plano A de privacidade, fase 1):
  - Cada **empresa** (CNPJ + domínios de e-mail) é isolada: ninguém vê nada de outra empresa.
  - Dentro dela, **áreas** (ex.: PMO de TI, PMO de ADM): quem é de uma área vê os projetos dela (sem ser membro, como
    visualizador); projetos de outra área, só se for convidado. Uma pessoa pode estar em várias áreas.
  - Cargos: **PMO** (cria projetos nas suas áreas), **membro** e **TI/RH** (portal **Acessos**: aprova contas, cria
    áreas, define cargos, desativa quem sai; não vê projetos). Não existe "admin da empresa" que vê tudo.
  - **Cadastro**: a pessoa informa o CNPJ e o e-mail do domínio da empresa; a conta fica pendente até o TI/RH aprovar.
  - **Cadastro da empresa pelo site** (`site/cadastro.html`): o responsável informa a empresa, o CNPJ, o plano (Essencial) e cria a
    conta com o e-mail da empresa (e-mail pessoal, como Gmail, é recusado: o domínio é o que liga os colegas à empresa).
    Ele vira o TI/RH dela. A empresa fica **aguardando ativação**: ninguém dela entra até o operador clicar em
    "Ativar empresa" em **Empresas** (o TI/RH recebe um e-mail). Mesmo CNPJ ou domínio de outra empresa: recusado.
  - **Planos** (`app/planos.py`, o único lugar com nomes, limites e preços; o site lê em `GET /auth/planos`):
    Essencial (até 20 pessoas com acesso, R$ 899,90 por mês) e Empresarial (sem limite, **sob consulta**: no site
    aparece "Fale com a gente", não se cadastra pelo formulário e o operador põe a empresa nesse plano no painel).
    Todas as funções em todos. Criar, aprovar ou
    reativar alguém além do limite é recusado (pedido pendente e conta desativada não ocupam vaga). Empresas de antes
    dos planos e as criadas no painel ficam no Empresarial. O operador troca o plano em **Empresas**.
  - **Login:** e-mail e senha. O sistema descobre a empresa e o plano pelo login (`GET /auth/me` traz `empresa`).
    Empresa aguardando ativação ou suspensa não entra (a mensagem só aparece para quem acertou a senha), e suspender
    uma empresa derruba na hora as sessões de todo mundo dela.
  - **Operador da plataforma** (papel admin): cadastra as empresas em **Empresas** e cria as primeiras contas com senha
    provisória (troca obrigatória). Por enquanto ainda vê todos os projetos; a fase 2 tira esse acesso.
  - Dados de antes das empresas ficaram em "Minha empresa", área "Geral" (migração `6bd353ebf51d`).
- Login próprio (JWT + refresh token em cookie httpOnly) ou Clerk; em cada projeto, editor ou visualizador. O visualizador vê o cronograma e só as partes que o editor liberar em
  "Membros e histórico" → "O que os visualizadores podem ver" (padrão: pilares e linha do tempo; comentários, orçamento,
  Curva S, gargalos, arquivos, membros e histórico só se liberados). A regra vale na API e nas exportações (Excel, PDF,
  PowerPoint): sem o orçamento liberado, nem o financeiro dos pilares e da Curva S aparece.
- Importação de planilhas de até 100 mil linhas em segundo plano (fila Redis + RQ), com progresso ao vivo.
- Auditoria, limite de requisições, exportação para Excel organizada em abas: **Resumo** (dados do projeto, prazo
  final e folga, avanço, tarefas por situação e índice das abas), **Cronograma** (reimportável, com dias úteis,
  situação, dias de atraso, "depende de" e data de conclusão), **Fases**, **Responsáveis**, **Dependências**,
  **Pilares**, **Marcos**, **Prazo final** (mudanças e motivos), **Equipe**, **Comentários** e as abas financeiras
  (resumo CAPEX/OPEX, itens, mês a mês, orçado por mês e lançamentos). Cabeçalho na cor do sistema, fixo e com filtro;
  cada aba só sai se a pessoa puder ver aquela parte do projeto. Cálculo de prazos em dias úteis (Brasil API) e e-mails de projeto criado e de redefinição de senha (Resend).
- **Pilares** (TI, Suprimentos, CAPEX, Pessoas... e outros criados pelo editor): cada tarefa pode pertencer a um pilar;
  o andamento do pilar vem das tarefas, com farol (verde/amarelo/vermelho), texto de situação e orçado x realizado.
- **Linha do tempo com marcos**: pins, bandeiras, formas geométricas e períodos (ex.: pré-entrega, go-live,
  congelamento), com cor e descrição; o editor arrasta o marco para mudar a data. Eixo com meses e **semanas**
  (toda segunda-feira, com as linhas atravessando o gráfico); projetos longos rolam de lado.
- **Orçamento**: itens (CAPEX/OPEX, pilar) com o orçado **total ou mês a mês** (cada item nos meses em que vai gastar)
  e lançamentos **realizados** (com data, documento e estorno) e **projetados** (gastos futuros, numa lista própria:
  não entram no realizado, somam na **previsão final = realizado + projetado** e são confirmados quando acontecem).
  - Gasto que deixa o item acima do orçado exige a **justificativa** ("por que está estourando?"), que aparece no
    item, nos alertas, no histórico e no Excel.
  - No lápis do item dá para corrigir o **valor gasto**: o sistema lança um ajuste com a diferença (fica no histórico).
  - Quadro **CAPEX x OPEX** (orçado, realizado, projetado, previsão e saldo), alertas, gráficos (curva acumulada com
    planejado mês a mês e previsto; orçado x realizado por item, categoria ou pilar) e exportação para Excel.
  - Pilar com itens passa a usar esse financeiro.
- **Trocar de projeto** pelo painel lateral (busca, status e andamento de cada um), sem voltar à lista: o outro
  projeto abre na mesma aba (a aba fica no endereço, ex.: `?aba=orcamento`).
- **Andamento por botões** (0, 25, 50, 75 e 100%, com campo manual para outro valor) no diálogo da tarefa e direto
  na linha do cronograma, clicando na barra.
- **Anexos nas tarefas** (até 25 MB cada, 2 GB por projeto; programas e scripts recusados) e a aba **Arquivos** com o
  histórico de todos os arquivos do projeto, inclusive de tarefas já excluídas. Os arquivos entram no backup.
- **Gargalos**: dias de atraso acumulados por pessoa, área (pilar) e fase, pontualidade e as tarefas mais atrasadas.
- **Curva S** (aba própria): planejado x realizado acumulados semana a semana, **física** (% do cronograma, com as
  tarefas longas pesando mais; o realizado sai do histórico de andamento) e **financeira** (o orçado distribuído pela
  curva planejada x os lançamentos), com desvio em pontos e IDP (índice de desempenho de prazo).
- **Feedback de pessoas e áreas** (aba visível só para o dono do projeto e administradores): pontos fortes e pontos a
  melhorar calculados por regras a partir do cronograma (pontualidade, entregas antecipadas, atrasos em aberto,
  retrabalho, tarefas sem prazo, sobrecarga), sempre comparando com a média do projeto e só julgando com pelo menos
  3 entregas. Botão opcional "Sugerir texto com IA" (Groq), que recebe só os números, sem nomes nem títulos de tarefas.
- **Tempo de conclusão** (ao lado do feedback): quantos dias úteis cada pessoa levou para concluir cada tarefa, da
  primeira vez que ela saiu de 0% (histórico) até chegar a 100%, e a média, a mediana e o real x planejado da pessoa e
  do projeto. Sem registro de quando começou (inclusive quem pulou de 0% direto para 100%), conta do início planejado e
  marca com *. A frase de comparação usa o planejado das próprias tarefas e só aparece a partir de 3 concluídas. O dono
  e os administradores veem todos; cada editor vê só os próprios números ("Meu tempo"). `GET /projetos/{id}/tempos`.
- **Prazo final do projeto**: obrigatório ao criar (manual, IA ou planilha) e nunca antes do início. Pode mudar
  durante o projeto, mas só pelo PMO que o criou (enquanto tiver o cargo; o admin só na fase de testes) e sempre
  com motivo. Cada mudança fica registrada (quem, quando, de quanto para quanto e por quê, com o motivo cifrado) e
  marcada na linha do tempo: bandeira no prazo atual, os prazos anteriores apagados e a lista das mudanças. O
  cabeçalho e o indicador "Prazo previsto" avisam quando o cronograma termina depois do prazo. Projetos criados antes
  disso aparecem com o aviso "ainda não tem prazo final" até o dono definir (a primeira definição não pede motivo).
  `GET`/`PUT /projetos/{id}/prazo-final`; quem vê é quem vê a linha do tempo.
- **Modo escuro** (menu do seu nome > **Configurações** > Aparência): Automático, Claro ou Escuro. O automático é o
  padrão e segue o **horário local do computador**: escuro das 18:00 às 06:00, com as duas horas ajustáveis na
  mesma tela, e troca sozinho na hora marcada, sem recarregar. A escolha fica guardada no navegador e vale para
  todas as abas. O tema é aplicado antes de a página aparecer (`frontend/public/tema.js`, arquivo à parte porque a
  política de segurança só aceita scripts do próprio domínio), então não pisca. As prévias dos slides e o QR code
  do 2FA continuam brancos de propósito.
- **Apresentação em PowerPoint** (.pptx) com **montador**: escolha os slides (capa, resumo, curva S, linha do tempo com
  marcos e bandeiras, marcos, pilares, orçamento, gargalos, pontos de atenção), a ordem e os títulos, escreva notas do
  apresentador e slides de texto próprios. Gráficos nativos (editáveis no PowerPoint). O admin pode enviar o **modelo
  da empresa** (.pptx ou .potx, sem macros, até 20 MB): a apresentação sai com o tema, as cores, as fontes e o tamanho
  de slide dele (16:9 ou 4:3). O slide de orçamento traz realizado, projetado, previsão final e CAPEX x OPEX.
- **Lembrete por e-mail** para quem tem tarefa atrasada: um e-mail por pessoa com todas as atrasadas, a cada 4 h,
  só em dias úteis das 8h às 18h. Cada pessoa pode silenciar por 24 h no menu do seu nome.
- **Relatório em PDF** do projeto: resumo e indicadores, pilares, orçamento, linha do tempo (Gantt com marcos),
  histórico e comentários recentes.

## Como rodar (passo a passo)

### 1. Pré-requisitos

| Ferramenta | Versão | macOS (Homebrew) |
|---|---|---|
| Python | 3.11 ou mais nova (o projeto usa **3.14**, ver `.python-version`) | `brew install python@3.14` |
| Node.js | 22 LTS ou mais nova | `brew install node` |
| PostgreSQL | 17 | `brew install postgresql@17 && brew services start postgresql@17` |
| Redis | 7 ou mais nova (fila de importação de planilhas) | `brew install redis && brew services start redis` |
| App autenticador | Google Authenticator, Microsoft Authenticator, 1Password… | no celular |

O app autenticador é necessário porque o admin é obrigado a ativar a verificação em duas etapas no primeiro login.

A API se recusa a subir em Python mais antigo que o 3.11.

### 2. Banco de dados (só na primeira vez)

O Postgres do Homebrew instala os comandos em `/opt/homebrew/opt/postgresql@17/bin`. Se `createdb`
não for encontrado, coloque essa pasta no PATH:
`echo 'export PATH="/opt/homebrew/opt/postgresql@17/bin:$PATH"' >> ~/.zshrc` e abra um terminal novo.

```bash
createuser -P pmo          # cria o usuário "pmo" e pede uma senha para ele
createdb -O pmo pmo        # cria o banco "pmo" com DONO "pmo"
```

O `-O pmo` é importante. Sem ele, o banco fica com outro dono e as migrations falham com
`permission denied for schema public`.

### 3. API (back-end)

Na pasta raiz do projeto:

```bash
python3.14 -m venv .venv
source .venv/bin/activate          # o prompt passa a mostrar (.venv)
pip install -r requirements-dev.lock   # versões exatas, conferidas por hash
cp .env.example .env
```

Abra o `.env` e preencha:

| Variável | O que colocar |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg2://pmo:SENHA_DO_PASSO_2@localhost:5432/pmo` |
| `SECRET_KEY` | o resultado de `python -c "import secrets; print(secrets.token_urlsafe(64))"` |
| `CHAVE_2FA` | o resultado de `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |

O resto já vem pronto para desenvolvimento. As integrações (Groq, Resend, Clerk) são opcionais (veja
[Integrações](#integrações-opcionais)). O `.env` guarda segredos: nunca o envie para o git (ele já
está no `.gitignore`).

Depois:

```bash
alembic upgrade head                 # cria as tabelas no banco
python -m app.cli criar-admin --email admin@empresa.com.br --nome "Seu Nome"   # pede a senha (mín. 12 caracteres)
python -m uvicorn app.main:app --reload
```

A API fica em http://localhost:8000. Em `AMBIENTE=dev`, a documentação interativa fica em http://localhost:8000/docs.

**Worker da fila.** A importação de planilhas responde na hora e é processada em segundo plano.
Em **outro terminal**, deixe o worker rodando:

```bash
source .venv/bin/activate
python -m app.trabalhador      # processa as planilhas da fila (precisa do Redis no ar)
```

Sem Redis no seu computador, ponha `FILA_SINCRONA=true` no `.env`: a planilha é processada dentro da
própria API, sem worker. Use isso só em desenvolvimento, porque uma planilha grande volta a prender a requisição.

### 4. Front-end

Em **outro terminal** (a API continua rodando no primeiro):

```bash
cd frontend
npm install
cp .env.example .env      # já vem com VITE_API_URL=http://localhost:8000
npm run dev
```

### 5. Primeiro acesso

1. Abra **http://localhost:5173**. Use `localhost`, não `127.0.0.1`: o cookie de sessão só funciona com front e API no mesmo endereço.
2. Entre com o e-mail e a senha do admin criado no passo 3.
3. O sistema pede para ativar a verificação em duas etapas:
   - leia o QR code com o app autenticador e digite o código de 6 dígitos;
   - guarde os 10 códigos de recuperação (servem se você perder o celular).
4. Entre de novo, agora com senha e código.
5. Em **Usuários**, cadastre as outras pessoas como gerente ou membro. Cada uma troca a senha temporária no primeiro login.
6. Gerentes criam projetos em **Projetos → Novo projeto**: manualmente, por planilha ou com sugestão da IA.

### Dia a dia

Com tudo já instalado (Postgres e Redis ligados pelo `brew services`), abra três terminais:

```bash
# terminal 1 — API (na raiz do projeto)
source .venv/bin/activate
alembic upgrade head                     # só faz algo se vier migration nova do git
python -m uvicorn app.main:app --reload

# terminal 2 — worker da fila (importação de planilhas)
source .venv/bin/activate
python -m app.trabalhador

# terminal 3 — front
cd frontend && npm run dev
```

Depois de um `git pull`, rode também `pip install -r requirements-dev.lock` (API) e `npm install`
(front), caso alguma dependência tenha mudado.

### Ligar tudo sozinho no Mac (recomendado)

Em vez de abrir um Terminal para cada parte, instale a API, o worker, o vigia e os lembretes como
serviços do macOS: ligam sozinhos quando você entra no Mac e voltam sozinhos se caírem.

```bash
scripts/instalar-servicos.sh             # instala (rode de novo depois de atualizar o código)
scripts/instalar-servicos.sh --status    # mostra se cada parte está rodando
scripts/instalar-servicos.sh --remover   # desliga e remove
```

O site (front) continua com `cd frontend && npm run dev`. Registros em `logs/servico-*.log`.

### Lembretes de tarefas atrasadas

Outro processo separado (como o vigia). Precisa de `RESEND_API_KEY`; sem domínio verificado no Resend,
os e-mails só chegam no endereço da sua conta do Resend.

```bash
source .venv/bin/activate
python -m app.lembretes                              # fica ligado: confere a cada 15 min
python -m app.lembretes --uma-vez --ignorar-horario  # manda agora, para testar
```

### Vigia (agente que procura erros e falhas)

Processo separado que observa o sistema **rodando** e, a cada hora, gera um relatório. Ele só
identifica problemas: **nunca altera código nem dados**. Num terceiro terminal:

```bash
source .venv/bin/activate
python -m app.vigia            # fica ligado: uma rodada na partida e depois a cada 60 min
python -m app.vigia --uma-vez  # uma rodada agora e sai (para testar)
```

- **O que ele olha:**
  - o log da API (`logs/pmo.log`), acompanhado em tempo real com o watchdog: erros com o arquivo e a linha do código, respostas 5xx por rota, rotas lentas, picos de 429;
  - a saúde da API e se o banco está na migration mais nova;
  - a integridade dos dados, como fases fora de ordem, tarefa ligada a pilar de outro projeto ou dependência entre projetos;
  - alarmes de segurança (reuso de token, muitas senhas erradas), admins sem 2FA e espaço em disco.
- **IA (opcional):** com `GROQ_API_KEY` no `.env`, a Groq correlaciona os sinais e sugere a causa
  provável e como investigar. Antes, e-mails, IPs e tokens são trocados por marcadores. Sem a chave, o
  relatório sai só com as regras fixas.
- **Quem vê:** só os admins com e-mail em `VIGIA_EMAILS` (no `.env`, em JSON:
  `VIGIA_EMAILS=["voce@empresa.com.br"]`), no menu **Vigia**. Para qualquer outra pessoa a página
  não existe.
- **Uma instância só:** um segundo vigia no mesmo banco se recusa a subir (trava no Postgres). Se a
  página mostrar "Ele parece parado", o processo caiu.
- **Em produção:** rode como serviço (systemd, launchd, supervisor) ao lado da API, com o mesmo `.env`.

### Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| `command not found: createdb` | O Postgres do Homebrew não está no PATH (passo 2). |
| `permission denied for schema public` | O banco foi criado sem `-O pmo`. Rode `dropdb pmo && createdb -O pmo pmo` e repita o `alembic upgrade head`. |
| `connection refused` na porta 5432 | O Postgres não está rodando: `brew services start postgresql@17`. |
| A API não sobe e reclama da versão do Python | O `.venv` foi criado com um Python antigo. Apague a pasta `.venv` e refaça com `python3.14`. |
| `Address already in use` (porta 8000 ou 5173) | Ainda tem uma API ou um front rodando em outro terminal. Feche-o, ou veja quem usa a porta com `lsof -i :8000`. |
| A página Vigia não aparece | Seu e-mail não está em `VIGIA_EMAILS` no `.env`, ou você não é admin. Reinicie a API depois de mudar o `.env`. |
| Importação fica "Na fila" e não anda | O worker não está rodando: `python -m app.trabalhador`. A página Vigia também avisa. |
| Importação responde 503 ("fila fora do ar") | O Redis não está rodando: `brew services start redis` (ou use `FILA_SINCRONA=true` em desenvolvimento). |
| Faz login e volta para a tela de login | Você abriu `127.0.0.1` em vez de `localhost`, ou o `CORS_ORIGENS` do `.env` não tem o endereço do front. |
| Erro de banco depois de um `git pull` | Chegou migration nova: rode `alembic upgrade head`. |
| Esqueci a senha e o e-mail não chega (ex.: sou o único admin) | No terminal, na raiz do projeto: `.venv/bin/python -m app.cli redefinir-senha --email seu@email` (pede a nova senha, desbloqueia a conta e derruba as sessões; some `--desligar-2fa` se também perdeu o app autenticador). |
| Perdi o celular do 2FA | Use um código de recuperação ("Perdi o celular" na tela de login), ou peça a outro admin para redefinir o seu 2FA em **Usuários**. |
| Quero testar sem 2FA no meu computador | No `.env`, `EXIGIR_2FA_ADMIN=false` (só em desenvolvimento). |

## Testes

```bash
python -m pytest -q                                   # SQLite em memória (chaves estrangeiras ligadas)
python -m pytest tests/criticos -q                    # só os cenários críticos
TEST_DATABASE_URL=postgresql+psycopg2://... pytest -q  # Postgres descartável (as tabelas são apagadas!)
# Os testes de concorrência (tests/criticos/test_concorrencia.py) só rodam no Postgres; no SQLite são pulados.
```

As APIs externas são simuladas nos testes; nenhum teste acessa a rede.

Front-end:

```bash
cd frontend
npm run lint        # oxlint: inclui as regras de hooks do React (o ESLint não roda com o TypeScript 7)
npm test            # Vitest: funções e componentes
cd .. && PW_CHANNEL=chrome scripts/e2e.sh   # Playwright no seu Chrome: API num banco descartável
```

### Teste de carga

```bash
PW_CHANNEL=chrome scripts/carga.sh                       # 500 pessoas, API com 2 processos (como em produção)
WEB_CONCURRENCY=4 PAUSA=0.2:1 PW_CHANNEL=chrome scripts/carga.sh   # 4 processos; cliques sem parar
```

- **Onde roda:** num banco descartável (`pmo_carga`, apagado no fim) e numa API própria na porta 8200.
  O seu banco e a API da porta 8000 não são tocados. No Mac, o computador não dorme durante o teste.
- **O que faz:**
  1. mede as telas num Chrome de verdade com o sistema vazio (entrar, lista de projetos, abrir um projeto);
  2. 500 pessoas de 25 empresas entram em 10 s e, todas logadas, usam por 2 minutos;
  3. mede as telas de novo nesse meio.
- **O que sai:** os tempos vistos por quem usa, os tempos medidos pela própria API (o log de acesso, que
  separa a fila do servidor da do programa de teste), quantos núcleos a API gastou e uma rodada do vigia.
  Tudo fica em `logs/carga-<data>/resultado.txt`.
- **Limite do teste:** o programa que simula as pessoas, a API e o banco dividem o mesmo computador. Para
  dimensionar a produção, rode contra o servidor de verdade, com o simulador em outra máquina.

**No servidor de verdade** (do seu Mac, depois do "Colocar no ar" e de um `git pull` no servidor):

```bash
SERVIDOR=metvo@IP_DO_SERVIDOR DOMINIO=app.metvo.com.br PW_CHANNEL=chrome scripts/carga-servidor.sh
```

- **Antes, pede confirmação.** O teste leva uns 10 minutos, e o sistema fica uns 30 s fora do ar em cada troca de modo.
- **Banco:** a API passa a usar um banco descartável, `pmo_carga` (`deploy/docker-compose.carga.yml`). O banco de
  verdade, o vigia e o backup não mudam. Quem entrar durante o teste vê os dados de teste, então rode antes de abrir
  para os clientes.
- **IP de cada pessoa:** o Caddy aceita o IP simulado só vindo do seu IP (`deploy/Caddyfile.carga`). Assim os limites
  por IP valem como em produção.
- **Volta ao normal:** no fim, e também se der erro ou você apertar Ctrl+C, a API volta ao banco de verdade e o
  `pmo_carga` é apagado.
- **Resultado:** os tempos vistos daqui (com a internet), os medidos pelo próprio servidor (sem a internet) e a
  CPU e a memória de cada contêiner, em `logs/carga-servidor-<data>/resultado.txt`.
- **O CI confere:** a cada push, ele liga e desliga o modo teste no Docker.

**Resultado em 23/12/2026** (VPS de 2 núcleos e 8 GB em São Paulo, medido de casa):
- **Telas no Chrome:** entrar 0,8 s, lista de projetos 0,9 s, abrir um projeto 0,2 s. Os tempos não mudaram com as pessoas usando.
- **Com todo mundo logado:** a API respondeu em 30 ms na mediana e em menos de 0,45 s em 95% dos pedidos, sem nenhum erro.
- **500 logins nos mesmos 10 s:** o Argon2 enche os 2 núcleos e o servidor confere cerca de 10 senhas por segundo.
  Quem passa de 15 s na fila recebe 503. A tela de login trata isso: espera o `Retry-After`, mais um sorteio de até
  3 s, e tenta de novo sozinha por até 2 minutos. Enquanto isso mostra "Muita gente entrando agora" e um botão
  Cancelar. O mesmo vale para o 429 do limite de logins por IP, que é o caso de uma empresa grande atrás de um IP só.
  Senha errada continua aparecendo na hora.
- **Para logar mais gente por segundo:** um servidor com 4 núcleos dobra o número de senhas conferidas.

### Dependências

- **O que o projeto pede:** `requirements.txt` e `requirements-dev.txt`, com versões mínimas.
- **O que é instalado de verdade:** `requirements.lock` e `requirements-dev.lock`, com versões exatas e
  hash de cada pacote, válidos para macOS e Linux. O Docker e o CI instalam por eles.
- **Para atualizar:** `scripts/travar-dependencias.sh`. Ele só aceita versões publicadas há pelo menos
  14 dias, porque um pacote comprometido costuma ser descoberto em poucos dias. A exceção são as
  correções de segurança apontadas pelo `pip-audit`, listadas no próprio script.
- **No front,** as ferramentas novas foram fixadas em versões exatas com a mesma regra dos 14 dias.

```
tests/
├── conftest.py                      # banco limpo por teste, client, criar_usuario, login
├── criticos/                        # cenários críticos (casos limite)
│   ├── conftest.py                  # mocks de Brasil API / Groq / Clerk, helpers de upload e de banco
│   ├── test_importacao_resiliencia.py
│   ├── test_apis_externas.py
│   ├── test_autenticacao_estrita.py # inclui o inventário: toda rota nova nasce exigindo token
│   ├── test_waterfall.py            # confere as 5 fases direto no banco
│   ├── test_idor.py                 # token válido, projeto alheio: 404 em toda rota, banco intacto
│   ├── test_concorrencia.py         # 5 requisições simultâneas (Postgres): versão, idempotência, 2FA
│   ├── test_consultas_n_mais_1.py   # nº de queries não cresce com a quantidade de dados
│   ├── test_fuso_horario.py         # datas civis sem fuso, "hoje" em São Paulo, instantes em UTC
│   ├── test_caractere_nul.py        # NUL no texto (o Postgres recusa) vira 422, não erro 500
│   └── test_fuzz_rotas.py           # fuzzing de todas as rotas: nenhuma entrada absurda vira 500
├── test_pilares.py                  # pilares: andamento, farol, financeiro, planilha, permissões
├── test_relatorio_pdf.py            # PDF: conteúdo, segurança da marcação, projetos grandes
├── test_vigia.py                    # vigia: log, watchdog, regras, sondas, IA, quem vê os relatórios
├── test_importacao_fila.py          # fila: 202 na hora, worker, progresso, falhas, 100 mil linhas
├── test_projeto_grande.py           # projeto grande: detalhe paginado, indicadores no SQL
├── test_bordas.py                   # casos de borda encontrados na caça a bugs
├── test_seguranca.py, test_contas.py, test_dois_fatores.py, test_robustez.py
├── test_permissoes.py, test_cronograma.py, test_operacao.py
└── test_integracoes.py
```

## Integrações (opcionais)

Sem a variável, a integração fica desligada. Detalhes em `.env.example`.

| Variável | Para quê |
|---|---|
| `CLERK_EMISSOR` | Aceitar o token do Clerk (exige o claim `primaryEmail` no session token) |
| `GROQ_API_KEY`, `GROQ_MODELO` | `POST /projetos/ia` |
| `RESEND_API_KEY`, `EMAIL_REMETENTE` | E-mails de projeto criado e de "Esqueci minha senha" |
| `FRONTEND_URL` | Endereço do site nos links dos e-mails (padrão: a 1ª de `CORS_ORIGENS`; em produção, `https://`) |
| `REDEFINICAO_SENHA_MINUTOS` | Validade do link de redefinição de senha (padrão: 30) |

## Segurança

- Senhas: Argon2id; mínimo de 12 caracteres; recusa senhas previsíveis, com nome/e-mail ou vazadas (HIBP).
- Sessão: JWT de 15 min + refresh token rotativo em cookie httpOnly; trocar a senha ou "encerrar sessões" invalida na hora até os tokens já emitidos.
- Senha definida pelo admin (cadastro ou redefinição) obriga a troca no próximo login.
- "Esqueci minha senha": link por e-mail, válido por 30 min e uma única vez (morre também se a senha mudar
  por outro caminho). A resposta é igual para qualquer e-mail, no máximo 3 links por hora para o mesmo endereço.
  Redefinir encerra todas as sessões e desbloqueia a conta; o 2FA continua valendo. Sem `RESEND_API_KEY`,
  em desenvolvimento, o link aparece no log da API (em produção, nunca).
- Verificação em duas etapas (TOTP, app autenticador) com 10 códigos de recuperação de uso único.
  Obrigatória para admin com login local; opcional para os demais. O segredo fica cifrado no banco
  (`CHAVE_2FA`, obrigatória em produção — não a troque depois que alguém ativar o 2FA).
- Login: mesma resposta para qualquer falha; bloqueio por e-mail + IP, por IP (muitas contas) e por conta.
  Logins certos não contam como falha: um escritório inteiro atrás do mesmo IP entra normalmente.
- Limites de IA e importação são por usuário (colegas no mesmo IP não dividem a cota).
- Várias abas abertas: a renovação de sessão é serializada entre abas e uma corrida não é confundida com roubo de token.
- Requisições limitadas a 1 MB (upload de planilha: 5 MB), inclusive envios em partes.
- Verifique CVEs nas dependências: `python -m pip_audit` e `cd frontend && npm audit`.

### Cifra dos dados dos clientes

Cada empresa tem a sua chave, AES-256-GCM, derivada da `CHAVE_MESTRA` (`app/cifra.py`). Quem pega só o banco, um backup ou a pasta de anexos não lê nada sem essa chave.

**O que fica cifrado**
- **No banco:** nome do projeto, fases, tarefas e responsáveis, pilares e status, marcos, itens e lançamentos do orçamento (descrição, documento e justificativa), comentários, nomes dos anexos, detalhes da auditoria, planilhas na fila e chamados.
- **No disco:** os anexos e os modelos de slides.
- **Backups:** o `.dump` inteiro.

**O que continua em claro**
- Datas e valores numéricos, para as somas e os gráficos.
- Nomes e e-mails das pessoas, para o login e a busca.

**Como funciona**
- A cifra acontece sozinha ao gravar pelo ORM (`app/cifra_orm.py`).
- Ao ler, cada texto diz qual empresa o cifrou, então decifrar não depende de contexto.
- Uma gravação fora do ORM, como um UPDATE em massa, usa a chave da plataforma: texto puro nunca chega ao banco.
- Nomes que precisam ser únicos (pilar e fase) usam índice cego (HMAC). A busca por nome de projeto é feita na API, só entre os projetos que a pessoa vê.

**Primeira vez**
1. Rode `python -m app.cli gerar-chave-mestra` e coloque o resultado em `CHAVE_MESTRA` no `.env`.
2. Rode `alembic upgrade head` para cifrar o que já está no banco.
3. Rode `python -m app.cli cifrar-arquivos` para cifrar os anexos e modelos antigos.

> **Sem a `CHAVE_MESTRA` os dados não voltam.** Guarde uma cópia num cofre de senhas, longe do servidor e dos backups, e nunca a troque. Em desenvolvimento, se ela estiver vazia, é derivada da `SECRET_KEY`. Em produção é obrigatória.

Restaurar um backup:

```bash
python -m app.backup --decifrar backups/pmo-....dump /tmp/pmo.dump
pg_restore ...   # o mesmo comando de antes
```

O arquivo sem cifra é apagado depois.

### Central de suporte (operador)

`/central` é a tela do operador da plataforma, fora do app dos clientes, e se atualiza sozinha a cada 10 s.
- **Indicadores:** pessoas online, tempo médio logado (7 dias), IPs públicos (24 h), bugs abertos, chamados e caixa do SAC.
- **Mapa ao vivo:** OpenStreetMap, com a cidade aproximada pelo IP. Mostra as pessoas online e onde os bugs aconteceram.
- **Abas:** Visão geral, Chamados (com a triagem e o SAC), Bugs, Mente e IPs públicos.

**Chamados e acesso de suporte**
- O cliente abre pelo app, em **Suporte**. Também entram chamados pelo SAC (mensagem colada ou e-mail) e os que o operador registra.
- Quem vê o chamado: quem abriu, o TI/RH da empresa e quem edita o projeto do chamado.
- O operador só vê um projeto quando quem edita o projeto autoriza, por 4, 24 ou 72 h. O operador pode pedir.
- O acesso é **só leitura**. Cada dia em que o suporte abre o projeto fica no histórico do projeto.
- Termina quando o cliente corta, quando vence ou quando o chamado é resolvido.

**`OPERADOR_VE_CONTEUDO`**
- `true` (o padrão enquanto o dono da plataforma testa): o admin ainda vê tudo.
- `false` (o certo no lançamento): só com autorização. Nesse modo, a auditoria global também esconde os registros de projeto.

### Os agentes da central

Uma pessoa sempre decide. Os agentes sugerem, organizam e investigam.

**1. Rastreador de bugs (lado do usuário, invisível; descrito em `/termos`)** — `app/rastreador.py`, `frontend/src/lib/rastreador.ts`
- Registra **só código**: tipo do erro, mensagem limpa e pilha de chamadas (arquivo, linha, função e a linha do nosso código). Também anota a tela (sem números), a versão, o navegador e a cidade pelo IP.
- **Mensagem limpa:** textos entre aspas, números, e-mails e endereços viram marcadores, no navegador e de novo na API.
- **Nunca** registra o que a pessoa digitou, conteúdo de projeto, arquivos ou telas.
- **Erro 500 no servidor:** o handler grava o bug sozinho.
- **Erro de tela:** o app manda para `POST /rastreador/erros`. A rota é aberta (a tela de login também quebra) e tem limite por IP.
- **Agrupamento:** erros com o mesmo tipo, nas mesmas funções do nosso código, são um único bug. A assinatura ignora o número da linha e o hash do build.
- **Repetição:** o mesmo IP repetindo o erro em 10 min só aumenta a contagem.
- **Bug resolvido que volta** é reaberto sozinho.

**2. Agente do SAC (Groq, gratuito)** — `app/sac.py`
- **Mensagem colada:** o botão **Ler mensagem do SAC** recebe o e-mail, a mensagem de WhatsApp ou a anotação da ligação. O agente reconhece a empresa e a pessoa pelo e-mail e monta o chamado (assunto, descrição, gravidade, categoria) para você conferir.
- **E-mail encaminhado:** `POST /sac/email`, com o header `X-METVO-SAC-Token` igual ao `SAC_WEBHOOK_TOKEN`.
  - O corpo é `{"de", "assunto", "texto"}`. Mapeie o seu encaminhador (CloudMailin, Mailgun, Postmark, Apps Script) para esse formato.
  - Remetente de uma empresa cliente: o chamado é criado e triado sozinho.
  - Remetente desconhecido: a mensagem vai para a **Caixa do SAC**, para você decidir.
- **Triagem de todo chamado novo ou respondido:** resumo, categoria, gravidade sugerida, próxima ação, rascunho de resposta e os **bugs do rastreador** que aconteceram naquela empresa nas últimas 48 h e podem ser a causa. Só o operador vê a triagem.
- **Sem `GROQ_API_KEY`** (ou com a Groq fora do ar): regras simples por palavras-chave fazem o trabalho.
- **O que vai para a Groq:** o texto do chamado (está nos termos de uso). Nada de projeto vai junto.

**3. Mente pensante (Claude, Managed Agents da Anthropic)** — `app/mente.py`, aba **Mente**
- Serve **só para corrigir código**. Atendimento é com a Groq ou com você.
- **Como trabalha:** a cada conversa, o repositório é clonado numa área isolada da Anthropic, com token do GitHub **só de leitura**. A mente lê o código e os bugs do rastreador (`listar_bugs`, `ver_bug`, `registrar_diagnostico`), roda os testes e deixa a correção como diff em `correcao.patch`, que aparece na conversa. Você aplica com `git apply`; ela não publica nada.
- **Botão "Analisar com a Mente"** na aba Bugs: começa a conversa já com o bug.
- **O que ela recebe:** só código e erros limpos. Nunca chamados, empresas, IPs, cidades, pessoas ou projetos.
- **Teto de gasto por conversa:** `MENTE_ORCAMENTO_USD` (padrão US$ 5). Ao chegar nele, a conversa pausa.
- **Chamadas sem decisão do servidor:** é usada a política de permissão `auto` da Anthropic, e o que o servidor não decidir sozinho é negado, porque ninguém aprova em tempo real. A web fica desligada para ela; a rede só alcança os repositórios de pacotes.
- **Ligar:**
  1. Coloque `ANTHROPIC_API_KEY` no `.env`.
  2. Rode `python -m app.cli mente-configurar`. Ele cria (ou atualiza) o agente e o ambiente e mostra `MENTE_AGENTE_ID` e `MENTE_AMBIENTE_ID` para o `.env`.
  3. Preencha `MENTE_REPOSITORIO` (`https://github.com/<você>/PMO`) e `MENTE_GITHUB_TOKEN`: um token *fine-grained* com **Contents: Read** apenas.
  4. Reinicie a API.
- **Ver as sessões:** Console da Anthropic → Managed Agents → Sessions. O histórico de cada sessão fica guardado lá até você apagar.
- **Se a API reiniciar no meio de uma conversa:** use o botão **Retomar**.

**Mapa**
- Usa a base offline DB-IP Lite (cerca de 130 MB). Em produção o serviço de backup baixa sozinho quando falta e de novo a cada 35 dias, e a API passa a usar a nova em até 10 minutos, sem reiniciar. À mão: `python -m app.cli baixar-geoip`. Nenhum IP sai do servidor.
- Os quadros do mapa vêm do OpenStreetMap, que recusa pedido sem origem: só eles levam a origem do site (`https://app.metvo.com.br/`); o resto do sistema continua sem Referer.
- Rede interna (localhost, 192.168...) não aparece no mapa.
- Em produção, a CSP libera as imagens de `tile.openstreetmap.org`.

## Backup do banco

```bash
python -m app.backup                         # um backup agora (backups/pmo-AAAAMMDD-HHMMSS.dump)
python -m app.backup --testar-restauracao    # e restaura num banco temporário para conferir
python -m app.backup --listar
scripts/instalar-backup.sh                   # macOS: todo dia às 02:00, com teste de restauração
```

- **Como é feito:** `pg_dump` em formato compactado. O arquivo só vale depois de conferido, fica legível
  só pelo dono e os 14 mais recentes são mantidos (`BACKUP_RETENCAO`).
- **Cópia fora do servidor (Cloudflare R2):** um backup no mesmo disco do banco não sobrevive ao disco nem
  ao servidor. Com `BACKUP_FORA_*` preenchidas, cada backup e os anexos novos vão para um bucket do R2
  (qualquer armazenamento compatível com S3 serve: AWS S3, Backblaze B2). Tudo já sai cifrado com a
  `CHAVE_MESTRA`. Lá ficam os 30 backups mais recentes (`BACKUP_FORA_RETENCAO`); os anexos ficam todos.
  Sem bucket, dá para usar `BACKUP_COPIA_DIR` (outro disco ou pasta sincronizada).
- **Vigia:** avisa se o último backup tiver mais de 26 h ou se não houver nenhum, e se a cópia do R2
  atrasar ou falhar. A limpeza do disco **nunca** apaga backups.
- **Restaurar de verdade** (substitui os dados; pare a API antes):
  `python -m app.backup --decifrar backups/pmo-AAAAMMDD-HHMMSS.dump /tmp/pmo.dump` e
  `pg_restore --clean --if-exists --no-owner -d "<banco>" /tmp/pmo.dump`
- **Servidor perdido:** num servidor novo, com o mesmo `.env.producao` (é a `CHAVE_MESTRA` que decifra):

  ```bash
  python -m app.backup --listar-fora                     # backups que estão no R2
  python -m app.backup --baixar-fora pmo-AAAAMMDD-HHMMSS.dump backups/pmo-AAAAMMDD-HHMMSS.dump
  python -m app.backup --baixar-anexos-fora anexos       # os anexos de volta
  ```

## Colocar no ar (produção)

O sistema roda num VPS em São Paulo com Docker. Um comando sobe tudo: Postgres, Redis, API, worker da fila,
vigia, backup diário (com cópia no R2), lembretes e o Caddy, que cuida do **HTTPS automático** (Let's Encrypt).
O site de divulgação fica em outros servidores (veja a seção seguinte).

**Endereços:** sistema em `https://app.metvo.com.br` (API em `/api`), site em `https://metvo.com.br`.

### 1. Domínio (Registro.br)

Registre `metvo.com.br`. Depois que o servidor existir, crie no DNS (no próprio Registro.br, em "Editar zona"):

| Tipo | Nome  | Valor                                 |
|------|-------|---------------------------------------|
| A    | `app` | IP do servidor do sistema             |
| A    | (vazio) e `www` | IP do servidor do site (ou do balanceador) |

### 2. Servidor (VPS em São Paulo)

- **Onde:** AWS Lightsail ou Vultr, região São Paulo. Os dados dos clientes ficam no Brasil.
- **Tamanho para começar:** Ubuntu 26.04 LTS (ou 24.04 LTS, se o provedor ainda não oferecer o 26.04; nunca uma versão ".10", que não é LTS), 2 vCPU, 4 GB de memória, 80 GB de disco. Ative o snapshot automático do
  provedor, se houver: é uma proteção extra além do backup.
- **Acesso:** cadastre a sua chave SSH na criação (não use senha).

```bash
ssh root@IP_DO_SERVIDOR
bash preparar-servidor.sh        # envie antes com: scp deploy/preparar-servidor.sh root@IP_DO_SERVIDOR:
```

O `deploy/preparar-servidor.sh` atualiza o sistema, liga as atualizações de segurança automáticas, o firewall
(só 22, 80 e 443), o fail2ban, instala o Docker, cria 2 GB de swap e o usuário `metvo` para o dia a dia.

### 3. E-mail (Resend)

Sem isso, o Resend só entrega para o dono da conta: o cliente não recebe a ativação da empresa, o "Esqueci
minha senha" nem a aprovação de conta.

1. Em resend.com/domains, adicione `metvo.com.br` (região São Paulo, se oferecer).
2. Copie para o DNS do Registro.br os registros que o Resend mostrar: um **MX** e um **TXT (SPF)** em `send`
   e um **TXT (DKIM)** em `resend._domainkey`. Eles não atrapalham um e-mail que você já tenha no domínio.
3. Acrescente também um **TXT** em `_dmarc` com `v=DMARC1; p=none;` (melhora a entrega).
4. Espere o Resend mostrar **Verified** e crie uma API key só de envio ("Sending access").
5. No `.env.producao`: `RESEND_API_KEY=...` e `EMAIL_REMETENTE=METVO <nao-responda@metvo.com.br>`.

Para conferir (depois do passo 5): `python -m app.cli testar-email --para voce@metvo.com.br`. Ele mostra se o
domínio está verificado e manda um e-mail de teste.

### 4. Backup fora do servidor (Cloudflare R2)

1. No painel da Cloudflare, **R2** → crie o bucket `metvo-backups` (localização: América do Sul, se oferecer).
2. **Manage API tokens** → crie um token com permissão **Object Read & Write** só nesse bucket.
3. No `.env.producao`: `BACKUP_FORA_ENDPOINT` (o "S3 API" do bucket, sem o nome do bucket no fim),
   `BACKUP_FORA_BUCKET=metvo-backups`, `BACKUP_FORA_CHAVE_ID` e `BACKUP_FORA_CHAVE_SECRETA` (do token).

### 5. Subir o sistema

```bash
ssh metvo@IP_DO_SERVIDOR
git clone <repositório> metvo && cd metvo
deploy/gerar-segredos.sh                 # cria deploy/.env.producao e gera as senhas e chaves
nano deploy/.env.producao                # RESEND_API_KEY, BACKUP_FORA_*, VIGIA_EMAILS
alias dc='docker compose --env-file deploy/.env.producao -f deploy/docker-compose.yml'
dc up -d --build
dc exec api python -m app.cli criar-admin --email voce@metvo.com.br --nome "Seu Nome"
dc exec api python -m app.cli testar-email --para voce@metvo.com.br
dc exec backup python -m app.backup --testar-restauracao   # 1º backup: confere e já manda para o R2
```

- **Guarde a `CHAVE_MESTRA`** num cofre de senhas, longe do servidor. Sem ela, nem os backups do R2 voltam.
- **Pré-requisitos:** o DNS de `app.metvo.com.br` aponta para o servidor (o HTTPS só sai depois disso).
- **Endereços:** o front fica em `https://DOMINIO` e a API em `https://DOMINIO/api`. Por isso
  `COOKIE_PATH=/api/auth` (já está no exemplo).
- **Atualizar:** veja a seção "6. Atualizar o servidor" abaixo.
- **Volumes que guardam dados:** `pgdata` (banco), `anexos`, `backups`, `caddy_data` (certificados). Não apague.
- **O CI confere o deploy:** a cada push, ele constrói as imagens, sobe tudo com HTTPS local e testa
  login, cookie, worker, vigia e backup.

### 6. Atualizar o servidor

Toda vez que quiser colocar uma mudança no ar, rode no Terminal do Mac, na pasta do projeto:

```bash
git push                          # 1. o servidor baixa do GitHub: suba antes
scripts/atualizar-servidor.sh     # 2. atualiza o servidor (2 a 5 minutos)
```

- **Quando termina bem,** a última linha é `Pronto: https://app.metvo.com.br está no ar com a versão nova`.
- **Fora do ar:** o sistema fica fora só alguns segundos, no fim. Prefira fora do horário de pico.
- **O que o comando faz sozinho:**
  1. confere se não ficou commit sem subir;
  2. faz um backup do banco antes de atualizar;
  3. baixa a versão nova e reinicia o que mudou, com as mudanças no banco (migrations) aplicadas antes da API subir;
  4. apaga as imagens antigas do Docker;
  5. espera o sistema responder "ok".
- **Se aparecer "Não consegui entrar no servidor":** rode `ssh-add --apple-use-keychain ~/.ssh/id_ed25519`, digite a
  frase-senha da chave e rode o comando de novo.
- **Se aparecer "Você tem commits que ainda não subiram":** rode `git push` e repita.
- **Se terminar com "não respondeu ok":** o comando mostra as últimas linhas do log da API. Mande essas linhas para o
  Claude ou para o suporte.

## Site de divulgação (`site/`)

Página de marketing do produto (fundo claro), com os planos, o cadastro da empresa (`cadastro.html`) e o link para
baixar o app empacotado. É um site estático, em servidores separados do sistema: só chama a API para listar os planos
e enviar o cadastro. Usa o mesmo Vite e o mesmo Tailwind do front, nas mesmas versões.

```bash
cd site
npm install
npm run dev       # http://localhost:5190 (desenvolvimento)
npm run build     # gera site/dist/, pronto para qualquer hospedagem estática
npm run preview   # serve o dist/ em http://localhost:5190, igual ao publicado
```

- **Sem nada de fora:** sem CDN e sem Google Fonts (a fonte é a do sistema: SF no Mac, Segoe no Windows). O build
  coloca uma política de segurança (CSP) que só deixa a página carregar arquivos do próprio site.
- **Botão de download:** lê `site/public/downloads.json`. Enquanto `url` estiver `null`, o botão mostra
  "Em breve". Quando sair um instalador, preencha `url` (link https, por exemplo de um Release do GitHub ou de um
  bucket), `tamanho_mb` e `sha256` (`shasum -a 256 arquivo.dmg`). O site lê o arquivo a cada visita, então trocar a
  versão não exige gerar o site de novo: basta subir o `downloads.json` novo. Link que não seja https ou do próprio
  site é ignorado.
- A aba (macOS ou Windows) já vem escolhida pelo sistema de quem visita.
- O "reduzir movimento" do sistema operacional para o fundo animado e o teaser.
- **Onde fica a API:** `config.json` (`{"api": ..., "app": ..., "contato": ...}`). Em desenvolvimento vale `site/public/config.json`
  (API em `localhost:8000`, sistema em `localhost:5173`); no contêiner, o Caddy responde com as variáveis `API_URL`
  (com o `/api`, ex.: `https://app.metvo.com.br/api`), `APP_URL` e `CONTATO_EMAIL` (e-mail comercial do "Fale com a
  gente" do plano Empresarial; vazio, o botão não aparece), e a CSP libera só essa API. **Na API, coloque o
  endereço do site em `CORS_ORIGENS`** (senão o navegador bloqueia o cadastro).

**Publicar com Docker** (servidores próprios, separados do sistema). A pasta `site/` é independente: basta copiá-la
(ou clonar o repositório) no servidor.

```bash
cd site
docker compose up -d --build                         # HTTP na porta 80, atrás de um balanceador com HTTPS
DOMINIO=metvo.com.br docker compose up -d --build    # um servidor só: o contêiner tira o certificado HTTPS
# Em qualquer dos dois, diga onde está a API do sistema (para os planos e o cadastro):
API_URL=https://app.metvo.com.br/api APP_URL=https://app.metvo.com.br CONTATO_EMAIL=comercial@metvo.com.br \
  docker compose up -d --build
```

- **Vários contêineres:** suba um por servidor (ou vários na mesma máquina, cada um numa porta:
  `PORTA_HTTP=8081 docker compose -p metvo-site-2 up -d`) e aponte o balanceador para eles. A checagem de saúde para
  o balanceador é `GET /saude` (responde `ok`). O contêiner tem também a sua própria (`HEALTHCHECK` do Docker).
- **Sem Docker Compose:** `docker build -t metvo-site site/` e `docker run -d -p 80:80 metvo-site`.
- **Instaladores:** podem ficar fora (link https no `downloads.json`) ou no próprio site: coloque os arquivos em
  `site/instaladores/` (fica fora do git) e use `"url": "instaladores/METVO-1.0.0-universal.dmg"`. Com vários
  contêineres, cada servidor precisa ter os arquivos.
- **Trocar de versão sem gerar a imagem:** o compose monta `site/public/downloads.json` dentro do contêiner. Edite no
  servidor e vale na hora.
- O contêiner roda com o sistema de arquivos só de leitura, sem permissões extras do Linux além de abrir as portas
  80/443, e manda os mesmos cabeçalhos de segurança do sistema (CSP, HSTS, X-Frame-Options...), inclusive nas páginas de erro.

## CI

`.github/workflows/ci.yml` roda a cada push e pull request:
- **Back-end:** ruff, bandit, pip-audit, testes no SQLite (cobertura mínima de 85%) e no Postgres
  (incluindo concorrência e backup), e todas as migrations descendo e subindo do zero.
- **Front-end:** tipos, build e npm audit.
- **Site:** build, npm audit e o contêiner subindo saudável, com os cabeçalhos de segurança e o `config.json`.
- **Deploy:** imagens Docker e subida completa.

## Manutenção

### Limpeza do disco

Quando o disco fica abaixo de `LIMPEZA_MIN_GB` livres (padrão 10 GB), `python -m app.limpeza` apaga só
o que é **recriável**:

- logs rotacionados antigos;
- relatórios do vigia e registros de importação com mais de 90 dias;
- refresh tokens vencidos;
- com `--caches-de-desenvolvimento`, os caches do pip, do npm e do Homebrew.

Ela **nunca** toca na Lixeira, em Downloads ou em arquivos pessoais.

```bash
python -m app.limpeza --simular   # mostra o que apagaria, sem apagar
scripts/instalar-limpeza.sh       # macOS: confere o disco a cada hora (launchd) e avisa por notificação
scripts/instalar-limpeza.sh --remover
```

Cada limpeza aparece também na página **Vigia**. Se o disco continuar baixo depois dela, o que está
enchendo não é recriável: veja a Lixeira e a pasta Downloads.


Agende diariamente: `python -m app.cli limpar-tokens` (remove refresh tokens expirados).

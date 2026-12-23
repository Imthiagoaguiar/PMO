"""
Teste de carga do PMO: muitos usuários e muitos projetos usando o sistema ao mesmo tempo.

Roda SEMPRE num banco descartável cujo nome contém "carga" (recusa qualquer outro). Use pelo
scripts/carga.sh, que cria o banco, sobe a API e o worker numa porta própria e apaga tudo no fim.

    python scripts/carga.py semear  --usuarios 400 --projetos 2000 --tarefas 25
    python scripts/carga.py rodar   --url http://localhost:8200 --fases 50:60,150:60,300:60
    python scripts/carga.py login-mesmo-ip --url http://localhost:8200 --quantos 120
    python scripts/carga.py entrada --usuarios 500 --chegada 10 --uso 120 --pausa 3:8 --sinal /tmp/entraram

O que cada usuário virtual faz (com pausas de 0,2 a 1 s, como uma pessoa clicando):
listar projetos, abrir um projeto, indicadores, pilares, orçamento, minhas tarefas, histórico,
atualizar o % de uma tarefa, comentar, lançar um gasto, gerar PDF, exportar Excel e importar
uma planilha pequena (gerentes). Cada um "vem" de um IP diferente (X-Forwarded-For, como o Caddy faz).
"""

import argparse
import asyncio
import os
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

SENHA = "Carga-Ponte-Azul-2919"


# ---------- Semeadura ----------


POR_EMPRESA = 20  # o limite do plano Essencial: cada empresa de teste fica cheia
GERENTES_POR_EMPRESA = 5


def eh_gerente(indice: int) -> bool:
    return indice % POR_EMPRESA < GERENTES_POR_EMPRESA


def semear(usuarios: int, projetos: int, tarefas_por_projeto: int) -> None:
    """Empresas no plano Essencial (20 pessoas cada, 5 gerentes), 2 áreas por empresa, projetos nas
    áreas e textos CIFRADOS com a chave de cada empresa, como a aplicação grava (o custo de decifrar
    entra na medição)."""
    url = os.environ.get("DATABASE_URL", "")
    if "carga" not in url.rsplit("/", 1)[-1]:
        sys.exit("carga.py semear só roda num banco cujo nome contém 'carga' (nunca no banco de verdade)")

    from sqlalchemy import insert, select

    from app.cifra import cifrar_texto
    from app.database import SessionLocal
    from app.models import (
        FASES_WATERFALL, PILARES_PADRAO, Area, DependenciaTarefa, Empresa, Fase, ItemOrcamento,
        LancamentoOrcamento, MarcoLinhaTempo, PapelProjeto, PapelUsuario, Pilar, Projeto, ProjetoMembro, Tarefa,
        Usuario, UsuarioArea, chave_da_fase, chave_do_pilar,
    )
    from app.security import gerar_hash_senha

    aleatorio = random.Random(42)
    inicio = time.perf_counter()
    hash_ = gerar_hash_senha(SENHA)  # um Argon2 só: o mesmo hash para todos (senha igual)
    n_empresas = max(1, -(-usuarios // POR_EMPRESA))
    with SessionLocal() as db:
        db.execute(insert(Empresa), [
            {"nome": f"Empresa de carga {k}", "dominios": [f"e{k}.carga.com"], "ativa": True, "plano": "essencial",
             "aguardando_ativacao": False} for k in range(n_empresas)
        ])
        empresas = list(db.scalars(select(Empresa.id).order_by(Empresa.id)))
        db.execute(insert(Area), [{"empresa_id": e, "nome": nome} for e in empresas for nome in ("Operações", "Tecnologia")])
        areas = defaultdict(list)
        for aid, eid in db.execute(select(Area.id, Area.empresa_id).order_by(Area.id)):
            areas[eid].append(aid)

        db.execute(insert(Usuario), [
            {"email": f"u{i}@carga.com", "nome": f"Usuário {i}", "senha_hash": hash_, "ativo": True,
             "empresa_id": empresas[i // POR_EMPRESA], "aguardando_aprovacao": False,
             "papel": (PapelUsuario.GERENTE if eh_gerente(i) else PapelUsuario.MEMBRO), "provedor_auth": "local",
             "tentativas_falhas": 0, "trocar_senha": False, "versao_sessao": 0, "totp_ativo": False}
            for i in range(usuarios)
        ])
        ids_usuarios = list(db.scalars(select(Usuario.id).order_by(Usuario.id)))
        # Pessoa i: empresa i // 20; área alternada (metade em cada).
        empresa_de = {u: empresas[i // POR_EMPRESA] for i, u in enumerate(ids_usuarios)}
        area_de = {u: areas[empresa_de[u]][i % 2] for i, u in enumerate(ids_usuarios)}
        db.execute(insert(UsuarioArea), [{"usuario_id": u, "area_id": a} for u, a in area_de.items()])
        pessoas_da_area = defaultdict(list)
        gerentes_da_area = defaultdict(list)
        for i, u in enumerate(ids_usuarios):
            pessoas_da_area[area_de[u]].append(u)
            if eh_gerente(i):
                gerentes_da_area[area_de[u]].append(u)
        todas_areas = [a for e in empresas for a in areas[e] if gerentes_da_area[a]]

        linhas_proj = []
        for i in range(projetos):
            a = todas_areas[i % len(todas_areas)]
            e = next(emp for emp, lista in areas.items() if a in lista)
            linhas_proj.append({
                "nome_projeto": cifrar_texto(f"Projeto de carga {i}", e), "status": "Em andamento",
                "dono_id": gerentes_da_area[a][i % len(gerentes_da_area[a])], "empresa_id": e, "area_id": a,
                "data_inicio": date(2026, 1, 5), "prazo_final": date(2027, 3, 31),
                "orcamento_aprovado": Decimal("500000.00"), "versao": 1, "seguir_ordem_fases": True,
            })
        db.execute(insert(Projeto), linhas_proj)
        info = {pid: (dono, emp, area) for pid, dono, emp, area in
                db.execute(select(Projeto.id, Projeto.dono_id, Projeto.empresa_id, Projeto.area_id).order_by(Projeto.id))}
        ids_projetos = list(info)

        db.execute(insert(Fase), [
            {"projeto_id": p, "titulo": cifrar_texto(t, info[p][1]), "titulo_chave": chave_da_fase(t), "ordem_sequencia": o}
            for p in ids_projetos for o, t in enumerate(FASES_WATERFALL, start=1)
        ])
        db.execute(insert(Pilar), [
            {"projeto_id": p, "nome": cifrar_texto(n, info[p][1]), "nome_chave": chave_do_pilar(n), "ordem": o, "versao": 1}
            for p in ids_projetos for o, n in enumerate(PILARES_PADRAO)
        ])
        membros = []
        for p in ids_projetos:
            dono, _, area = info[p]
            membros.append({"projeto_id": p, "usuario_id": dono, "papel": PapelProjeto.EDITOR})
            for u in aleatorio.sample([x for x in pessoas_da_area[area] if x != dono], 4):
                papel = PapelProjeto.EDITOR if aleatorio.random() < 0.6 else PapelProjeto.VISUALIZADOR
                membros.append({"projeto_id": p, "usuario_id": u, "papel": papel})
        db.execute(insert(ProjetoMembro), membros)
        db.commit()

        fases = defaultdict(list)
        for fid, pid in db.execute(select(Fase.id, Fase.projeto_id).order_by(Fase.ordem_sequencia)):
            fases[pid].append(fid)
        pilares = defaultdict(list)
        for pid_, prj in db.execute(select(Pilar.id, Pilar.projeto_id)):
            pilares[prj].append(pid_)

        linhas = []
        for p in ids_projetos:
            for i in range(tarefas_por_projeto):
                ini = date(2026, 1, 5) + timedelta(days=aleatorio.randint(0, 300))
                linhas.append({
                    "fase_id": fases[p][min(i * 5 // tarefas_por_projeto, 4)],
                    "descricao": cifrar_texto(f"Tarefa {i} do projeto {p}", info[p][1]),
                    "data_inicio": ini, "data_fim": ini + timedelta(days=aleatorio.randint(1, 40)),
                    "percentual_conclusao": aleatorio.choice([0, 0, 25, 50, 100]), "pilar_id": aleatorio.choice(pilares[p]),
                    "responsavel_id": info[p][0], "versao": 1,
                })
        for lote in range(0, len(linhas), 5000):
            db.execute(insert(Tarefa), linhas[lote: lote + 5000])
        db.commit()

        tarefas = defaultdict(list)
        for tid, pid in db.execute(select(Tarefa.id, Fase.projeto_id).join(Fase)):
            tarefas[pid].append(tid)
        deps, marcos, itens = [], [], []
        for p in ids_projetos:
            e = info[p][1]
            t = sorted(tarefas[p])
            for a, b in zip(t[0:10], t[1:11]):  # uma cadeia de 10 tarefas, "fim após fim" (nunca nasce quebrada)
                deps.append({"projeto_id": p, "predecessora_id": a, "sucessora_id": b, "tipo": "fim_apos_fim"})
            marcos += [{"projeto_id": p, "titulo": cifrar_texto("Pré-entrega", e), "data": date(2026, 6, 15),
                        "forma": "bandeira", "cor": "vermelho", "versao": 1},
                       {"projeto_id": p, "titulo": cifrar_texto("Congelamento", e), "data": date(2026, 11, 2),
                        "data_fim": date(2026, 11, 20), "forma": "faixa", "cor": "cinza", "versao": 1}]
            itens += [{"projeto_id": p, "descricao": cifrar_texto(nome, e), "categoria": cat, "pilar_id": pilares[p][k],
                       "valor_orcado": Decimal(valor), "ordem": k, "versao": 1}
                      for k, (nome, cat, valor) in enumerate([("Licenças", "capex", "150000.00"),
                                                              ("Consultoria", "opex", "200000.00"),
                                                              ("Treinamento", "opex", "50000.00")])]
        db.execute(insert(DependenciaTarefa), deps)
        db.execute(insert(MarcoLinhaTempo), marcos)
        db.execute(insert(ItemOrcamento), itens)
        db.commit()
        lancs = [{"projeto_id": p, "item_id": i, "data": date(2026, 1, 5) + timedelta(days=aleatorio.randint(0, 300)),
                  "descricao": cifrar_texto("NF", info[p][1]), "valor": Decimal(aleatorio.randint(1000, 30000)),
                  "criado_por_id": None}
                 for i, p in db.execute(select(ItemOrcamento.id, ItemOrcamento.projeto_id)) for _ in range(5)]
        for lote in range(0, len(lancs), 5000):
            db.execute(insert(LancamentoOrcamento), lancs[lote: lote + 5000])
        db.commit()
    print(f"Semeado em {time.perf_counter() - inicio:.1f}s: {n_empresas} empresas (plano Essencial), {usuarios} usuários "
          f"({GERENTES_POR_EMPRESA} gerentes por empresa), {projetos} projetos, {len(linhas)} tarefas, {len(deps)} dependências, "
          f"{len(itens)} itens, {len(lancs)} lançamentos, {len(marcos)} marcos")


# ---------- Medição ----------


def _quantil(ordenados: List[float], fracao: float) -> float:
    return ordenados[min(len(ordenados) - 1, int(fracao * len(ordenados)))]


class Medidor:
    def __init__(self) -> None:
        self.tempos: Dict[str, List[float]] = defaultdict(list)
        self.status: Dict[str, Dict[int, int]] = defaultdict(lambda: defaultdict(int))
        self.exemplos_de_erro: Dict[Tuple[str, int], str] = {}

    def registrar(self, nome: str, segundos: float, status: int, corpo: str = "") -> None:
        self.tempos[nome].append(segundos * 1000)
        self.status[nome][status] += 1
        if (status >= 400 or status == 0) and (nome, status) not in self.exemplos_de_erro:
            self.exemplos_de_erro[(nome, status)] = corpo[:160]

    def exportar(self) -> Dict[str, Any]:
        return {"tempos": dict(self.tempos), "status": {k: dict(v) for k, v in self.status.items()},
                "exemplos": list(self.exemplos_de_erro.items())}

    def juntar(self, dados: Dict[str, Any]) -> None:
        for nome, tempos in dados["tempos"].items():
            self.tempos[nome].extend(tempos)
        for nome, contagem in dados["status"].items():
            for st, n in contagem.items():
                self.status[nome][st] += n
        for chave, corpo in dados["exemplos"]:
            self.exemplos_de_erro.setdefault(tuple(chave), corpo)

    def relatorio(self, titulo: str, duracao: float) -> str:
        linhas = [f"\n=== {titulo} ===", f"{'rota':<26}{'n':>6}{'p50':>8}{'p95':>8}{'p99':>8}{'máx':>8}  status"]
        total = 0
        for nome in sorted(self.tempos):
            t = sorted(self.tempos[nome])
            total += len(t)
            st = " ".join(f"{s}:{n}" for s, n in sorted(self.status[nome].items()))
            linhas.append(f"{nome:<26}{len(t):>6}{statistics.median(t):>8.0f}{_quantil(t, .95):>8.0f}{_quantil(t, .99):>8.0f}{t[-1]:>8.0f}  {st}")
        erros = sum(n for st in self.status.values() for s, n in st.items() if s >= 500 or s == 0)
        linhas.append(f"total {total} requisições em {duracao:.0f}s = {total / duracao:.1f} req/s; erros 5xx/rede: {erros}")
        for (nome, status), corpo in sorted(self.exemplos_de_erro.items()):
            linhas.append(f"  exemplo {status} em {nome}: {corpo}")
        return "\n".join(linhas)


# ---------- Usuários virtuais ----------


CSV_PEQUENO = ("Fase;Descrição;% Conclusão\n" + "".join(f"Execução;Tarefa importada {i};{i % 101}\n" for i in range(200))).encode()


class UsuarioVirtual:
    def __init__(self, cliente: Any, medidor: Medidor, indice: int, total_usuarios: int, mesmo_ip: bool) -> None:
        self.c, self.m = cliente, medidor
        self.email = f"u{indice % total_usuarios}@carga.com"
        self.gerente = eh_gerente(indice % total_usuarios)
        ip = "203.0.113.10" if mesmo_ip else f"10.{indice // 65536 % 256}.{indice // 256 % 256}.{indice % 256}"
        self.cabecalhos: Dict[str, str] = {"X-Forwarded-For": ip}
        self.projetos: List[int] = []
        self.areas: List[int] = []
        self.detalhe: Dict[int, Any] = {}

    async def pedir(self, nome: str, metodo: str, caminho: str, **kw: Any) -> Optional[Any]:
        inicio = time.perf_counter()
        try:
            r = await self.c.request(metodo, caminho, headers=self.cabecalhos, **kw)
        except Exception as exc:  # timeout, conexão recusada...
            self.m.registrar(nome, time.perf_counter() - inicio, 0, f"{type(exc).__name__}: {exc}")
            return None
        self.m.registrar(nome, time.perf_counter() - inicio, r.status_code, r.text if r.status_code >= 400 else "")
        return r

    async def entrar(self) -> bool:
        """Como a tela de login: entra, carrega quem é e a lista de projetos (a 1ª tela)."""
        r = await self.pedir("POST /auth/login", "POST", "/auth/login", data={"username": self.email, "password": SENHA})
        if r is None or r.status_code != 200:
            return False
        self.cabecalhos["Authorization"] = f"Bearer {r.json()['access_token']}"
        await self.tela_lista()
        if self.gerente:
            a = await self.pedir("GET /areas/minhas", "GET", "/areas/minhas")
            if a is not None and a.status_code == 200:
                self.areas = [x["id"] for x in a.json()]
        return True

    async def tela(self, nome: str, *pedidos: Tuple[str, str]) -> List[Optional[Any]]:
        """Uma tela: os pedidos saem juntos, como o React Query faz; mede até o último chegar."""
        inicio = time.perf_counter()
        respostas = await asyncio.gather(*(self.pedir(n, "GET", c) for n, c in pedidos))
        ok = all(r is not None and r.status_code == 200 for r in respostas)
        self.m.registrar(nome, time.perf_counter() - inicio, 200 if ok else 599)
        return list(respostas)

    async def tela_lista(self) -> None:
        _, r = await self.tela("TELA lista de projetos", ("GET /auth/me", "/auth/me"), ("GET /projetos", "/projetos?limite=20&offset=0"))
        if r is not None and r.status_code == 200:
            self.projetos = [p["id"] for p in r.json()["itens"]] or self.projetos

    async def tela_projeto(self, pid: int) -> None:
        r, _, _ = await self.tela("TELA projeto (cronograma)", ("GET /projetos/{id}", f"/projetos/{pid}"),
                                  ("GET indicadores", f"/projetos/{pid}/indicadores"),
                                  ("GET dependencias", f"/projetos/{pid}/dependencias"))
        if r is not None and r.status_code == 200:
            self.detalhe[pid] = r.json()

    async def uma_acao(self) -> None:
        if not self.projetos:
            await self.tela_lista()
            return
        pid = random.choice(self.projetos)
        if pid not in self.detalhe:  # como na tela: entra no projeto antes de abrir as abas dele
            await self.tela_projeto(pid)
            return
        secoes = set((self.detalhe[pid].get("permissoes") or {}).get("secoes") or [])
        sorteio = random.random()
        # Abas que esta pessoa não vê neste projeto viram "abrir o projeto de novo" (a tela nem mostra a aba).
        if (0.36 <= sorteio < 0.44 and "pilares" not in secoes) or (0.44 <= sorteio < 0.52 and "orcamento" not in secoes) \
                or (0.57 <= sorteio < 0.61 and "historico" not in secoes) or (0.75 <= sorteio < 0.83 and "comentarios" not in secoes):
            sorteio = 0.2
        if sorteio < 0.18:
            await self.tela_lista()
        elif sorteio < 0.36:
            await self.tela_projeto(pid)
        elif sorteio < 0.44:
            await self.pedir("GET pilares", "GET", f"/projetos/{pid}/pilares")
        elif sorteio < 0.52:
            await self.pedir("GET orcamento", "GET", f"/projetos/{pid}/orcamento")
        elif sorteio < 0.57:
            await self.pedir("GET minhas tarefas", "GET", "/tarefas/minhas?limite=20")
        elif sorteio < 0.61:
            await self.pedir("GET historico", "GET", f"/projetos/{pid}/historico?limite=20")
        elif sorteio < 0.75:
            proj = self.detalhe.get(pid)
            tarefas = [t for f in (proj or {}).get("fases", []) for t in f["tarefas"]]
            if proj and proj.get("permissoes", {}).get("editar") and tarefas:
                t = random.choice(tarefas)
                await self.pedir("PATCH tarefa", "PATCH", f"/projetos/{pid}/tarefas/{t['id']}",
                                 json={"percentual_conclusao": random.choice([0, 25, 50, 75, 100]), "versao": t["versao"]})
            else:
                await self.tela_projeto(pid)
        elif sorteio < 0.83:
            await self.pedir("POST comentario", "POST", f"/projetos/{pid}/comentarios", json={"texto": "Atualização da carga"})
        elif sorteio < 0.88:
            proj = self.detalhe.get(pid)
            if proj and proj.get("permissoes", {}).get("editar"):
                r = await self.pedir("GET orcamento", "GET", f"/projetos/{pid}/orcamento")
                if r is not None and r.status_code == 200 and r.json()["itens"]:
                    item = random.choice(r.json()["itens"])
                    await self.pedir("POST lancamento", "POST", f"/projetos/{pid}/orcamento/lancamentos", json={
                        "item_id": item["id"], "valor": f"{random.randint(100, 5000)}.00",
                        "data": "2026-11-16", "descricao": "Gasto da carga"})
        elif sorteio < 0.92:
            await self.pedir("GET relatorio (PDF)", "GET", f"/projetos/{pid}/relatorio")
        elif sorteio < 0.96:
            await self.pedir("GET exportar (xlsx)", "GET", f"/projetos/{pid}/exportar")
        elif self.gerente and self.areas:
            r = await self.pedir("POST importar (fila)", "POST", "/projetos/importar",
                                 data={"nome_projeto": "Importado na carga", "prazo_final": "2027-06-30",
                                       "area_id": str(random.choice(self.areas))},
                                 files={"arquivo": ("p.csv", CSV_PEQUENO, "text/csv")})
            if r is not None and r.status_code == 202:
                imp = r.json()["id"]
                for _ in range(40):  # acompanha a fila como a tela faz
                    await asyncio.sleep(0.5)
                    s = await self.pedir("GET importacao (status)", "GET", f"/importacoes/{imp}")
                    if s is None or s.status_code != 200 or s.json()["status"] in ("concluida", "falhou"):
                        if s is not None and s.status_code == 200 and s.json()["status"] == "falhou":
                            self.m.registrar("importacao falhou", 0, 599, s.text)
                        break
        else:
            await self.tela_lista()

    async def viver(self, ate: float) -> None:
        await asyncio.sleep(random.random() * 2)  # não chegam todos no mesmo milissegundo
        if not await self.entrar():
            return
        while time.perf_counter() < ate:
            await self.uma_acao()
            await asyncio.sleep(random.uniform(0.2, 1.0))


async def rodar(url: str, fases: List[Tuple[int, int]], total_usuarios: int, mesmo_ip: bool) -> None:
    import httpx

    for quantos, segundos in fases:
        medidor = Medidor()
        limites = httpx.Limits(max_connections=quantos + 10, max_keepalive_connections=quantos + 10)
        async with httpx.AsyncClient(base_url=url, timeout=60, limits=limites) as cliente:
            inicio = time.perf_counter()
            ate = inicio + segundos
            await asyncio.gather(*(UsuarioVirtual(cliente, medidor, i, total_usuarios, mesmo_ip).viver(ate)
                                   for i in range(quantos)))
            print(medidor.relatorio(f"{quantos} usuários simultâneos por {segundos}s", time.perf_counter() - inicio), flush=True)


async def _parte_da_entrada(url: str, indices: List[int], usuarios: int, chegada: float, uso: int,
                            pausa: Tuple[float, float], fila: Any) -> None:
    """Uma parte das pessoas, num processo só (ver `entrada`)."""
    import httpx

    limites = httpx.Limits(max_connections=len(indices) + 10, max_keepalive_connections=len(indices) + 10)
    # Sempre por IPv4: no teste contra o servidor, o Caddy só aceita o IP simulado vindo do IP de quem testa,
    # que o carga-servidor.sh descobre pelo SSH (IPv4).
    transporte = httpx.AsyncHTTPTransport(limits=limites, local_address="0.0.0.0", retries=0)
    async with httpx.AsyncClient(base_url=url, timeout=60, transport=transporte) as cliente:
        m_entrada = Medidor()
        pessoas = [UsuarioVirtual(cliente, m_entrada, i, usuarios, False) for i in indices]

        async def chegar(p: UsuarioVirtual) -> bool:
            await asyncio.sleep(random.random() * chegada)
            return await p.entrar()

        entraram = await asyncio.gather(*(chegar(p) for p in pessoas))
        fila.put(("entrou", sum(entraram), m_entrada.exportar()))

        m_uso = Medidor()
        ativos = [p for p, ok in zip(pessoas, entraram) if ok]
        for p in ativos:
            p.m = m_uso
        ate = time.perf_counter() + uso

        async def usar(p: UsuarioVirtual) -> None:
            await asyncio.sleep(random.uniform(*pausa))
            while time.perf_counter() < ate:
                await p.uma_acao()
                await asyncio.sleep(random.uniform(*pausa))

        await asyncio.gather(*(usar(p) for p in ativos))
        fila.put(("fim", len(ativos), m_uso.exportar()))


def _processo_da_entrada(*args: Any) -> None:
    asyncio.run(_parte_da_entrada(*args))


def entrada(url: str, usuarios: int, chegada: float, uso: int, pausa: Tuple[float, float],
            sinal: Optional[str], processos: int) -> None:
    """Os N usuários entram (espalhados em `chegada` segundos) e, todos logados, usam ao mesmo tempo
    por `uso` segundos com pausas de `pausa` segundos entre um clique e outro. Ao terminar a entrada,
    cria o arquivo `sinal` (o carga.sh mede a tela no navegador nesse momento).

    As pessoas se dividem em `processos` processos: um processo Python sozinho não dá conta de 500
    conexões e a fila DELE aparecia como lentidão do servidor (teste de 22/12/2026)."""
    import multiprocessing

    contexto = multiprocessing.get_context("spawn")
    fila = contexto.Queue()
    partes = [list(range(k, usuarios, processos)) for k in range(processos)]
    filhos = [contexto.Process(target=_processo_da_entrada, args=(url, parte, usuarios, chegada, uso, pausa, fila))
              for parte in partes if parte]
    inicio = time.perf_counter()
    for f in filhos:
        f.start()

    def colher(tipo: str) -> Tuple[int, Medidor]:
        total, medidor = 0, Medidor()
        for _ in filhos:
            recebido, quantos, dados = fila.get()
            assert recebido == tipo, recebido
            total += quantos
            medidor.juntar(dados)
        return total, medidor

    entraram, m_entrada = colher("entrou")
    print(m_entrada.relatorio(f"Entrada: {usuarios} pessoas entrando em {chegada:.0f}s ({entraram} conseguiram; "
                              f"{len(filhos)} processos simulando)", time.perf_counter() - inicio), flush=True)
    if sinal:
        open(sinal, "w").close()
    inicio = time.perf_counter()
    ativos, m_uso = colher("fim")
    for f in filhos:
        f.join()
    print(m_uso.relatorio(f"Uso: {ativos} pessoas logadas usando ao mesmo tempo por {uso}s "
                          f"(pausa de {pausa[0]:g} a {pausa[1]:g}s entre cliques)", time.perf_counter() - inicio), flush=True)


async def login_mesmo_ip(url: str, quantos: int, total_usuarios: int) -> None:
    """Um escritório inteiro atrás do mesmo IP entrando às 9h."""
    import httpx

    medidor = Medidor()
    async with httpx.AsyncClient(base_url=url, timeout=60) as cliente:
        inicio = time.perf_counter()
        await asyncio.gather(*(UsuarioVirtual(cliente, medidor, i, total_usuarios, True).entrar() for i in range(quantos)))
        print(medidor.relatorio(f"{quantos} logins ao mesmo tempo, todos do mesmo IP", time.perf_counter() - inicio))


def servidor(log: str, de: float, ate: float, titulo: str) -> None:
    """Quanto a própria API levou para responder (log de acesso), entre dois instantes (epoch)."""
    import json
    from datetime import datetime

    medidor = Medidor()
    with open(log) as f:
        for linha in f:
            if '"pmo.acesso"' not in linha:
                continue
            r = json.loads(linha)
            if r.get("rota") == "/saude" or not de <= datetime.fromisoformat(r["ts"]).timestamp() < ate:
                continue
            medidor.registrar(f"{r['metodo']} {r['rota']}"[:25], r["duracao_ms"] / 1000, r["status"])
    print(medidor.relatorio(f"Medido pela API: {titulo}", max(1.0, ate - de)))


def main() -> None:
    a = argparse.ArgumentParser(description="Teste de carga do PMO (banco descartável)")
    sub = a.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("semear")
    s.add_argument("--usuarios", type=int, default=500)
    s.add_argument("--projetos", type=int, default=2000)
    s.add_argument("--tarefas", type=int, default=25)
    r = sub.add_parser("rodar")
    r.add_argument("--url", default="http://localhost:8200")
    r.add_argument("--fases", default="50:60,150:60,300:60", help="usuários:segundos, separados por vírgula")
    r.add_argument("--usuarios", type=int, default=400)
    r.add_argument("--mesmo-ip", action="store_true")
    e = sub.add_parser("entrada")
    e.add_argument("--url", default="http://localhost:8200")
    e.add_argument("--usuarios", type=int, default=500)
    e.add_argument("--chegada", type=float, default=10, help="segundos em que as entradas se espalham")
    e.add_argument("--uso", type=int, default=120, help="segundos de uso com todos logados")
    e.add_argument("--pausa", default="3:8", help="mín:máx segundos entre um clique e outro")
    e.add_argument("--sinal", help="arquivo criado quando todos tiverem entrado")
    e.add_argument("--processos", type=int, default=max(1, (os.cpu_count() or 2) // 2),
                   help="processos simulando as pessoas (um só vira o gargalo do próprio teste)")
    v = sub.add_parser("servidor")
    v.add_argument("--log", required=True)
    v.add_argument("--de", type=float, required=True)
    v.add_argument("--ate", type=float, required=True)
    v.add_argument("--titulo", default="")
    m = sub.add_parser("login-mesmo-ip")
    m.add_argument("--url", default="http://localhost:8200")
    m.add_argument("--quantos", type=int, default=120)
    m.add_argument("--usuarios", type=int, default=400)
    args = a.parse_args()
    if args.cmd == "semear":
        semear(args.usuarios, args.projetos, args.tarefas)
    elif args.cmd == "rodar":
        fases = [tuple(int(x) for x in f.split(":")) for f in args.fases.split(",")]
        asyncio.run(rodar(args.url, fases, args.usuarios, args.mesmo_ip))
    elif args.cmd == "servidor":
        servidor(args.log, args.de, args.ate, args.titulo)
    elif args.cmd == "entrada":
        pausa = tuple(float(x) for x in args.pausa.split(":"))
        entrada(args.url, args.usuarios, args.chegada, args.uso, (pausa[0], pausa[1]), args.sinal, args.processos)
    else:
        asyncio.run(login_mesmo_ip(args.url, args.quantos, args.usuarios))


if __name__ == "__main__":
    main()

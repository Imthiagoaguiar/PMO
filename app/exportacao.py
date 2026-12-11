"""
Exportação do projeto para Excel (.xlsx), em abas:

  Resumo · Cronograma · Fases · Responsáveis · Dependências · Pilares · Marcos · Prazo final · Equipe · Comentários
  e, com orçamento: Resumo do orçamento · Itens do orçamento · Mês a mês · Orçado por mês · Lançamentos

- "Cronograma" mantém as 7 colunas da importação nas primeiras posições: dá para editar e reimportar
  (a importação procura a aba "Cronograma" e ignora as colunas a mais, que são só para leitura).
- Só sai o que a pessoa pode ver: cada aba opcional depende da parte do projeto liberada para ela.
- Projetos grandes (100 mil tarefas): o cronograma é lido do banco em lotes e as contas (por fase, pessoa
  e situação) saem da mesma passada; a planilha é gravada no modo contínuo do openpyxl (linha a linha).
  O "Resumo" é a primeira aba mas é preenchido por último: no modo contínuo cada aba tem o seu arquivo.
"""

import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo

import openpyxl
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, NamedStyle, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app import services, tempo, tempos
from app.config import settings
from app.models import (
    AlteracaoPrazo, Area, Comentario, DependenciaTarefa, Fase, FarolPilar, ItemOrcamento,
    FormaMarco, PapelProjeto, Pilar, Projeto, ProjetoMembro, Tarefa, TipoDependencia, Usuario,
)
from app.security import agora_utc

# Paleta do sistema (Ocean Blue, Aqua, Soft White, Charcoal).
OCEANO, AQUA_CLARO, CINZA_TEXTO = "1F4B5D", "E3F5FB", "586367"
VERMELHO, VERDE, AMBAR = "B42318", "1E7B45", "8A5A00"

# Minúsculas: o Excel aceita as duas formas, mas o Numbers e o Google Planilhas leem "DD" como o dia do ano.
FORMATO_DATA = "dd/mm/yyyy"
FORMATO_DATA_HORA = "dd/mm/yyyy hh:mm"
FORMATO_PERCENTUAL = "0%"
FORMATO_REAIS = '"R$" #,##0.00;-"R$" #,##0.00'

SEM_RESPONSAVEL = "(sem responsável)"

# Situação de cada tarefa, na ordem em que aparece nos totais.
CONCLUIDA, ATRASADA, AGUARDANDO, EM_ANDAMENTO, A_INICIAR, SEM_DATA = (
    "Concluída", "Atrasada", "Aguardando", "Em andamento", "A iniciar", "Sem data")
SITUACOES = (CONCLUIDA, EM_ANDAMENTO, A_INICIAR, AGUARDANDO, ATRASADA, SEM_DATA)

NOME_FAROL = {FarolPilar.VERDE: "Verde", FarolPilar.AMARELO: "Amarelo", FarolPilar.VERMELHO: "Vermelho"}
NOME_PAPEL = {PapelProjeto.EDITOR: "Editor", PapelProjeto.VISUALIZADOR: "Visualizador"}
REGRA_DEPENDENCIA = {
    TipoDependencia.INICIO_APOS_FIM: "Só começa depois que a outra terminar",
    TipoDependencia.FIM_APOS_FIM: "Só termina depois que a outra terminar",
}


# ---------- Estilos ----------

def _estilos() -> List[NamedStyle]:
    return [
        NamedStyle(name="pmo_cabecalho", font=Font(bold=True, color="FFFFFF"),
                   fill=PatternFill("solid", fgColor=OCEANO),
                   alignment=Alignment(vertical="center", wrap_text=True)),
        NamedStyle(name="pmo_titulo", font=Font(bold=True, size=16, color=OCEANO)),
        NamedStyle(name="pmo_secao", font=Font(bold=True, size=12, color=OCEANO), fill=PatternFill("solid", fgColor=AQUA_CLARO)),
        NamedStyle(name="pmo_nota", font=Font(italic=True, color=CINZA_TEXTO)),
        NamedStyle(name="pmo_rotulo", font=Font(color=CINZA_TEXTO)),
        NamedStyle(name="pmo_total", font=Font(bold=True)),
        NamedStyle(name="pmo_quebra", alignment=Alignment(wrap_text=True, vertical="top")),
        NamedStyle(name="pmo_atrasada", font=Font(bold=True, color=VERMELHO)),
        NamedStyle(name="pmo_concluida", font=Font(color=VERDE)),
        NamedStyle(name="pmo_aguardando", fill=PatternFill("solid", fgColor=AQUA_CLARO)),
        NamedStyle(name="pmo_alerta", font=Font(bold=True, color=AMBAR)),
    ]


def registrar_estilos(livro: Any) -> None:
    """Registra os estilos uma vez por livro (servem também para as abas do orçamento)."""
    if "pmo_cabecalho" in livro.named_styles:
        return
    for estilo in _estilos():
        livro.add_named_style(estilo)


ESTILO_SITUACAO = {ATRASADA: "pmo_atrasada", CONCLUIDA: "pmo_concluida", AGUARDANDO: "pmo_aguardando"}


def celula(aba: Any, valor: Any, estilo: Optional[str] = None, formato: Optional[str] = None) -> Any:
    """Célula com estilo e/ou formato; texto que poderia virar fórmula sai como texto (Formula Injection)."""
    if valor is not None and estilo is None and formato is None:
        return services.celula_texto_seguro(aba, valor)
    c = WriteOnlyCell(aba, value=valor)
    if isinstance(valor, str) and valor.startswith(services.CARACTERES_DE_FORMULA):
        c.data_type, c.quotePrefix = "s", True
    if estilo:
        c.style = estilo
    if formato:
        c.number_format = formato
    return c


def data(aba: Any, valor: Optional[date]) -> Any:
    return None if valor is None else celula(aba, valor, formato=FORMATO_DATA)


def _local(instante: datetime) -> datetime:
    """Instante UTC -> data e hora no fuso do sistema, sem fuso (o Excel não guarda fuso)."""
    return (instante.astimezone(ZoneInfo(settings.fuso_horario)) if instante.tzinfo else instante).replace(tzinfo=None)


def dia_local(instante: datetime) -> date:
    return _local(instante).date()


def data_hora(aba: Any, valor: Optional[datetime]) -> Any:
    return None if valor is None else celula(aba, _local(valor), formato=FORMATO_DATA_HORA)


def percentual(aba: Any, valor: Optional[float]) -> Any:
    """50 -> 50% (guardado como 0,5, para o Excel somar e fazer gráfico)."""
    return None if valor is None else celula(aba, round(valor / 100, 4), formato=FORMATO_PERCENTUAL)


def reais(aba: Any, valor: Any) -> Any:
    return None if valor is None else celula(aba, valor, formato=FORMATO_REAIS)


class Tabela:
    """Aba de tabela: cabeçalho colorido e congelado, larguras, e filtro em todas as colunas ao fechar."""

    def __init__(self, livro: Any, nome: str, colunas: Sequence[Tuple[str, int]]):
        self.aba = livro.create_sheet(nome)
        self.colunas = len(colunas)
        for i, (_, largura) in enumerate(colunas, 1):
            self.aba.column_dimensions[get_column_letter(i)].width = largura
        self.aba.freeze_panes = "A2"
        self.aba.append([celula(self.aba, titulo, "pmo_cabecalho") for titulo, _ in colunas])
        self.linhas = 0

    def append(self, linha: Iterable[Any]) -> None:
        self.aba.append(list(linha))
        self.linhas += 1

    def fechar(self) -> None:
        if self.linhas:
            self.aba.auto_filter.ref = f"A1:{get_column_letter(self.colunas)}{self.linhas + 1}"


def cabecalho_simples(aba: Any, titulos: Sequence[str]) -> None:
    """Linha de cabeçalho com o estilo da exportação (para as abas do orçamento)."""
    registrar_estilos(aba.parent)
    aba.append([celula(aba, t, "pmo_cabecalho") for t in titulos])


# ---------- Contas da passada pelo cronograma ----------

@dataclass
class Conta:
    total: int = 0
    soma_pct: int = 0
    situacoes: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    inicio: Optional[date] = None
    fim: Optional[date] = None
    dias_atraso: int = 0          # das tarefas abertas e atrasadas
    proximo_prazo: Optional[date] = None  # o término mais próximo, de hoje em diante, entre as abertas

    def somar(self, situacao: str, pct: int, inicio: Optional[date], fim: Optional[date], atraso: int, hoje: date) -> None:
        self.total += 1
        self.soma_pct += pct
        self.situacoes[situacao] += 1
        if inicio and (self.inicio is None or inicio < self.inicio):
            self.inicio = inicio
        if fim and (self.fim is None or fim > self.fim):
            self.fim = fim
        if situacao == ATRASADA:
            self.dias_atraso += atraso
        if pct < 100 and fim and fim >= hoje and (self.proximo_prazo is None or fim < self.proximo_prazo):
            self.proximo_prazo = fim

    @property
    def avanco(self) -> float:
        return round(self.soma_pct / self.total, 1) if self.total else 0.0


def situacao_da_tarefa(pct: int, inicio: Optional[date], fim: Optional[date], aguardando: bool, hoje: date) -> str:
    """Mesmo critério do painel: atrasada = término vencido e não concluída (vem antes de "aguardando")."""
    if pct >= 100:
        return CONCLUIDA
    if fim and fim < hoje:
        return ATRASADA
    if aguardando:
        return AGUARDANDO
    if not inicio and not fim:
        return SEM_DATA
    if pct > 0 or (inicio and inicio <= hoje):
        return EM_ANDAMENTO
    return A_INICIAR


def dias_de_atraso(pct: int, fim: Optional[date], concluida_em: Optional[datetime], hoje: date) -> Optional[int]:
    """Aberta: dias desde o término previsto. Concluída: quantos dias depois do previsto foi entregue."""
    if fim is None:
        return None
    if pct >= 100:
        if concluida_em is None:
            return None
        return max((dia_local(concluida_em) - fim).days, 0) or None
    return (hoje - fim).days if fim < hoje else None


# ---------- Livro ----------

COLUNAS_CRONOGRAMA = [
    # As 7 primeiras são as da importação (services.COLUNAS_EXPORTACAO), nesta ordem.
    ("Fase", 18), ("Descrição", 50), ("Data Início", 13), ("Data Fim", 13), ("Responsável", 24),
    ("% Conclusão", 12), ("Pilar", 16),
    ("Dias úteis", 10), ("Situação", 14), ("Dias de atraso", 11), ("Depende de", 40), ("Concluída em", 13),
]


def exportar(db: Session, projeto: Projeto, secoes: FrozenSet[str], usuario: Optional[Usuario] = None) -> bytes:
    hoje = tempo.hoje()
    livro = openpyxl.Workbook(write_only=True)
    registrar_estilos(livro)
    resumo = livro.create_sheet("Resumo")  # preenchido no fim, com as contas do cronograma
    abas: List[Tuple[str, str]] = []  # (nome, o que tem) para o índice no Resumo

    # Dependências: poucas por tarefa, cabem na memória mesmo em projeto grande.
    pred, suc = aliased(Tarefa), aliased(Tarefa)
    fase_pred, fase_suc = aliased(Fase), aliased(Fase)
    deps = db.execute(
        select(DependenciaTarefa.sucessora_id, DependenciaTarefa.tipo, pred.descricao, pred.percentual_conclusao,
               fase_pred.titulo, suc.descricao, fase_suc.titulo)
        .join(pred, pred.id == DependenciaTarefa.predecessora_id).join(fase_pred, fase_pred.id == pred.fase_id)
        .join(suc, suc.id == DependenciaTarefa.sucessora_id).join(fase_suc, fase_suc.id == suc.fase_id)
        .where(DependenciaTarefa.projeto_id == projeto.id)
        .order_by(fase_suc.ordem_sequencia, suc.id, DependenciaTarefa.id)
    ).all()
    depende_de: Dict[int, List[str]] = defaultdict(list)
    aguardando: Set[int] = set()
    for sucessora_id, _tipo, nome_pred, pct_pred, *_ in deps:
        depende_de[sucessora_id].append(nome_pred)
        if pct_pred < 100:
            aguardando.add(sucessora_id)

    # ----- Cronograma (e as contas para Resumo, Fases e Responsáveis) -----
    crono = Tabela(livro, "Cronograma", COLUNAS_CRONOGRAMA)
    a = crono.aba
    total = Conta()
    por_fase: Dict[str, Conta] = defaultdict(Conta)
    por_pessoa: Dict[str, Conta] = defaultdict(Conta)
    consulta = (
        select(Tarefa.id, Fase.titulo, Tarefa.descricao, Tarefa.data_inicio, Tarefa.data_fim, Usuario.nome,
               Tarefa.responsavel, Tarefa.percentual_conclusao, Pilar.nome, Tarefa.concluida_em)  # responsável cifrado: coalesce no Python
        .join(Fase, Tarefa.fase_id == Fase.id)
        .outerjoin(Usuario, Tarefa.responsavel_id == Usuario.id)
        .outerjoin(Pilar, Tarefa.pilar_id == Pilar.id)
        .where(Fase.projeto_id == projeto.id)
        .order_by(Fase.ordem_sequencia, Tarefa.id)
        .execution_options(yield_per=services.LOTE_EXPORTACAO)
    )
    for tid, fase, descricao, inicio, fim, nome_usuario, responsavel_livre, pct, pilar, concluida_em in db.execute(consulta):
        responsavel = nome_usuario or responsavel_livre
        situacao = situacao_da_tarefa(pct, inicio, fim, tid in aguardando, hoje)
        atraso = dias_de_atraso(pct, fim, concluida_em, hoje)
        for conta in (total, por_fase[fase], por_pessoa[responsavel or SEM_RESPONSAVEL]):
            conta.somar(situacao, pct, inicio, fim, atraso or 0, hoje)
        crono.append([
            celula(a, fase), celula(a, descricao), data(a, inicio), data(a, fim), celula(a, responsavel), pct,
            celula(a, pilar),
            tempos.dias_uteis(inicio, fim) if inicio and fim else None,
            celula(a, situacao, ESTILO_SITUACAO.get(situacao)),
            atraso,
            celula(a, "; ".join(depende_de[tid])) if tid in depende_de else None,
            data(a, dia_local(concluida_em)) if pct >= 100 and concluida_em else None,
        ])
    crono.fechar()
    abas.append(("Cronograma", "Todas as tarefas. Dá para editar e reimportar (as colunas depois de Pilar são só leitura)."))

    # ----- Fases -----
    fases = Tabela(livro, "Fases", [
        ("Fase", 22), ("Tarefas", 9), ("Concluídas", 11), ("Em andamento", 13), ("A iniciar", 10), ("Aguardando", 12),
        ("Atrasadas", 10), ("Sem data", 10), ("Avanço", 9), ("Início", 12), ("Término", 12),
    ])
    for f in projeto.fases:
        c = por_fase.get(f.titulo, Conta())
        s = c.situacoes
        fases.append([celula(fases.aba, f.titulo), c.total, s[CONCLUIDA], s[EM_ANDAMENTO], s[A_INICIAR], s[AGUARDANDO],
                      celula(fases.aba, s[ATRASADA], "pmo_atrasada" if s[ATRASADA] else None), s[SEM_DATA],
                      percentual(fases.aba, c.avanco), data(fases.aba, c.inicio), data(fases.aba, c.fim)])
    fases.fechar()
    abas.append(("Fases", "Andamento de cada fase: tarefas por situação, avanço e período."))

    # ----- Responsáveis -----
    pessoas = Tabela(livro, "Responsáveis", [
        ("Responsável", 28), ("Tarefas", 9), ("Concluídas", 11), ("Em aberto", 10), ("Atrasadas", 10),
        ("Dias de atraso (soma)", 14), ("Avanço", 9), ("Próximo prazo", 13),
    ])
    ordem = sorted(por_pessoa.items(), key=lambda kv: (kv[0] == SEM_RESPONSAVEL, -kv[1].situacoes[ATRASADA],
                                                      -kv[1].dias_atraso, kv[0].casefold()))
    for nome, c in ordem:
        atrasadas = c.situacoes[ATRASADA]
        pessoas.append([celula(pessoas.aba, nome), c.total, c.situacoes[CONCLUIDA], c.total - c.situacoes[CONCLUIDA],
                        celula(pessoas.aba, atrasadas, "pmo_atrasada" if atrasadas else None), c.dias_atraso or None,
                        percentual(pessoas.aba, c.avanco), data(pessoas.aba, c.proximo_prazo)])
    pessoas.fechar()
    abas.append(("Responsáveis", "Carga e atrasos de cada pessoa (mais atrasos primeiro)."))

    # ----- Dependências -----
    if deps:
        dep = Tabela(livro, "Dependências", [
            ("Tarefa", 40), ("Fase", 16), ("Depende de", 40), ("Fase da outra", 16), ("Regra", 34), ("Situação", 30),
        ])
        for _sid, tipo, nome_pred, pct_pred, f_pred, nome_suc, f_suc in deps:
            livre = pct_pred >= 100
            dep.append([celula(dep.aba, nome_suc), celula(dep.aba, f_suc), celula(dep.aba, nome_pred), celula(dep.aba, f_pred),
                        REGRA_DEPENDENCIA[tipo],
                        celula(dep.aba, "Liberada (a outra já terminou)" if livre else f"Aguardando (a outra está em {pct_pred}%)",
                               None if livre else "pmo_aguardando")])
        dep.fechar()
        abas.append(("Dependências", "Quais tarefas esperam outras e se já estão liberadas."))

    # ----- Pilares -----
    pilares = []
    if "pilares" in secoes:
        pilares = services.calcular_pilares(db, projeto, services.listar_pilares(db, projeto.id), hoje)
        if "orcamento" not in secoes:
            pilares = services.sem_financeiro(pilares)
    if pilares:
        financeiro = "orcamento" in secoes
        colunas = [("Pilar", 22), ("Farol", 10), ("Status", 50), ("Atualizado em", 16), ("Atualizado por", 20),
                   ("Tarefas", 9), ("Concluídas", 11), ("Atrasadas", 10), ("Avanço", 9)]
        if financeiro:
            colunas += [("Orçado", 16), ("Realizado", 16), ("Desvio", 16), ("Execução", 10)]
        pil = Tabela(livro, "Pilares", colunas)
        p_aba = pil.aba
        for p in pilares:
            farol = NOME_FAROL.get(p.farol) if p.farol else None
            linha = [celula(p_aba, p.nome),
                     celula(p_aba, farol, {"Vermelho": "pmo_atrasada", "Amarelo": "pmo_alerta", "Verde": "pmo_concluida"}.get(farol or "")),
                     celula(p_aba, p.status_texto, "pmo_quebra") if p.status_texto else None,
                     data_hora(p_aba, p.status_atualizado_em),
                     celula(p_aba, p.status_atualizado_por.nome) if p.status_atualizado_por else None,
                     p.total_tarefas, p.tarefas_concluidas,
                     celula(p_aba, p.tarefas_atrasadas, "pmo_atrasada" if p.tarefas_atrasadas else None),
                     percentual(p_aba, p.percentual_conclusao)]
            if financeiro:
                linha += [reais(p_aba, p.valor_orcado), reais(p_aba, p.valor_realizado), reais(p_aba, p.desvio),
                          percentual(p_aba, p.execucao_financeira)]
            pil.append(linha)
        pil.fechar()
        abas.append(("Pilares", "Farol, status e andamento de cada pilar" + (", com o financeiro." if financeiro else ".")))

    # ----- Marcos e prazo final (partes da linha do tempo) -----
    if "linha_do_tempo" in secoes:
        marcos = sorted(projeto.marcos, key=lambda m: (m.data, m.id))
        if marcos:
            mar = Tabela(livro, "Marcos", [("Data", 12), ("Até", 12), ("Marco", 36), ("Tipo", 10), ("Descrição", 60)])
            for m in marcos:
                mar.append([data(mar.aba, m.data), data(mar.aba, m.data_fim), celula(mar.aba, m.titulo),
                            "Período" if m.forma == FormaMarco.FAIXA else "Marco",
                            celula(mar.aba, m.descricao, "pmo_quebra") if m.descricao else None])
            mar.fechar()
            abas.append(("Marcos", "Marcos e períodos da linha do tempo."))

        mudancas = db.execute(
            select(AlteracaoPrazo, Usuario.nome).outerjoin(Usuario, Usuario.id == AlteracaoPrazo.alterado_por_id)
            .where(AlteracaoPrazo.projeto_id == projeto.id).order_by(AlteracaoPrazo.criado_em, AlteracaoPrazo.id)
        ).all()
        if mudancas:
            pz = Tabela(livro, "Prazo final", [("Quando", 17), ("Prazo anterior", 14), ("Prazo novo", 13),
                                               ("Diferença (dias)", 14), ("Motivo", 60), ("Por", 22)])
            for m, por in mudancas:
                dif = (m.prazo_novo - m.prazo_anterior).days if m.prazo_anterior else None
                pz.append([data_hora(pz.aba, m.criado_em), data(pz.aba, m.prazo_anterior), data(pz.aba, m.prazo_novo),
                           celula(pz.aba, dif, "pmo_atrasada" if dif and dif > 0 else None),
                           celula(pz.aba, m.motivo or ("Prazo definido" if m.prazo_anterior is None else None), "pmo_quebra"),
                           celula(pz.aba, por)])
            pz.fechar()
            abas.append(("Prazo final", "Cada definição e mudança do prazo final, com o motivo."))

    # ----- Equipe -----
    if "membros" in secoes:
        membros = db.execute(
            select(ProjetoMembro, Usuario).join(Usuario, Usuario.id == ProjetoMembro.usuario_id)
            .where(ProjetoMembro.projeto_id == projeto.id)
        ).all()
        eq = Tabela(livro, "Equipe", [("Nome", 28), ("E-mail", 32), ("Papel", 14), ("No projeto desde", 16)])
        for membro, u in sorted(membros, key=lambda mu: (mu[1].id != projeto.dono_id, mu[1].nome.casefold())):
            papel = "Dono" if u.id == projeto.dono_id else NOME_PAPEL.get(membro.papel, str(membro.papel))
            eq.append([celula(eq.aba, u.nome), celula(eq.aba, u.email), papel, data(eq.aba, dia_local(membro.adicionado_em))])
        eq.fechar()
        abas.append(("Equipe", "Quem participa do projeto e com qual papel."))

    # ----- Comentários -----
    if "comentarios" in secoes:
        autor, tarefa = aliased(Usuario), aliased(Tarefa)
        comentarios = db.execute(
            select(Comentario.criado_em, autor.nome, tarefa.descricao, Comentario.texto)
            .outerjoin(autor, autor.id == Comentario.autor_id).outerjoin(tarefa, tarefa.id == Comentario.tarefa_id)
            .where(Comentario.projeto_id == projeto.id)
            .order_by(Comentario.criado_em.desc(), Comentario.id.desc())
            .execution_options(yield_per=services.LOTE_EXPORTACAO)
        )
        com: Optional[Tabela] = None
        for quando, nome_autor, nome_tarefa, texto in comentarios:
            if com is None:
                com = Tabela(livro, "Comentários", [("Data", 17), ("Autor", 22), ("Tarefa", 34), ("Comentário", 80)])
            com.append([data_hora(com.aba, quando), celula(com.aba, nome_autor),
                        celula(com.aba, nome_tarefa or "(projeto)"), celula(com.aba, texto, "pmo_quebra")])
        if com is not None:
            com.fechar()
            abas.append(("Comentários", "Comentários do projeto e das tarefas (os mais novos primeiro)."))

    # ----- Orçamento -----
    tem_orcamento = "orcamento" in secoes and db.scalar(
        select(ItemOrcamento.id).where(ItemOrcamento.projeto_id == projeto.id).limit(1)) is not None
    if tem_orcamento:
        from app import orcamento  # importa services: aqui dentro evita o ciclo

        orcamento.escrever_planilha(livro, db, projeto)
        abas.append(("Resumo do orçamento … Lançamentos", "Orçado x realizado (CAPEX/OPEX), itens, mês a mês e lançamentos."))

    _escrever_resumo(db, resumo, projeto, secoes, usuario, total, abas, hoje)

    buffer = io.BytesIO()
    livro.save(buffer)
    return buffer.getvalue()


def _escrever_resumo(db: Session, aba: Any, projeto: Projeto, secoes: FrozenSet[str], usuario: Optional[Usuario],
                     total: Conta, abas: List[Tuple[str, str]], hoje: date) -> None:
    aba.column_dimensions["A"].width = 34
    aba.column_dimensions["B"].width = 22
    aba.column_dimensions["C"].width = 70

    def linha(rotulo: str, valor: Any = None, nota: Optional[str] = None) -> None:
        aba.append([celula(aba, rotulo, "pmo_rotulo"), valor, celula(aba, nota, "pmo_nota") if nota else None])

    def secao(titulo: str) -> None:
        aba.append([])
        aba.append([celula(aba, titulo, "pmo_secao"), celula(aba, None, "pmo_secao"), celula(aba, None, "pmo_secao")])

    agora = agora_utc().astimezone(ZoneInfo(settings.fuso_horario))
    aba.append([celula(aba, projeto.nome_projeto, "pmo_titulo")])
    por = f" por {usuario.nome}" if usuario else ""
    aba.append([celula(aba, f"Exportado em {agora:%d/%m/%Y às %H:%M}{por}.", "pmo_nota")])

    secao("Projeto")
    area = db.scalar(select(Area.nome).where(Area.id == projeto.area_id)) if projeto.area_id else None
    if area:
        linha("Área", celula(aba, area))
    linha("Dono", celula(aba, projeto.dono.nome if projeto.dono else None))
    linha("Status", projeto.status.value if hasattr(projeto.status, "value") else projeto.status)
    linha("Início", data(aba, projeto.data_inicio))
    linha("Prazo final", data(aba, projeto.prazo_final))
    linha("Término previsto pelo cronograma", data(aba, total.fim), "A última data de término entre as tarefas.")
    if projeto.prazo_final and total.fim:
        folga = (projeto.prazo_final - total.fim).days
        linha("Folga até o prazo final (dias)", celula(aba, folga, "pmo_atrasada" if folga < 0 else None),
              "Negativo: o cronograma termina depois do prazo final." if folga < 0 else None)
    if projeto.prazo_final:
        restantes = (projeto.prazo_final - hoje).days
        linha("Dias até o prazo final", restantes, "O prazo final já passou." if restantes < 0 else None)
    if "orcamento" in secoes and projeto.orcamento_aprovado is not None:
        linha("Orçamento aprovado", reais(aba, projeto.orcamento_aprovado))

    secao("Andamento")
    linha("Avanço geral", percentual(aba, total.avanco), "Média do % de conclusão das tarefas.")
    linha("Tarefas", total.total)
    for situacao in SITUACOES:
        n = total.situacoes[situacao]
        estilo = "pmo_atrasada" if situacao == ATRASADA and n else None
        nota = {AGUARDANDO: "Esperando outra tarefa terminar.", SEM_DATA: "Sem início nem término definidos.",
                ATRASADA: "Término já passou e a tarefa não está concluída."}.get(situacao)
        linha(f"   {situacao}", celula(aba, n, estilo), nota)

    secao("Abas desta planilha")
    for nome, descricao in abas:
        aba.append([celula(aba, nome, "pmo_rotulo"), celula(aba, descricao, "pmo_nota")])

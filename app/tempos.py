"""
Tempo de conclusão das tarefas: quanto cada pessoa levou para concluir, e a média dela no projeto.

Duração de uma tarefa = dias ÚTEIS (sem fins de semana e feriados nacionais), do início até chegar a 100%,
os dois dias inclusive (começou e terminou no mesmo dia = 1 dia).

Início, nesta ordem:
1. real: a primeira vez que a tarefa saiu de 0% (histórico de alterações), ou a criação, se ela já nasceu
   em andamento;
2. planejado: a data de início do cronograma, quando o histórico não diz quando começou. Isso inclui quem
   pulou de 0% direto para 100%: o começo real é desconhecido, e contar "1 dia" seria mentir.
Sem nenhum dos dois, a tarefa fica fora das contas (e o total aparece na tela).

Comparar a média crua de duas pessoas é injusto (as tarefas têm tamanhos diferentes): a frase de comparação
usa o PLANEJADO (levou x% a mais/menos que o planejado) e só aparece com um mínimo de tarefas.
Só o dono do projeto e os administradores veem todos; cada pessoa vê os próprios números.
"""

import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.integracoes import feriados
from app.models import Auditoria, Fase, Projeto, Tarefa, Usuario
from app.schemas import TarefaTempo, TempoPessoa, TemposConclusao

MINIMO_TAREFAS = 3  # menos que isso não vira frase de comparação (ninguém é rotulado por uma tarefa)
MAX_TAREFAS_POR_PESSOA = 50
UTC = ZoneInfo("UTC")


def dias_uteis(inicio: date, fim: date) -> int:
    """Dias úteis de inicio a fim (inclusive), no mínimo 1. Sem laço dia a dia: serve para muitas tarefas."""
    if fim < inicio:
        return 1
    dias = (fim - inicio).days + 1
    semanas, resto = divmod(dias, 7)
    uteis = semanas * 5 + sum(1 for i in range(resto) if (inicio.weekday() + i) % 7 < 5)
    no_feriado = sum(1 for ano in range(inicio.year, fim.year + 1) for f in feriados.feriados_nacionais(ano)
                   if inicio <= f <= fim and f.weekday() < 5)
    return max(uteis - no_feriado, 1)


def _local(instante: datetime, fuso: ZoneInfo) -> date:
    return (instante if instante.tzinfo else instante.replace(tzinfo=UTC)).astimezone(fuso).date()


def _inicios_reais(db: Session, projeto: Projeto) -> Dict[int, datetime]:
    """tarefa_id -> quando começou de fato, pelo histórico (o detalhe é cifrado: a leitura é feita aqui)."""
    criadas: Dict[int, datetime] = {}
    mudancas: Dict[int, List[Tuple[datetime, int, int]]] = defaultdict(list)
    for tarefa_id, acao, quando, detalhes in db.execute(
        select(Auditoria.entidade_id, Auditoria.acao, Auditoria.criado_em, Auditoria.detalhes)
        .where(Auditoria.projeto_id == projeto.id, Auditoria.entidade == "tarefa",
               Auditoria.acao.in_(("tarefa.criada", "tarefa.atualizada")))
    ):
        if tarefa_id is None:
            continue
        if acao == "tarefa.criada":
            criadas[tarefa_id] = quando
            continue
        valor = detalhes.get("percentual_conclusao") if isinstance(detalhes, dict) else None
        if isinstance(valor, list) and len(valor) == 2 and all(isinstance(v, int) for v in valor):
            mudancas[tarefa_id].append((quando, valor[0], valor[1]))

    inicios: Dict[int, datetime] = {}
    for tarefa_id, lista in mudancas.items():
        lista.sort(key=lambda m: m[0])
        primeira = lista[0]
        if primeira[1] > 0:  # já nasceu em andamento: começou quando foi criada
            if tarefa_id in criadas:
                inicios[tarefa_id] = criadas[tarefa_id]
            continue
        saida = next((m for m in lista if m[1] == 0 < m[2]), None)
        if saida is not None and saida[2] < 100:  # 0% -> 100% direto: o começo real é desconhecido
            inicios[tarefa_id] = saida[0]
    return inicios


@dataclass
class _Pessoa:
    nome: str
    tarefas: List[TarefaTempo] = field(default_factory=list)

    @property
    def duracoes(self) -> List[int]:
        return [t.dias_uteis for t in self.tarefas]


def _variacao(tarefas: List[TarefaTempo]) -> Optional[int]:
    com_plano = [t for t in tarefas if t.planejado_dias_uteis]
    planejado = sum(t.planejado_dias_uteis or 0 for t in com_plano)
    if not planejado:
        return None
    return round((sum(t.dias_uteis for t in com_plano) / planejado - 1) * 100)


def _frase(p: _Pessoa, variacao: Optional[int], variacao_projeto: Optional[int]) -> Optional[str]:
    if len(p.tarefas) < MINIMO_TAREFAS or variacao is None:
        return None
    if abs(variacao) <= 10:
        frase = "Conclui dentro do planejado"
    elif variacao > 0:
        frase = f"Leva em média {variacao}% a mais que o planejado"
    else:
        frase = f"Conclui em média {-variacao}% mais rápido que o planejado"
    if variacao_projeto is not None:
        frase += f" (projeto: {variacao_projeto:+d}%)"
    return frase + "."


def calcular(db: Session, projeto: Projeto, so_do_usuario: Optional[int] = None) -> TemposConclusao:
    """`so_do_usuario`: quem não gerencia o projeto vê só as próprias tarefas (as médias do projeto continuam)."""
    fuso = ZoneInfo(settings.fuso_horario)
    inicios = _inicios_reais(db, projeto)
    pessoas: Dict[str, _Pessoa] = {}
    todas: List[TarefaTempo] = []
    com_inicio_planejado = sem_inicio = sem_data = 0
    for tid, descricao, data_inicio, data_fim, concluida_em, responsavel_id, nome_usuario, responsavel_texto in db.execute(
        select(Tarefa.id, Tarefa.descricao, Tarefa.data_inicio, Tarefa.data_fim, Tarefa.concluida_em,
               Tarefa.responsavel_id, Usuario.nome, Tarefa.responsavel)
        .join(Fase, Fase.id == Tarefa.fase_id)
        .outerjoin(Usuario, Usuario.id == Tarefa.responsavel_id)
        .where(Fase.projeto_id == projeto.id, Tarefa.percentual_conclusao >= 100)
    ):
        if concluida_em is None:
            sem_data += 1
            continue
        concluida = _local(concluida_em, fuso)
        if tid in inicios:
            inicio, real = min(_local(inicios[tid], fuso), concluida), True
        elif data_inicio is not None:
            inicio, real = min(data_inicio, concluida), False
            com_inicio_planejado += 1
        else:
            sem_inicio += 1
            continue
        tarefa = TarefaTempo(
            tarefa_id=tid, descricao=descricao, inicio=inicio, inicio_real=real, concluida=concluida,
            dias_uteis=dias_uteis(inicio, concluida),
            planejado_dias_uteis=dias_uteis(data_inicio, data_fim) if data_inicio and data_fim else None,
        )
        todas.append(tarefa)
        if responsavel_id is not None:
            chave, nome = f"u{responsavel_id}", nome_usuario
        elif responsavel_texto and responsavel_texto.strip():
            chave, nome = f"t{responsavel_texto.strip().lower()}", responsavel_texto.strip()
        else:
            continue  # sem responsável: entra só nas médias do projeto
        if so_do_usuario is not None and responsavel_id != so_do_usuario:
            continue
        pessoas.setdefault(chave, _Pessoa(nome)).tarefas.append(tarefa)

    variacao_projeto = _variacao(todas)
    lista = []
    for chave, p in pessoas.items():
        duracoes = p.duracoes
        com_plano = [t.planejado_dias_uteis for t in p.tarefas if t.planejado_dias_uteis]
        variacao = _variacao(p.tarefas)
        recentes = sorted(p.tarefas, key=lambda t: (t.concluida, t.tarefa_id), reverse=True)[:MAX_TAREFAS_POR_PESSOA]
        lista.append(TempoPessoa(
            chave=chave, nome=p.nome, concluidas=len(duracoes),
            media_dias=round(statistics.fmean(duracoes), 1), mediana_dias=float(statistics.median(duracoes)),
            media_planejada=round(statistics.fmean(com_plano), 1) if com_plano else None,
            variacao_planejado=variacao, mais_rapida=min(duracoes), mais_lenta=max(duracoes),
            comparacao=_frase(p, variacao, variacao_projeto), tarefas=recentes,
        ))
    duracoes_projeto = [t.dias_uteis for t in todas]
    return TemposConclusao(
        concluidas=len(todas),
        media_dias=round(statistics.fmean(duracoes_projeto), 1) if duracoes_projeto else None,
        mediana_dias=float(statistics.median(duracoes_projeto)) if duracoes_projeto else None,
        variacao_planejado=variacao_projeto, com_inicio_planejado=com_inicio_planejado, sem_inicio=sem_inicio,
        sem_data_conclusao=sem_data, so_os_meus=so_do_usuario is not None,
        pessoas=sorted(lista, key=lambda p: (-p.concluidas, p.nome.lower())),
    )


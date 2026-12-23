"""
Planos do METVO. O que muda entre eles é quantas pessoas a empresa pode ter com acesso ativo; as funções são as
mesmas em todos. O Empresarial (sem limite) não tem preço público: a empresa fala com o METVO, e o operador põe o
plano dela no painel; por isso ele não é contratável pelo cadastro do site. Nomes, limites e descrições ficam SÓ aqui: o sistema usa para barrar contas além do limite e o
site de divulgação lê a lista em GET /auth/planos (mudou aqui, muda lá).
"""

from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Empresa, Usuario


@dataclass(frozen=True)
class Plano:
    codigo: str
    nome: str
    limite_pessoas: Optional[int]  # None = sem limite
    descricao: str
    preco_mensal_centavos: Optional[int] = None  # None = sob consulta (fale com o METVO)

    @property
    def sob_consulta(self) -> bool:
        return self.preco_mensal_centavos is None


PLANOS = {
    p.codigo: p
    for p in (
        Plano("essencial", "Essencial", 20, "Para o PMO da sua área: até 20 pessoas com acesso.", 89990),
        Plano("empresarial", "Empresarial", None, "Para a empresa toda, com pessoas sem limite. Fale com a gente "
                                                  "para montar o plano."),
    )
}

# Empresas cadastradas antes dos planos (e as que o operador cria no painel) ficam sem limite.
PADRAO = "empresarial"


def do_codigo(codigo: Optional[str]) -> Plano:
    return PLANOS.get(codigo or PADRAO, PLANOS[PADRAO])


def pessoas_ativas(db: Session, empresa_id: int) -> int:
    """Quem ocupa vaga: conta ativa e já aprovada (pedido pendente e conta desativada não contam)."""
    return db.scalar(
        select(func.count()).select_from(Usuario)
        .where(Usuario.empresa_id == empresa_id, Usuario.ativo.is_(True), Usuario.aguardando_aprovacao.is_(False))
    ) or 0


def exigir_vaga(db: Session, empresa: Empresa) -> None:
    """Antes de dar acesso a mais uma pessoa (criar, aprovar ou reativar): o plano ainda tem vaga?"""
    plano = do_codigo(empresa.plano)
    if plano.limite_pessoas is not None and pessoas_ativas(db, empresa.id) >= plano.limite_pessoas:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"O plano {plano.nome} permite até {plano.limite_pessoas} pessoas com acesso, e a empresa já chegou "
                   "lá. Desative quem saiu ou fale com o METVO para mudar de plano.",
        )

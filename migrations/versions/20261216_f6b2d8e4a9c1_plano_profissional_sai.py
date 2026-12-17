"""plano Profissional sai: fica o Essencial (20 pessoas) e o Empresarial (sob consulta)

Revision ID: f6b2d8e4a9c1
Revises: e5a9c3d1f7b6
Create Date: 2026-12-16
"""
from alembic import op

revision = 'f6b2d8e4a9c1'
down_revision = 'e5a9c3d1f7b6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Quem estava no Profissional (até 50 pessoas) vai para o Empresarial (sem limite), e não para o Essencial (20):
    ninguém perde acesso por causa da troca. O operador ajusta o plano depois, no painel.
    """
    op.execute("UPDATE empresas SET plano = 'empresarial' WHERE plano = 'profissional'")


def downgrade() -> None:
    # Não dá para saber quem era Profissional antes: as empresas continuam no Empresarial.
    pass

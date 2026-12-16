"""plano da empresa e cadastro pelo site (empresa aguardando ativação)

Revision ID: e5a9c3d1f7b6
Revises: d4e8a1c7b3f2
Create Date: 2026-12-15 23:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e5a9c3d1f7b6'
down_revision: Union[str, Sequence[str], None] = 'd4e8a1c7b3f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Plano de cada empresa (limita quantas pessoas têm acesso). As que já existem ficam no Empresarial, sem limite:
    nada muda para elas. `aguardando_ativacao`: empresa que se cadastrou pelo site e o operador ainda não ativou.
    """
    op.add_column('empresas', sa.Column('plano', sa.String(length=20), server_default='empresarial', nullable=False))
    op.add_column('empresas', sa.Column('aguardando_ativacao', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column('empresas', 'aguardando_ativacao')
    op.drop_column('empresas', 'plano')

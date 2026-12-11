"""prazo final do projeto e o histórico das mudanças

Revision ID: d4e8a1c7b3f2
Revises: b72298f2c77e
Create Date: 2026-12-10 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'd4e8a1c7b3f2'
down_revision: Union[str, Sequence[str], None] = 'b72298f2c77e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Prazo final comprometido do projeto (obrigatório nos novos; nos que já existem fica nulo até o PMO definir) e o
    histórico de cada definição/mudança, com o motivo (cifrado). A importação guarda o prazo até o worker criar o projeto.
    """
    op.add_column('projetos', sa.Column('prazo_final', sa.Date(), nullable=True))
    op.create_check_constraint('ck_projeto_prazo_final', 'projetos', 'prazo_final >= data_inicio')
    op.add_column('importacoes', sa.Column('prazo_final', sa.Date(), nullable=True))
    op.create_table('alteracoes_prazo',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('projeto_id', sa.Integer(), nullable=False),
    sa.Column('prazo_anterior', sa.Date(), nullable=True),
    sa.Column('prazo_novo', sa.Date(), nullable=False),
    sa.Column('motivo', sa.Text(), nullable=True),
    sa.Column('alterado_por_id', sa.Integer(), nullable=True),
    sa.Column('criado_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['alterado_por_id'], ['usuarios.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['projeto_id'], ['projetos.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_alteracoes_prazo_projeto_id'), 'alteracoes_prazo', ['projeto_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_alteracoes_prazo_projeto_id'), table_name='alteracoes_prazo')
    op.drop_table('alteracoes_prazo')
    op.drop_column('importacoes', 'prazo_final')
    op.drop_constraint('ck_projeto_prazo_final', 'projetos', type_='check')
    op.drop_column('projetos', 'prazo_final')

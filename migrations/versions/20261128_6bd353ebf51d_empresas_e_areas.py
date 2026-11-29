"""empresas e areas

Revision ID: 6bd353ebf51d
Revises: 19e29472535a
Create Date: 2026-11-28 22:32:34.867117

"""
from typing import Sequence, Union

import json

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6bd353ebf51d'
down_revision: Union[str, Sequence[str], None] = '19e29472535a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Empresas (SaaS) e áreas. Os dados que já existem vão para uma primeira empresa ("Minha empresa", com os
    domínios dos e-mails atuais) e uma área "Geral" com todo mundo: ninguém perde acesso ao que já via.
    """
    op.create_table('empresas',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('nome', sa.String(length=200), nullable=False),
    sa.Column('cnpj', sa.String(length=14), nullable=True),
    sa.Column('dominios', sa.JSON(), nullable=False),
    sa.Column('ativa', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('criada_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('cnpj')
    )
    op.create_table('areas',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('empresa_id', sa.Integer(), nullable=False),
    sa.Column('nome', sa.String(length=100), nullable=False),
    sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('empresa_id', 'nome', name='uq_area_empresa_nome')
    )
    op.create_index(op.f('ix_areas_empresa_id'), 'areas', ['empresa_id'], unique=False)
    op.create_table('usuarios_areas',
    sa.Column('usuario_id', sa.Integer(), nullable=False),
    sa.Column('area_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['area_id'], ['areas.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('usuario_id', 'area_id')
    )
    op.create_index(op.f('ix_usuarios_areas_area_id'), 'usuarios_areas', ['area_id'], unique=False)
    op.add_column('importacoes', sa.Column('area_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_importacoes_area_id', 'importacoes', 'areas', ['area_id'], ['id'], ondelete='SET NULL')
    op.add_column('modelos_apresentacao', sa.Column('empresa_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_modelos_apresentacao_empresa_id'), 'modelos_apresentacao', ['empresa_id'], unique=False)
    op.create_foreign_key('fk_modelos_apresentacao_empresa_id', 'modelos_apresentacao', 'empresas', ['empresa_id'], ['id'], ondelete='CASCADE')
    op.add_column('projetos', sa.Column('empresa_id', sa.Integer(), nullable=True))
    op.add_column('projetos', sa.Column('area_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_projetos_area_id'), 'projetos', ['area_id'], unique=False)
    op.create_index(op.f('ix_projetos_empresa_id'), 'projetos', ['empresa_id'], unique=False)
    op.create_foreign_key('fk_projetos_area_id', 'projetos', 'areas', ['area_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_projetos_empresa_id', 'projetos', 'empresas', ['empresa_id'], ['id'], ondelete='RESTRICT')
    op.add_column('usuarios', sa.Column('empresa_id', sa.Integer(), nullable=True))
    op.add_column('usuarios', sa.Column('aguardando_aprovacao', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.create_index(op.f('ix_usuarios_empresa_id'), 'usuarios', ['empresa_id'], unique=False)
    op.create_foreign_key('fk_usuarios_empresa_id', 'usuarios', 'empresas', ['empresa_id'], ['id'], ondelete='RESTRICT')

    # Dados existentes -> primeira empresa + área "Geral".
    conn = op.get_bind()
    emails = [linha[0] for linha in conn.execute(sa.text("SELECT email FROM usuarios"))]
    tem_projetos = conn.execute(sa.text("SELECT EXISTS (SELECT 1 FROM projetos)")).scalar()
    if emails or tem_projetos:
        dominios = sorted({e.rsplit("@", 1)[1].lower() for e in emails if "@" in e})
        empresa = conn.execute(sa.text("INSERT INTO empresas (nome, dominios) VALUES ('Minha empresa', CAST(:d AS JSON)) RETURNING id"),
                               {"d": json.dumps(dominios)}).scalar()
        area = conn.execute(sa.text("INSERT INTO areas (empresa_id, nome) VALUES (:e, 'Geral') RETURNING id"), {"e": empresa}).scalar()
        conn.execute(sa.text("UPDATE usuarios SET empresa_id = :e"), {"e": empresa})
        conn.execute(sa.text("INSERT INTO usuarios_areas (usuario_id, area_id) SELECT id, :a FROM usuarios"), {"a": area})
        conn.execute(sa.text("UPDATE projetos SET empresa_id = :e, area_id = :a"), {"e": empresa, "a": area})
        conn.execute(sa.text("UPDATE modelos_apresentacao SET empresa_id = :e"), {"e": empresa})
    op.alter_column('projetos', 'empresa_id', existing_type=sa.Integer(), nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_usuarios_empresa_id', 'usuarios', type_='foreignkey')
    op.drop_index(op.f('ix_usuarios_empresa_id'), table_name='usuarios')
    op.drop_column('usuarios', 'aguardando_aprovacao')
    op.drop_column('usuarios', 'empresa_id')
    op.drop_constraint('fk_projetos_empresa_id', 'projetos', type_='foreignkey')
    op.drop_constraint('fk_projetos_area_id', 'projetos', type_='foreignkey')
    op.drop_index(op.f('ix_projetos_empresa_id'), table_name='projetos')
    op.drop_index(op.f('ix_projetos_area_id'), table_name='projetos')
    op.drop_column('projetos', 'area_id')
    op.drop_column('projetos', 'empresa_id')
    op.drop_constraint('fk_modelos_apresentacao_empresa_id', 'modelos_apresentacao', type_='foreignkey')
    op.drop_index(op.f('ix_modelos_apresentacao_empresa_id'), table_name='modelos_apresentacao')
    op.drop_column('modelos_apresentacao', 'empresa_id')
    op.drop_constraint('fk_importacoes_area_id', 'importacoes', type_='foreignkey')
    op.drop_column('importacoes', 'area_id')
    op.drop_index(op.f('ix_usuarios_areas_area_id'), table_name='usuarios_areas')
    op.drop_table('usuarios_areas')
    op.drop_index(op.f('ix_areas_empresa_id'), table_name='areas')
    op.drop_table('areas')
    op.drop_table('empresas')

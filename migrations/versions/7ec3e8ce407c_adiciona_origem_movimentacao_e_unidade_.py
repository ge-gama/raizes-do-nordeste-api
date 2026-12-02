"""adiciona origem movimentacao e unidade auditoria

Revision ID: 7ec3e8ce407c
Revises: 21d69894b554
Create Date: 2026-12-02 13:45:26.478901

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7ec3e8ce407c'
down_revision: Union[str, Sequence[str], None] = '21d69894b554'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("movimentacoes_estoque") as batch_op:
        batch_op.add_column(
            sa.Column(
                "origem",
                sa.Enum(
                    "AUTOMATICA",
                    "MANUAL",
                    name="origem_movimentacao_estoque",
                    native_enum=False,
                ),
                nullable=False,
                server_default="AUTOMATICA",
            )
        )
        batch_op.alter_column(
            "origem",
            server_default=None,
            existing_type=sa.Enum(
                "AUTOMATICA",
                "MANUAL",
                name="origem_movimentacao_estoque",
                native_enum=False,
            ),
            existing_nullable=False,
        )

    with op.batch_alter_table("registros_auditoria") as batch_op:
        batch_op.add_column(
            sa.Column("unidade_id", sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_registros_auditoria_unidade_id_unidades",
            "unidades",
            ["unidade_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("registros_auditoria") as batch_op:
        batch_op.drop_constraint(
            "fk_registros_auditoria_unidade_id_unidades",
            type_="foreignkey",
        )
        batch_op.drop_column("unidade_id")

    with op.batch_alter_table("movimentacoes_estoque") as batch_op:
        batch_op.drop_column("origem")

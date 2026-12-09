"""Add TAS session preset and target quantity fields."""

import sqlalchemy as sa
from alembic import op

revision = "20261207_0002"
down_revision = "20261204_0001"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("measurement_sessions")}
    if "preset" not in columns:
        op.add_column("measurement_sessions", sa.Column("preset", sa.String(length=80), nullable=True))
    if "target_quantity" not in columns:
        op.add_column("measurement_sessions", sa.Column("target_quantity", sa.Numeric(precision=18, scale=6), nullable=True))
    if "target_quantity_unit" not in columns:
        op.add_column("measurement_sessions", sa.Column("target_quantity_unit", sa.String(length=50), nullable=True))


def downgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("measurement_sessions")}
    for name in ("target_quantity_unit", "target_quantity", "preset"):
        if name in columns:
            op.drop_column("measurement_sessions", name)

"""Dispatcher registration flow: DISPATCHER role, REGISTERED status, delivery step.

Guarded like 20261207_0002 because revision 0001 builds tables from the live
entity metadata: on a fresh database these columns/constraints already exist.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261217_0003"
down_revision = "20261207_0002"
branch_labels = None
depends_on = None

OLD_ROLES = "role IN ('ADMIN','OPERATOR')"
NEW_ROLES = "role IN ('ADMIN','OPERATOR','DISPATCHER')"
OLD_STATUSES = "status IN ('IN_PROGRESS','COMPLETED','CANCELLED','REVIEW_REQUIRED')"
NEW_STATUSES = "status IN ('REGISTERED','IN_PROGRESS','COMPLETED','CANCELLED','REVIEW_REQUIRED')"


def _replace_check(table: str, name: str, condition: str) -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {c["name"]: c.get("sqltext", "") for c in inspector.get_check_constraints(table)}
    if name in existing:
        if "DISPATCHER" in condition and "DISPATCHER" in existing[name]:
            return
        if "REGISTERED" in condition and "REGISTERED" in existing[name]:
            return
        op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def upgrade():
    bind = op.get_bind()
    columns = {c["name"] for c in sa.inspect(bind).get_columns("measurement_sessions")}
    if "registered_by" not in columns:
        op.add_column("measurement_sessions", sa.Column("registered_by", sa.BigInteger(), nullable=True))
        op.create_foreign_key(
            "fk_measurement_sessions_registered_by", "measurement_sessions", "users",
            ["registered_by"], ["id"], ondelete="RESTRICT",
        )
        op.create_index("ix_measurement_sessions_registered_by", "measurement_sessions", ["registered_by"])
    if "delivery_step" not in columns:
        op.add_column("measurement_sessions", sa.Column(
            "delivery_step", sa.String(length=20), nullable=False, server_default="NONE",
        ))
    _replace_check("users", "ck_users_role", NEW_ROLES)
    _replace_check("measurement_sessions", "ck_measurement_sessions_status", NEW_STATUSES)


def downgrade():
    bind = op.get_bind()
    columns = {c["name"] for c in sa.inspect(bind).get_columns("measurement_sessions")}
    op.drop_constraint("ck_measurement_sessions_status", "measurement_sessions", type_="check")
    op.create_check_constraint("ck_measurement_sessions_status", "measurement_sessions", OLD_STATUSES)
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.create_check_constraint("ck_users_role", "users", OLD_ROLES)
    if "delivery_step" in columns:
        op.drop_column("measurement_sessions", "delivery_step")
    if "registered_by" in columns:
        op.drop_constraint("fk_measurement_sessions_registered_by", "measurement_sessions", type_="foreignkey")
        op.drop_index("ix_measurement_sessions_registered_by", "measurement_sessions")
        op.drop_column("measurement_sessions", "registered_by")

import sqlalchemy as sa
from alembic import op

revision = "20261219_0004"
down_revision = "20261217_0003"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "driver_history" in inspector.get_table_names():
        return

    op.create_table(
        "driver_history",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("driver_id", sa.String(length=64), nullable=False),
        sa.Column("rfid_epc", sa.String(length=64), nullable=True),
        sa.Column("check_in_time", sa.DateTime(), nullable=False),
        sa.Column("check_out_time", sa.DateTime(), nullable=True),
        sa.Column(
            "duration_minutes",
            sa.Integer(),
            sa.Computed("TIMESTAMPDIFF(MINUTE, check_in_time, check_out_time)", persisted=True),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="IN"),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            server_onupdate=sa.text("CURRENT_TIMESTAMP"),
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("idx_driver_id", "driver_history", ["driver_id"])
    op.create_index("idx_check_in_time", "driver_history", ["check_in_time"])
    op.create_index("idx_status", "driver_history", ["status"])


def downgrade():
    if "driver_history" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("driver_history")

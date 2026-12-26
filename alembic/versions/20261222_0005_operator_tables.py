import sqlalchemy as sa
from alembic import op

revision = "20261222_0005"
down_revision = "20261219_0004"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "operators" not in tables:
        op.create_table(
            "operators",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("operator_code", sa.String(length=64), nullable=False),
            sa.Column("full_name", sa.String(length=200), nullable=False),
            sa.Column("phone", sa.String(length=40), nullable=True),
            sa.Column("department", sa.String(length=100), nullable=True),
            sa.Column("company_name", sa.String(length=200), nullable=True),
            sa.Column("driver_id", sa.BigInteger(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_unique_constraint("uq_operators_operator_code", "operators", ["operator_code"])
        op.create_foreign_key(
            "fk_operators_driver_id",
            "operators",
            "drivers",
            ["driver_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index("ix_operators_driver_id", "operators", ["driver_id"])

    if "operator_orders" not in tables:
        op.create_table(
            "operator_orders",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("order_code", sa.String(length=100), nullable=False),
            sa.Column("operator_id", sa.BigInteger(), nullable=False),
            sa.Column("product_code", sa.String(length=64), nullable=True),
            sa.Column("product_id", sa.Integer(), nullable=True),
            sa.Column("preset_amount", sa.Numeric(18, 6), nullable=True),
            sa.Column("total_amount", sa.Numeric(18, 6), nullable=True),
            sa.Column("available_amount", sa.Numeric(18, 6), nullable=True),
            sa.Column("currency", sa.String(length=10), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_unique_constraint("uq_operator_orders_order_code", "operator_orders", ["order_code"])
        op.create_foreign_key(
            "fk_operator_orders_operator_id",
            "operator_orders",
            "operators",
            ["operator_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index("ix_operator_orders_operator_id", "operator_orders", ["operator_id"])
    else:
        order_columns = {column["name"] for column in sa.inspect(bind).get_columns("operator_orders")}
        if "product_id" not in order_columns:
            op.add_column("operator_orders", sa.Column("product_id", sa.Integer(), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "operator_orders" in tables:
        op.drop_table("operator_orders")
    if "operators" in tables:
        op.drop_table("operators")

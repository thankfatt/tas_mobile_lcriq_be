import sqlalchemy as sa
from alembic import op

revision = "20261223_0006"
down_revision = "20261222_0005"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "record" not in tables:
        op.create_table(
            "record",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("operator_id", sa.BigInteger(), nullable=False),
            sa.Column("order_id", sa.BigInteger(), nullable=True),
            sa.Column("device_id", sa.BigInteger(), nullable=True),
            sa.Column("operator_code", sa.String(length=64), nullable=False),
            sa.Column("operator_name", sa.String(length=150), nullable=False),
            sa.Column("sale_number", sa.Integer(), nullable=False),
            sa.Column("product_number", sa.Integer(), nullable=False),
            sa.Column("start_time", sa.DateTime(), nullable=False),
            sa.Column("finish_time", sa.DateTime(), nullable=True),
            sa.Column("gross_quantity", sa.Numeric(18, 3), nullable=False, server_default="0.000"),
            sa.Column("net_quantity", sa.Numeric(18, 3), nullable=False, server_default="0.000"),
            sa.Column("raw_payload", sa.JSON(), nullable=True),
            sa.Column("recorded_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_foreign_key("fk_record_operator", "record", "operators", ["operator_id"], ["id"], ondelete="RESTRICT", onupdate="CASCADE")
        op.create_foreign_key("fk_record_order", "record", "operator_orders", ["order_id"], ["id"], ondelete="SET NULL")
        op.create_foreign_key("fk_record_device", "record", "devices", ["device_id"], ["id"], ondelete="SET NULL")
        op.create_index("idx_record_operator_id", "record", ["operator_id"])
        op.create_index("idx_record_sale_number", "record", ["sale_number"])
        op.create_index("idx_record_start_time", "record", ["start_time"])
        op.create_index("idx_record_order_id", "record", ["order_id"])
    else:
        existing_unique = {
            unique["name"]
            for unique in sa.inspect(bind).get_unique_constraints("record")
        }
        if "uq_records_operator_id" in existing_unique:
            foreign_keys = sa.inspect(bind).get_foreign_keys("record")
            operator_fk = next(
                (fk for fk in foreign_keys if fk.get("constrained_columns") == ["operator_id"]),
                None,
            )
            if operator_fk and operator_fk.get("name"):
                op.drop_constraint(operator_fk["name"], "record", type_="foreignkey")
            op.drop_constraint("uq_records_operator_id", "record", type_="unique")
            if operator_fk:
                op.create_foreign_key(
                    operator_fk["name"] or "fk_record_operator",
                    "record",
                    "operators",
                    ["operator_id"],
                    ["id"],
                    ondelete=operator_fk.get("options", {}).get("ondelete") or "RESTRICT",
                    onupdate=operator_fk.get("options", {}).get("onupdate") or "CASCADE",
                )
        indexes = {index["name"] for index in sa.inspect(bind).get_indexes("record")}
        for name, columns in (
            ("idx_record_operator_id", ["operator_id"]),
            ("idx_record_sale_number", ["sale_number"]),
            ("idx_record_start_time", ["start_time"]),
            ("idx_record_order_id", ["order_id"]),
        ):
            if name not in indexes:
                op.create_index(name, "record", columns)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "record" not in inspector.get_table_names():
        return
    op.drop_table("record")

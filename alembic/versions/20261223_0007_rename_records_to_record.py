import sqlalchemy as sa
from alembic import op

revision = "20261223_0007"
down_revision = "20261223_0006"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "records" in tables and "record" not in tables:
        op.execute("RENAME TABLE `records` TO `record`")


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "record" in tables and "records" not in tables:
        op.execute("RENAME TABLE `record` TO `records`")

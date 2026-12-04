"""Create core entities and one-snapshot measurement sessions."""
from alembic import op
from database.base import Base
import entities  # noqa: F401 - registers entity metadata

revision = "20261204_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=False)


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind(), checkfirst=False)

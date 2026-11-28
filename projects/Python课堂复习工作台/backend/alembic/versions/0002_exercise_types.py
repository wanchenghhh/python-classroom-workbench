"""Add exercise types without rewriting earlier submissions."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("questions", sa.Column("kind", sa.Text, nullable=False, server_default="read_output"))
    op.add_column("questions", sa.Column("hint_level", sa.Integer, nullable=False, server_default="0"))
    op.add_column("questions", sa.Column("code_draft", sa.Text, nullable=True))
    op.add_column("attempts", sa.Column("hints_used", sa.Integer, nullable=False, server_default="0"))
    op.add_column("attempts", sa.Column("feedback", sa.JSON, nullable=True))


def downgrade():
    for name in ("feedback", "hints_used"):
        op.drop_column("attempts", name)
    for name in ("code_draft", "hint_level", "kind"):
        op.drop_column("questions", name)

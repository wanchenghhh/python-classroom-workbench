"""Preserve anchored notes while adding independent notes and import history."""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("notes") as batch:
        batch.alter_column("version_id", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("start_line", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("end_line", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("title", sa.Text, nullable=False, server_default=""))
        batch.add_column(sa.Column("tags", sa.JSON, nullable=False, server_default="[]"))
        batch.create_check_constraint(
            "ck_notes_anchor",
            "(version_id IS NULL AND start_line IS NULL AND end_line IS NULL) OR "
            "(version_id IS NOT NULL AND start_line IS NOT NULL AND end_line IS NOT NULL)",
        )
    op.create_table(
        "course_imports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("owner_id", sa.Text, nullable=False, unique=True),
        sa.Column("summary", sa.JSON, nullable=False),
    )


def downgrade():
    raise RuntimeError("Downgrading would discard independent notes or import history.")

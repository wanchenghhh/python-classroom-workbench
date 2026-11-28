"""Initial learning records."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def owned_columns():
    return [sa.Column("id", sa.Integer, primary_key=True), sa.Column("owner_id", sa.Text, nullable=False)]


def upgrade():
    op.create_table(
        "course_files", *owned_columns(),
        sa.Column("relative_path", sa.Text, nullable=False), sa.Column("chapter", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("version_id", sa.Integer, sa.ForeignKey("course_versions.id")),
        sa.Column("available", sa.Boolean, nullable=False), sa.UniqueConstraint("owner_id", "relative_path"),
    )
    op.create_table(
        "course_versions", *owned_columns(), sa.Column("file_id", sa.Integer, sa.ForeignKey("course_files.id"), nullable=False),
        sa.Column("digest", sa.Text, nullable=False), sa.Column("content", sa.Text, nullable=False),
        sa.Column("text_only", sa.Boolean, nullable=False), sa.Column("created_at", sa.Text, nullable=False),
        sa.UniqueConstraint("file_id", "digest"),
    )
    op.create_table(
        "notes", *owned_columns(), sa.Column("version_id", sa.Integer, sa.ForeignKey("course_versions.id"), nullable=False),
        sa.Column("start_line", sa.Integer, nullable=False), sa.Column("end_line", sa.Integer, nullable=False),
        sa.Column("body", sa.Text, nullable=False), sa.Column("updated_at", sa.Text, nullable=False),
    )
    op.create_table(
        "questions", *owned_columns(), sa.Column("version_id", sa.Integer, sa.ForeignKey("course_versions.id"), nullable=False),
        sa.Column("request_id", sa.Text, nullable=False),
        sa.Column("start_line", sa.Integer, nullable=False), sa.Column("end_line", sa.Integer, nullable=False),
        sa.Column("sample_id", sa.Integer, nullable=False), sa.Column("status", sa.Text, nullable=False),
        sa.Column("approved_excerpt", sa.Text), sa.Column("consent_at", sa.Text),
        sa.Column("created_at", sa.Text, nullable=False), sa.Column("draft", sa.JSON),
        sa.Column("error_code", sa.Text), sa.Column("reviewed_at", sa.Text), sa.UniqueConstraint("owner_id", "request_id"),
    )
    op.create_table(
        "attempts", *owned_columns(), sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("submission_id", sa.Text, nullable=False), sa.Column("answer", sa.JSON, nullable=False),
        sa.Column("correct", sa.Boolean, nullable=False), sa.Column("created_at", sa.Text, nullable=False),
        sa.UniqueConstraint("owner_id", "question_id", "submission_id"),
    )
    op.create_table(
        "model_usage", *owned_columns(), sa.Column("question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("month", sa.Text, nullable=False), sa.Column("created_at", sa.Text, nullable=False),
        sa.Column("charged_micros", sa.Integer, nullable=False), sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer), sa.Column("provider_id", sa.Text), sa.Column("elapsed_ms", sa.Integer),
        sa.Column("attempt", sa.Integer, nullable=False), sa.Column("validation", sa.Text, nullable=False),
        sa.Column("result", sa.Text, nullable=False),
    )
    for table in ("course_files", "course_versions", "notes", "questions", "attempts", "model_usage"):
        op.create_index(f"ix_{table}_owner_id", table, ["owner_id"])
    for table, columns in {
        "course_versions": ("file_id",), "notes": ("version_id",), "questions": ("status",),
        "model_usage": ("question_id", "month"),
    }.items():
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    for table in ("model_usage", "attempts", "questions", "notes", "course_versions", "course_files"):
        op.drop_table(table)

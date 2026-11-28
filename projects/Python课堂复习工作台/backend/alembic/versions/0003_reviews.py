"""Persist review schedules and connect variants to their original question."""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "review_records",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("owner_id", sa.Text, nullable=False),
        sa.Column("original_question_id", sa.Integer, sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("due_on", sa.Text),
        sa.Column("streak", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("last_wrong_at", sa.Text),
        sa.UniqueConstraint("owner_id", "original_question_id"),
    )
    op.create_index("ix_review_records_owner_id", "review_records", ["owner_id"])
    # SQLite permits an inline reference on a nullable column with no default.
    op.execute("ALTER TABLE questions ADD COLUMN review_id INTEGER REFERENCES review_records(id)")
    op.create_index("ix_questions_review_id", "questions", ["review_id"])
    op.execute("""
        INSERT INTO review_records (owner_id, original_question_id, status, due_on, reason, last_wrong_at)
        SELECT first.owner_id, first.question_id,
               CASE WHEN first.correct = 1 THEN 'hinted' ELSE 'pending' END,
               date(substr(first.created_at, 1, 10), '+1 day'),
               CASE WHEN first.correct = 1 THEN '使用提示后答对，安排复习。' ELSE '这道练习曾答错。' END,
               (SELECT max(wrong.created_at) FROM attempts AS wrong
                WHERE wrong.owner_id = first.owner_id AND wrong.question_id = first.question_id AND wrong.correct = 0)
        FROM attempts AS first
        JOIN questions ON questions.id = first.question_id AND questions.owner_id = first.owner_id
        WHERE first.id IN (
            SELECT min(id) FROM attempts
            WHERE correct = 0 OR hints_used > 0
            GROUP BY owner_id, question_id
        )
    """)


def downgrade():
    op.drop_index("ix_questions_review_id", table_name="questions")
    op.drop_column("questions", "review_id")
    op.drop_table("review_records")

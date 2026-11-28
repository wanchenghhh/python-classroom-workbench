from sqlalchemy import Boolean, ForeignKey, Integer, JSON, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Owned:
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)


class CourseFile(Owned, Base):
    __tablename__ = "course_files"
    __table_args__ = (UniqueConstraint("owner_id", "relative_path"),)

    relative_path: Mapped[str] = mapped_column(Text)
    chapter: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("course_versions.id"), nullable=True)
    available: Mapped[bool] = mapped_column(Boolean, default=True)


class CourseVersion(Owned, Base):
    __tablename__ = "course_versions"
    __table_args__ = (UniqueConstraint("file_id", "digest"),)

    file_id: Mapped[int] = mapped_column(ForeignKey("course_files.id"), index=True)
    digest: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    text_only: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[str] = mapped_column(Text)


class Note(Owned, Base):
    __tablename__ = "notes"

    version_id: Mapped[int | None] = mapped_column(ForeignKey("course_versions.id"), index=True)
    start_line: Mapped[int | None] = mapped_column(Integer)
    end_line: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text, server_default="")
    tags: Mapped[list[str]] = mapped_column(JSON, server_default="[]")
    body: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)


class CourseImport(Base):
    __tablename__ = "course_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[str] = mapped_column(Text, unique=True)
    summary: Mapped[dict] = mapped_column(JSON)


class Question(Owned, Base):
    __tablename__ = "questions"
    __table_args__ = (UniqueConstraint("owner_id", "request_id"),)

    request_id: Mapped[str] = mapped_column(Text)
    version_id: Mapped[int] = mapped_column(ForeignKey("course_versions.id"))
    start_line: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    sample_id: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text, server_default="read_output")
    review_id: Mapped[int | None] = mapped_column(ForeignKey("review_records.id"), index=True)
    hint_level: Mapped[int] = mapped_column(Integer, server_default="0")
    code_draft: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, index=True)
    approved_excerpt: Mapped[str | None] = mapped_column(Text)
    consent_at: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
    draft: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[str | None] = mapped_column(Text)


class Attempt(Owned, Base):
    __tablename__ = "attempts"
    __table_args__ = (UniqueConstraint("owner_id", "question_id", "submission_id"),)

    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    submission_id: Mapped[str] = mapped_column(Text)
    answer: Mapped[list | dict] = mapped_column(JSON)
    correct: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[str] = mapped_column(Text)
    hints_used: Mapped[int] = mapped_column(Integer, server_default="0")
    feedback: Mapped[dict | None] = mapped_column(JSON)


class ReviewRecord(Owned, Base):
    __tablename__ = "review_records"
    __table_args__ = (UniqueConstraint("owner_id", "original_question_id"),)

    original_question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    status: Mapped[str] = mapped_column(Text)
    due_on: Mapped[str | None] = mapped_column(Text)
    streak: Mapped[int] = mapped_column(Integer, server_default="0")
    reason: Mapped[str] = mapped_column(Text)
    last_wrong_at: Mapped[str | None] = mapped_column(Text)


class ModelUsage(Owned, Base):
    __tablename__ = "model_usage"

    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), index=True)
    month: Mapped[str] = mapped_column(Text, index=True)
    created_at: Mapped[str] = mapped_column(Text)
    charged_micros: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    provider_id: Mapped[str | None] = mapped_column(Text)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer)
    validation: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text)

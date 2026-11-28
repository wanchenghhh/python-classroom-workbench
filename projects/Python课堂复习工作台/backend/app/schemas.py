from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, StringConstraints, field_validator, model_validator

Nonempty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NoteText = Annotated[Nonempty, Field(max_length=3000)]
NoteTitle = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
NoteTags = Annotated[list[Annotated[Nonempty, Field(max_length=24)]], Field(max_length=8)]
Answer = Annotated[list[StrictInt | Annotated[StrictStr, Field(max_length=40)]], Field(max_length=30)]
Status = Literal["queued", "running", "ready", "needs_review", "failed", "rejected"]
QuestionKind = Literal["read_output", "find_bug", "short_code"]
Code = Annotated[str, Field(max_length=4000)]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Health(BaseModel):
    ready: bool
    model_configured: bool
    evaluator_ready: bool


class ImportIssue(BaseModel):
    path: str
    reason: str


class ImportSummary(BaseModel):
    chapters: int
    files: int
    text_only: int
    updated: int
    unchanged: int
    missing: int
    skipped: int
    imported_at: str | None = None
    issues: list[ImportIssue] = Field(default_factory=list)


class FileSummary(BaseModel):
    id: int
    chapter: str
    name: str
    relative_path: str
    version_id: int
    available: bool
    text_only: bool


class CodeSpan(BaseModel):
    start: int
    end: int
    kind: Literal["keyword", "string", "comment", "number", "definition", "builtin"]


class FileDetail(FileSummary):
    current_version_id: int
    content: str
    can_generate: bool
    syntax: dict[int, list[CodeSpan]] = Field(default_factory=dict)


class Anchor(BaseModel):
    version_id: int = Field(gt=0)
    start_line: int = Field(gt=0)
    end_line: int = Field(gt=0)


class NoteUpdate(BaseModel):
    body: NoteText
    title: NoteTitle = ""
    tags: NoteTags = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def unique_tags(cls, tags: list[str]) -> list[str]:
        return list(dict.fromkeys(tags))


class NoteInput(NoteUpdate):
    version_id: int | None = Field(default=None, gt=0)
    start_line: int | None = Field(default=None, gt=0)
    end_line: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def complete_anchor(self):
        positions = (self.version_id, self.start_line, self.end_line)
        if any(value is None for value in positions) and any(value is not None for value in positions):
            raise ValueError("Incomplete note anchor")
        return self


class NoteView(NoteInput):
    id: int
    updated_at: str
    file_id: int | None
    file_name: str | None
    excerpt: str
    can_generate: bool = False


class QuestionInput(Anchor):
    request_id: UUID
    sample_id: int = Field(default=0, ge=0, le=4)
    excerpt: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""
    consent: bool = False
    kind: QuestionKind = "read_output"


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    stem: Annotated[Nonempty, Field(max_length=300)]
    inputs: Annotated[Answer, Field(min_length=1)]
    answer: Answer
    hint: Annotated[Nonempty, Field(max_length=200)]
    explanation: Annotated[Nonempty, Field(max_length=400)]


class ReviewInput(BaseModel):
    decision: Literal["approve", "reject"]


class DebugAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line: int = Field(strict=True, ge=1, le=6)
    behavior: Literal["empty", "sorted", "unchanged"]


class CodeAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code = Field(min_length=1)


class SaveCodeInput(BaseModel):
    code: Code


class HintInput(BaseModel):
    level: int = Field(strict=True, ge=1, le=3)


class AnswerInput(BaseModel):
    submission_id: UUID
    answer: Answer | DebugAnswer | CodeAnswer


class GradeFeedback(BaseModel):
    message: str
    inputs: Answer | None = None
    actual: Answer | None = None
    expected: Answer | None = None
    passed: int | None = None
    total: int | None = None


class AttemptView(BaseModel):
    id: int
    answer: Answer | DebugAnswer | CodeAnswer
    correct: bool
    expected: Answer
    explanation: str
    created_at: str
    hints_used: int = 0
    feedback: GradeFeedback | None = None


class QuestionView(Anchor):
    id: int
    file_id: int
    file_name: str
    status: Status
    sample_id: int
    created_at: str
    kind: QuestionKind = "read_output"
    review_id: int | None = None
    is_variant: bool = False
    stem: str | None = None
    inputs: Answer
    hint: str | None = None
    hints: list[str] = Field(default_factory=list)
    hint_count: int = 3
    exercise_code: str | None = None
    syntax: dict[int, list[CodeSpan]] = Field(default_factory=dict)
    code_draft: str | None = None
    candidate: Draft | None = None
    error: ErrorDetail | None = None
    last_attempt: AttemptView | None = None


class AddReviewInput(BaseModel):
    question_id: int = Field(strict=True, gt=0)


class ReviewReasonInput(BaseModel):
    reason: Annotated[Nonempty, Field(max_length=400)]


class ReviewSummary(Anchor):
    id: int
    original_question_id: int
    file_id: int
    file_name: str
    kind: QuestionKind
    reason: str
    status: Literal["pending", "hinted", "verifying", "mastered"]
    due_on: str | None
    is_due: bool
    streak: int
    variant_question_id: int | None
    variant_status: Status | None


class ReviewHistoryItem(BaseModel):
    id: int
    question_id: int
    variant: bool
    correct: bool
    hints_used: int
    created_at: str
    inputs: Answer
    answer: Answer | DebugAnswer | CodeAnswer
    feedback: GradeFeedback | None = None


class ReviewDetail(ReviewSummary):
    history: list[ReviewHistoryItem]


class ReviewList(BaseModel):
    today: str
    due_count: int
    records: list[ReviewSummary]

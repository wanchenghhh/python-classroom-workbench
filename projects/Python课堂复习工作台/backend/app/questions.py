import re
import threading

from sqlalchemy import func, select, update

from app.config import OWNER
from app.courses import check_anchor, is_primary_source
from app.errors import AppError, error_detail
from app.exercise_samples import SAMPLES, exercise_sample, expected_output
from app.models import Attempt, CourseFile, CourseVersion, ModelUsage, Question
from app.provider import ProviderResult
from app.python_source import python_syntax
from app.repository import local_now, owned, required, timestamp
from app.reviews import original_record, record_attempt
from app.schemas import AttemptView, CodeAnswer, DebugAnswer, Draft, GradeFeedback, QuestionView

SENSITIVE = re.compile(r"(?i)(?:[A-Z]:[\\/]|\bsk-[\w-]{12,}|https?://|[\w.+-]+@[\w.-]+\.[A-Z]{2,}|\b1\d{10}\b)")
TERMINAL_STATUSES = {"ready", "needs_review", "failed", "rejected"}
DEBUG_CODE = """def dedupe(items):
    result = []
    for value in items:
        if value in result:
            result.append(value)
    return result"""
CODE_STARTER = "def dedupe(items):\n    # 在这里实现保序去重\n    return []\n"
STEMS = {
    "read_output": "依次遍历给出的列表。一个值第一次出现时加入新列表，之后遇到同一个值就跳过。填写最后得到的列表。",
    "find_bug": "下面的函数本应保留每个值首次出现的位置。请找出导致结果错误的那一行，并判断当前程序的行为。",
    "short_code": "编写 dedupe(items)，返回一个新列表，按原顺序保留每个整数第一次出现的值。",
}
HINTS = {
    "read_output": ("从左往右比较每个值是否已经在结果列表中。", "重复出现的值跳过，保留其第一次出现的位置。"),
    "find_bug": ("跟踪第一个值。此时 result 是空列表，注意 if 判断。", "判断语句应在值还没有出现在 result 中时放行。"),
    "short_code": ("可以一边遍历原列表，一边维护已经收集到的值。", "遇到新值才追加，集合可用来快速判断一个值是否已经出现。"),
}


def approved_question(sample, kind: str = "read_output") -> Draft:
    return Draft(
        stem=STEMS[kind],
        inputs=sample,
        answer=expected_output(sample),
        hint="按从左到右的顺序检查，记录每个值第一次出现的位置。",
        explanation="保留从左到右首次出现的值。固定样例的结果为 " + str(expected_output(sample)) + "。",
    )


def create_question(db, settings, payload) -> int:
    with db.write() as session:
        version, lines = check_anchor(session, payload)
        file = required(session, CourseFile, version.file_id)
        if not is_primary_source(file):
            raise AppError(422, "unsupported_source")
        excerpt = payload.excerpt
        if excerpt:
            if not payload.consent:
                raise AppError(422, "consent_required")
            if SENSITIVE.search(excerpt) or len(excerpt.splitlines()) > 12 or excerpt.strip() == version.content.strip():
                raise AppError(422, "sensitive_excerpt")
            selected = "\n".join(lines[payload.start_line - 1:payload.end_line])
            if len(excerpt) > len(selected):
                raise AppError(422, "sensitive_excerpt")
        request_id = str(payload.request_id)
        existing = session.scalar(owned(Question).where(Question.request_id == request_id))
        if existing is not None:
            if (existing.version_id, existing.start_line, existing.end_line, existing.sample_id,
                existing.kind, existing.approved_excerpt) != (
                version.id, payload.start_line, payload.end_line, payload.sample_id, payload.kind, excerpt or None,
            ):
                raise AppError(409, "submission_conflict")
            return existing.id
        if not settings.model_configured:
            raise AppError(503, "model_not_configured")
        row = Question(owner_id=OWNER, request_id=request_id, version_id=version.id, start_line=payload.start_line,
                       end_line=payload.end_line, sample_id=payload.sample_id, kind=payload.kind, status="queued",
                       approved_excerpt=excerpt or None, consent_at=timestamp() if excerpt else None,
                       created_at=timestamp())
        session.add(row)
        session.flush()
        return row.id


def attempt_view(attempt: Attempt, question: Question) -> AttemptView:
    draft = Draft.model_validate(question.draft)
    return AttemptView(id=attempt.id, answer=attempt.answer, correct=attempt.correct,
                       expected=expected_output(exercise_sample(question)), explanation=draft.explanation,
                       created_at=attempt.created_at, hints_used=attempt.hints_used, feedback=attempt.feedback)


def question_view(session, question: Question) -> QuestionView:
    version = required(session, CourseVersion, question.version_id)
    file = required(session, CourseFile, version.file_id)
    draft = Draft.model_validate(question.draft) if question.draft is not None else None
    ready = draft if question.status == "ready" else None
    attempt = session.scalar(owned(Attempt).where(Attempt.question_id == question.id).order_by(Attempt.id.desc()))
    hints = [ready.hint, *HINTS[question.kind]][:question.hint_level] if ready else []
    code = {"find_bug": DEBUG_CODE, "short_code": CODE_STARTER}.get(question.kind) if ready else None
    stem = (ready.stem if question.kind == "read_output" else STEMS[question.kind]) if ready else None
    if stem and question.review_id is not None and question.kind == "short_code":
        stem = stem.replace("每个整数", "每个单词")
    record = original_record(session, question.id) if question.review_id is None else None
    return QuestionView(
        id=question.id, file_id=file.id, file_name=file.name, version_id=version.id,
        start_line=question.start_line, end_line=question.end_line, sample_id=question.sample_id,
        status=question.status, created_at=question.created_at, inputs=exercise_sample(question), kind=question.kind,
        stem=stem, review_id=record.id if record else question.review_id, is_variant=question.review_id is not None,
        hint=ready.hint if ready and question.kind == "read_output" else None, hints=hints,
        exercise_code=code, syntax=python_syntax(code) if code else {}, code_draft=question.code_draft,
        candidate=draft if question.status == "needs_review" else None,
        error=error_detail(question.error_code) if question.error_code else None,
        last_attempt=attempt_view(attempt, question) if attempt else None,
    )


def review(db, question_id: int, decision: str):
    with db.write() as session:
        row = required(session, Question, question_id)
        if row.status != "needs_review":
            raise AppError(409, "invalid_state")
        row.status = "ready" if decision == "approve" else "rejected"
        if decision == "approve":
            row.draft = approved_question(exercise_sample(row), row.kind).model_dump()
        row.error_code = None
        row.reviewed_at = timestamp()
        return question_view(session, row)


def reveal_hint(db, question_id: int, level: int):
    with db.write() as session:
        row = required(session, Question, question_id)
        if row.status != "ready" or level > row.hint_level + 1:
            raise AppError(409, "invalid_state")
        row.hint_level = max(row.hint_level, level)
        return question_view(session, row)


def save_code(db, question_id: int, code: str):
    with db.write() as session:
        row = required(session, Question, question_id)
        if row.status != "ready" or row.kind != "short_code":
            raise AppError(409, "invalid_state")
        row.code_draft = code
        return question_view(session, row)


def existing_attempt(session, question_id: int, submission_id: str, answer):
    attempt = session.scalar(owned(Attempt).where(
        Attempt.question_id == question_id, Attempt.submission_id == submission_id,
    ))
    if attempt is not None and attempt.answer != answer:
        raise AppError(409, "submission_conflict")
    return attempt


def grade_answer(evaluator, kind, answer, sample):
    if kind == "read_output" and isinstance(answer, list):
        if any(type(value) is not type(sample[0]) for value in answer):
            raise AppError(422, "invalid_request")
        return answer == expected_output(sample), None
    if kind == "find_bug" and isinstance(answer, DebugAnswer):
        correct = answer.line == 4 and answer.behavior == "empty"
        message = ("第 4 行的条件写反了。result 初始为空，原程序一直不会加入值。"
                   if correct else "回到 if 条件，跟踪第一次循环时 result 的值。")
        return correct, GradeFeedback(message=message)
    if kind == "short_code" and isinstance(answer, CodeAnswer):
        return evaluator.grade(answer.code, sample)
    raise AppError(422, "invalid_request")


def submit_answer(db, evaluator, question_id: int, payload, day):
    answer = payload.answer if isinstance(payload.answer, list) else payload.answer.model_dump()
    submission_id = str(payload.submission_id)
    with db.write() as session:
        row = required(session, Question, question_id)
        if row.status != "ready":
            raise AppError(409, "invalid_state")
        saved = existing_attempt(session, question_id, submission_id, answer)
        if saved is not None:
            return attempt_view(saved, row)
        if row.kind == "short_code" and isinstance(payload.answer, CodeAnswer):
            row.code_draft = payload.answer.code
        sample = exercise_sample(row)
        kind = row.kind
        hints = row.hint_level

    correct, feedback = grade_answer(evaluator, kind, payload.answer, sample)
    with db.write() as session:
        row = required(session, Question, question_id)
        saved = existing_attempt(session, question_id, submission_id, answer)
        if saved is not None:
            return attempt_view(saved, row)
        first_on_question = session.scalar(owned(Attempt).where(Attempt.question_id == question_id).limit(1)) is None
        attempt = Attempt(owner_id=OWNER, question_id=question_id, submission_id=submission_id, answer=answer,
                          correct=correct, hints_used=hints, feedback=feedback.model_dump() if feedback else None,
                          created_at=timestamp())
        session.add(attempt)
        session.flush()
        record_attempt(session, row, attempt, day, first_on_question=first_on_question)
        return attempt_view(attempt, row)


class QuestionWorker:
    def __init__(self, db, settings, provider):
        self.db = db
        self.settings = settings
        self.provider = provider
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="question-worker")

    def start(self):
        with self.db.write() as session:
            session.execute(update(Question).where(
                Question.owner_id == OWNER, Question.status == "running",
            ).values(status="failed", error_code="interrupted"))
        self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join(timeout=2)

    def run(self):
        while not self.stop.is_set():
            row = self.claim()
            if row is None:
                self.wake.wait(0.5)
                self.wake.clear()
            else:
                try:
                    self.process(row)
                except Exception:
                    self.finish(row.id, "failed", "model_unavailable")

    def claim(self):
        with self.db.write() as session:
            row = session.scalar(owned(Question).where(Question.status == "queued").order_by(Question.id).limit(1))
            if row is not None:
                row.status = "running"
            return row

    def reserve(self, question_id: int, attempt: int) -> int:
        config = self.settings
        # The template and excerpt together are bounded to far below 8192 input tokens.
        worst = 8192 * config.model_input_price + config.model_max_output_tokens * config.model_output_price
        month = local_now().strftime("%Y-%m")
        with self.db.write() as session:
            used = session.scalar(select(func.coalesce(func.sum(ModelUsage.charged_micros), 0)).where(
                ModelUsage.owner_id == OWNER, ModelUsage.month == month,
            ))
            if used + worst > config.model_monthly_limit_cny * 1_000_000:
                raise AppError(429, "budget_exhausted")
            row = ModelUsage(owner_id=OWNER, question_id=question_id, month=month, created_at=timestamp(),
                             charged_micros=worst, attempt=attempt, validation="pending", result="pending")
            session.add(row)
            session.flush()
            return row.id

    def record(self, row_id: int, outcome: ProviderResult, validation: str, result: str):
        config = self.settings
        with self.db.write() as session:
            usage = required(session, ModelUsage, row_id)
            if outcome.input_tokens is not None and outcome.output_tokens is not None:
                usage.charged_micros = (outcome.input_tokens * config.model_input_price
                                        + outcome.output_tokens * config.model_output_price)
            usage.input_tokens = outcome.input_tokens
            usage.output_tokens = outcome.output_tokens
            usage.provider_id = outcome.request_id
            usage.elapsed_ms = outcome.elapsed_ms
            usage.validation = validation
            usage.result = result

    def finish(self, question_id: int, status: str, code: str | None = None, draft: Draft | None = None):
        with self.db.write() as session:
            row = required(session, Question, question_id)
            row.status = status
            row.error_code = code
            row.draft = draft.model_dump() if draft is not None else None

    def process(self, row: Question):
        if not self.settings.model_configured:
            self.finish(row.id, "failed", "model_not_configured")
            return
        sample = exercise_sample(row)
        # Retry only once after transient transport or structure failures.
        for attempt in range(2):
            try:
                usage_id = self.reserve(row.id, attempt)
            except AppError as exc:
                self.finish(row.id, "failed", exc.code)
                return
            try:
                outcome = self.provider.generate(sample, row.approved_excerpt, row.kind)
            except Exception:
                outcome = ProviderResult(error="model_config_invalid")
            if outcome.draft is None:
                self.record(usage_id, outcome, "invalid", "failed")
                if attempt == 0 and outcome.retryable and not self.stop.wait(0.75):
                    continue
                self.finish(row.id, "failed", outcome.error or "model_format")
                return

            draft = outcome.draft
            if draft.inputs != sample or draft.answer != expected_output(sample):
                self.record(usage_id, outcome, "conflict", "review")
                self.finish(row.id, "needs_review", "model_conflict", draft)
            else:
                self.record(usage_id, outcome, "valid", "passed")
                self.finish(row.id, "ready", draft=draft)
            return

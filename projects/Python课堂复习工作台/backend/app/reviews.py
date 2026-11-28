from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import or_, select

from app.config import OWNER
from app.errors import AppError
from app.exercise_samples import WORD_SAMPLES, exercise_sample, expected_output
from app.models import Attempt, CourseFile, CourseVersion, Question, ReviewRecord
from app.repository import local_now, owned, required, timestamp
from app.schemas import ReviewDetail, ReviewHistoryItem, ReviewList, ReviewSummary


def review_today() -> date:
    return local_now().date()


def after(day: date, days: int) -> str:
    return (day + timedelta(days=days)).isoformat()


def original_record(session, question_id: int):
    return session.scalar(owned(ReviewRecord).where(ReviewRecord.original_question_id == question_id))


def wrong_reason(question, attempt) -> str:
    if question.kind == "find_bug":
        return "需要再检查判断条件和实际执行结果。"
    sample = exercise_sample(question)
    actual = attempt.answer if isinstance(attempt.answer, list) else (attempt.feedback or {}).get("actual")
    if actual == sorted(set(sample)) and actual != expected_output(sample):
        return "打乱了元素首次出现的顺序。"
    return "保序去重的输出有差异。"


def make_record(session, question_id: int, day: date, reason: str, *, status: str = "pending", wrong_at=None):
    row = ReviewRecord(owner_id=OWNER, original_question_id=question_id, status=status, due_on=after(day, 1),
                       streak=0, reason=reason, last_wrong_at=wrong_at)
    session.add(row)
    session.flush()
    return row


def reset_schedule(record: ReviewRecord, day: date, *, status: str = "pending"):
    record.status = status
    record.streak = 0
    record.due_on = after(day, 1)


def record_attempt(session, question: Question, attempt: Attempt, day: date, *, first_on_question: bool):
    wrong_at = None if attempt.correct else attempt.created_at
    if question.review_id is None:
        record = original_record(session, question.id)
        if record is None and (wrong_at or attempt.hints_used):
            make_record(session, question.id, day,
                        wrong_reason(question, attempt) if wrong_at else "使用提示后答对，安排复习。",
                        status="pending" if wrong_at else "hinted", wrong_at=wrong_at)
        elif record and wrong_at:
            record.last_wrong_at = wrong_at
            if record.status == "mastered":
                reset_schedule(record, day)
        elif record and attempt.hints_used and record.status in ("pending", "hinted"):
            reset_schedule(record, day, status="hinted")
        return

    record = required(session, ReviewRecord, question.review_id)
    if wrong_at:
        record.last_wrong_at = wrong_at
    if record.status == "mastered":
        if wrong_at:
            reset_schedule(record, day)
        return
    if not first_on_question or not record.due_on or record.due_on > day.isoformat():
        return
    if wrong_at or attempt.hints_used:
        reset_schedule(record, day, status="pending" if wrong_at else "hinted")
        return
    record.streak += 1
    record.status = "mastered" if record.streak >= 2 else "verifying"
    record.due_on = None if record.status == "mastered" else after(day, 3)


def latest_variant(session, review_id: int):
    return session.scalar(owned(Question).where(Question.review_id == review_id).order_by(Question.id.desc()).limit(1))


def has_attempt(session, question_id: int) -> bool:
    return session.scalar(owned(Attempt).where(Attempt.question_id == question_id).limit(1)) is not None


def to_summary(session, row: ReviewRecord, day: date) -> ReviewSummary:
    original = required(session, Question, row.original_question_id)
    version = required(session, CourseVersion, original.version_id)
    file = required(session, CourseFile, version.file_id)
    variant = latest_variant(session, row.id)
    if variant and has_attempt(session, variant.id):
        variant = None
    return ReviewSummary(
        id=row.id, original_question_id=original.id, file_id=file.id, file_name=file.name,
        version_id=original.version_id, start_line=original.start_line, end_line=original.end_line,
        kind=original.kind, reason=row.reason, status=row.status, due_on=row.due_on,
        is_due=bool(row.due_on and row.due_on <= day.isoformat()), streak=row.streak,
        variant_question_id=variant.id if variant else None, variant_status=variant.status if variant else None,
    )


def list_reviews(db, day: date):
    with db.read() as session:
        statement = owned(ReviewRecord).order_by(ReviewRecord.due_on.is_(None), ReviewRecord.due_on,
                                                ReviewRecord.last_wrong_at.desc(), ReviewRecord.id.desc())
        records = [to_summary(session, row, day) for row in session.scalars(statement)]
        return ReviewList(today=day.isoformat(), due_count=sum(row.is_due for row in records), records=records)


def read_review(db, record_id: int, day: date):
    with db.read() as session:
        row = required(session, ReviewRecord, record_id)
        statement = (
            select(Attempt, Question).join(Question, Attempt.question_id == Question.id)
            .where(Attempt.owner_id == OWNER, Question.owner_id == OWNER,
                   or_(Question.id == row.original_question_id, Question.review_id == row.id))
            .order_by(Attempt.id.desc())
        )
        history = [ReviewHistoryItem(id=attempt.id, question_id=question.id, variant=question.review_id is not None,
                                     correct=attempt.correct, hints_used=attempt.hints_used, created_at=attempt.created_at,
                                     inputs=exercise_sample(question), answer=attempt.answer, feedback=attempt.feedback)
                   for attempt, question in session.execute(statement)]
        return ReviewDetail(**to_summary(session, row, day).model_dump(), history=history)


def add_review(db, question_id: int, day: date):
    with db.write() as session:
        question = required(session, Question, question_id)
        if question.status != "ready":
            raise AppError(409, "invalid_state")
        row = (required(session, ReviewRecord, question.review_id) if question.review_id is not None
               else original_record(session, question_id))
        if row is None:
            row = make_record(session, question_id, day, "手动加入复习。")
        elif row.status == "mastered":
            reset_schedule(row, day)
        return to_summary(session, row, day)


def edit_reason(db, record_id: int, day: date, reason: str):
    with db.write() as session:
        row = required(session, ReviewRecord, record_id)
        row.reason = reason
        return to_summary(session, row, day)


def start_variant(db, settings, record_id: int, day: date) -> int:
    with db.write() as session:
        row = required(session, ReviewRecord, record_id)
        if row.due_on is None or row.due_on > day.isoformat():
            raise AppError(409, "review_not_due")
        previous = latest_variant(session, row.id)
        if previous and previous.status not in ("failed", "rejected") and not has_attempt(session, previous.id):
            return previous.id
        if not settings.model_configured:
            raise AppError(503, "model_not_configured")
        original = required(session, Question, row.original_question_id)
        case = 0 if previous is None else (previous.sample_id + 1) % len(WORD_SAMPLES)
        question = Question(
            owner_id=OWNER, request_id=str(uuid4()), version_id=original.version_id, start_line=original.start_line,
            end_line=original.end_line, sample_id=case, kind=original.kind, status="queued", created_at=timestamp(),
            review_id=row.id,
        )
        session.add(question)
        session.flush()
        return question.id

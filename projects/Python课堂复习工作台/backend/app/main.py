from contextlib import asynccontextmanager
import logging

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import and_, or_, select
from starlette.exceptions import HTTPException

from app.config import OWNER, Settings
from app.courses import check_anchor, file_detail, latest_import, list_files, list_notes, note_view, scan_courses
from app.db import Database
from app.errors import AppError, error_detail
from app.evaluator import Evaluator
from app.models import Attempt, Note, Question
from app.provider import DeepSeek
from app.questions import QuestionWorker, create_question, question_view, reveal_hint, review, save_code, submit_answer
from app.repository import owned, required, timestamp
from app.reviews import add_review, edit_reason, list_reviews, read_review, review_today, start_variant
from app.schemas import (
    Anchor, AnswerInput, AttemptView, ErrorResponse, FileDetail, FileSummary, Health, ImportSummary,
    AddReviewInput, HintInput, NoteInput, NoteUpdate, NoteView, QuestionInput, QuestionView, ReviewDetail,
    ReviewInput, ReviewList, ReviewReasonInput, ReviewSummary, SaveCodeInput,
)

log = logging.getLogger("workbench")


def error_response(status: int, code: str):
    return JSONResponse({"error": error_detail(code)}, status_code=status)


def create_app(settings: Settings | None = None, provider=None, evaluator=None, review_day=review_today):
    settings = settings or Settings()
    db = Database(settings.db_path)
    model = provider or DeepSeek(settings)
    evaluator = evaluator or Evaluator(settings.evaluator_root)

    @asynccontextmanager
    async def lifespan(_app):
        db.migrate()
        worker = QuestionWorker(db, settings, model)
        worker.start()
        _app.state.worker = worker
        _app.state.db = db
        try:
            yield
        finally:
            worker.close()
            db.engine.dispose()

    app = FastAPI(title="Python课堂复习工作台", lifespan=lifespan)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.url.hostname not in ("127.0.0.1", "localhost", "testserver"):
            return error_response(403, "origin_denied")
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        if origin and origin != settings.web_origin or site == "cross-site":
            return error_response(403, "origin_denied")
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return error_response(415, "invalid_request")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(AppError)
    async def handle_application_error(_request, exc):
        return error_response(exc.status, exc.code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request, _exc):
        return error_response(422, "invalid_request")

    @app.exception_handler(HTTPException)
    async def handle_http_error(_request, exc):
        return error_response(exc.status_code, "not_found" if exc.status_code == 404 else "invalid_request")

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request, _exc):
        log.error("Unexpected request failure")
        return error_response(500, "internal_error")

    api = APIRouter(prefix="/api/v1", responses={
        status: {"model": ErrorResponse} for status in (403, 404, 409, 415, 422, 429, 500, 503)
    })

    @api.get("/health", response_model=Health)
    def health():
        return Health(ready=True, model_configured=settings.model_configured, evaluator_ready=evaluator.ready)

    @api.post("/import", response_model=ImportSummary)
    def import_courses():
        return scan_courses(db, settings.course_root)

    @api.get("/import", response_model=ImportSummary | None)
    def last_import():
        with db.read() as session:
            return latest_import(session)

    @api.get("/files", response_model=list[FileSummary])
    def files(q: str = Query(default="", max_length=100)):
        with db.read() as session:
            return list_files(session, q)

    @api.get("/files/{file_id}", response_model=FileDetail)
    def file(file_id: int, version_id: int | None = None):
        with db.read() as session:
            return file_detail(session, file_id, version_id)

    @api.get("/notes", response_model=list[NoteView])
    def notes(file_id: int | None = None, q: str = Query(default="", max_length=100),
              limit: int = Query(default=100, ge=1, le=100), anchored_only: bool = False):
        with db.read() as session:
            return list_notes(session, file_id, q, limit, anchored_only)

    @api.post("/notes", response_model=NoteView, status_code=201)
    def add_note(payload: NoteInput):
        with db.write() as session:
            if payload.version_id is not None:
                check_anchor(session, Anchor.model_validate(payload.model_dump()))
            row = Note(owner_id=OWNER, **payload.model_dump(), updated_at=timestamp())
            session.add(row)
            session.flush()
            return note_view(session, row)

    @api.get("/notes/{note_id}", response_model=NoteView)
    def get_note(note_id: int):
        with db.read() as session:
            return note_view(session, required(session, Note, note_id))

    @api.patch("/notes/{note_id}", response_model=NoteView)
    def edit_note(note_id: int, payload: NoteUpdate):
        with db.write() as session:
            row = required(session, Note, note_id)
            for field, value in payload.model_dump(exclude_unset=True).items():
                setattr(row, field, value)
            row.updated_at = timestamp()
            return note_view(session, row)

    @api.post("/questions", response_model=QuestionView, status_code=202)
    def generate(payload: QuestionInput):
        question_id = create_question(db, settings, payload)
        app.state.worker.wake.set()
        with db.read() as session:
            return question_view(session, required(session, Question, question_id))

    @api.get("/questions", response_model=list[QuestionView])
    def recent_questions(unfinished: bool = False):
        statement = owned(Question)
        if unfinished:
            last_answer = (select(Attempt.correct).where(Attempt.question_id == Question.id, Attempt.owner_id == OWNER)
                           .order_by(Attempt.id.desc()).limit(1).scalar_subquery())
            statement = statement.where(or_(Question.status.in_(("queued", "running", "needs_review")),
                                            and_(Question.status == "ready", last_answer.is_not(True))))
        with db.read() as session:
            return [question_view(session, row) for row in session.scalars(statement.order_by(Question.id.desc()).limit(20))]

    @api.get("/questions/{question_id}", response_model=QuestionView)
    def get_question(question_id: int):
        with db.read() as session:
            return question_view(session, required(session, Question, question_id))

    @api.post("/questions/{question_id}/review", response_model=QuestionView)
    def review_question(question_id: int, payload: ReviewInput):
        return review(db, question_id, payload.decision)

    @api.post("/questions/{question_id}/hint", response_model=QuestionView)
    def unlock_hint(question_id: int, payload: HintInput):
        return reveal_hint(db, question_id, payload.level)

    @api.patch("/questions/{question_id}/draft", response_model=QuestionView)
    def save_question_code(question_id: int, payload: SaveCodeInput):
        return save_code(db, question_id, payload.code)

    @api.post("/questions/{question_id}/answers", response_model=AttemptView, status_code=201)
    def answer_question(question_id: int, payload: AnswerInput):
        return submit_answer(db, evaluator, question_id, payload, review_day())

    @api.get("/reviews", response_model=ReviewList)
    def review_queue():
        return list_reviews(db, review_day())

    @api.post("/reviews", response_model=ReviewSummary, status_code=201)
    def add_to_reviews(payload: AddReviewInput):
        return add_review(db, payload.question_id, review_day())

    @api.get("/reviews/{record_id}", response_model=ReviewDetail)
    def review_history(record_id: int):
        return read_review(db, record_id, review_day())

    @api.patch("/reviews/{record_id}", response_model=ReviewSummary)
    def update_review_reason(record_id: int, payload: ReviewReasonInput):
        return edit_reason(db, record_id, review_day(), payload.reason)

    @api.post("/reviews/{record_id}/variant", response_model=QuestionView, status_code=202)
    def create_review_variant(record_id: int):
        question_id = start_variant(db, settings, record_id, review_day())
        app.state.worker.wake.set()
        with db.read() as session:
            return question_view(session, required(session, Question, question_id))

    app.include_router(api)
    return app


app = create_app()

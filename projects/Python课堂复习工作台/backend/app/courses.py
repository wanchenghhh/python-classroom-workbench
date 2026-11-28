import ast
import hashlib
import io
import re
import tokenize
from pathlib import Path

from sqlalchemy import and_, func, or_, select

from app.config import OWNER
from app.errors import AppError
from app.models import CourseFile, CourseImport, CourseVersion, Note
from app.python_source import python_syntax
from app.repository import owned, required, timestamp
from app.schemas import Anchor, FileDetail, FileSummary, ImportIssue, ImportSummary, NoteView

MAX_SOURCE_BYTES = 262_144
CHAPTER = re.compile(r"^\d{2}(?!\d)")
PRIMARY_FILE = "01-列表练习.py"


class CourseReadError(ValueError):
    pass


def plain_lesson(content: str) -> bool:
    try:
        items = ast.parse(content).body
    except (SyntaxError, ValueError, RecursionError):
        # Some course summaries are plain text saved with a .py extension.
        return False
    return all(isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant)
               and isinstance(item.value.value, str) for item in items)


def read_source(path: Path) -> bytes:
    with path.open("rb") as stream:
        raw = stream.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise CourseReadError("文件超过 256 KB。")
    if b"\0" in raw:
        raise CourseReadError("文件包含空字节，无法作为 Python 文本读取。")
    return raw


def decode_source(raw: bytes) -> str:
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
        return raw.decode(encoding)
    except (UnicodeError, SyntaxError, LookupError):
        return raw.decode("gb18030")


def scan_courses(db, root: Path) -> ImportSummary:
    try:
        root = root.resolve(strict=True)
        chapters = sorted(
            (directory for directory in root.iterdir()
             if CHAPTER.match(directory.name) and directory.is_dir()
             and not (directory.is_symlink() or directory.is_junction())),
            key=lambda directory: directory.name,
        )
        paths = [(chapter.name, path) for chapter in chapters for path in sorted(chapter.rglob("*.py"))]
    except (OSError, RuntimeError):
        raise AppError(503, "source_unavailable") from None

    names = {path.relative_to(root).as_posix() for _, path in paths}
    assets = []
    issues = []
    for chapter, path in paths:
        relative_path = path.relative_to(root).as_posix()
        try:
            if not path.resolve(strict=True).is_relative_to(root) or path.is_symlink():
                raise CourseReadError("文件链接指向非受支持的位置。")
            raw = read_source(path)
            assets.append((chapter, path, hashlib.sha256(raw).hexdigest(), decode_source(raw)))
        except CourseReadError as error:
            issues.append(ImportIssue(path=relative_path, reason=str(error)))
        except UnicodeError:
            issues.append(ImportIssue(path=relative_path, reason="无法识别文件编码。"))
        except (OSError, RuntimeError):
            issues.append(ImportIssue(path=relative_path, reason="无法读取文件。"))
    skipped = len(issues)
    unreadable = {issue.path for issue in issues}

    with db.write() as session:
        existing = {row.relative_path: row for row in session.scalars(owned(CourseFile))}
        current = 0
        updated = 0
        unchanged = 0
        missing = 0
        text_only = 0
        for chapter, path, digest, content in assets:
            relative_path = path.relative_to(root).as_posix()
            entry = existing.get(relative_path)
            if entry is None:
                entry = CourseFile(owner_id=OWNER, relative_path=relative_path, chapter=chapter, name=path.name)
                session.add(entry)
                session.flush()
            version = session.scalar(owned(CourseVersion).where(
                CourseVersion.file_id == entry.id, CourseVersion.digest == digest,
            ))
            if version is None:
                version = CourseVersion(owner_id=OWNER, file_id=entry.id, digest=digest, content=content,
                                        text_only=plain_lesson(content), created_at=timestamp())
                session.add(version)
                session.flush()
            if entry.version_id == version.id and entry.available:
                unchanged += 1
            else:
                updated += 1
            entry.version_id = version.id
            entry.available = True
            text_only += int(version.text_only)
            current += 1
        for relative_path, entry in existing.items():
            if relative_path not in names:
                entry.available = False
                missing += 1
                issues.append(ImportIssue(path=relative_path, reason="目录中已找不到原文件，可查看已保存的版本。"))
            elif relative_path in unreadable:
                entry.available = False

        summary = ImportSummary(chapters=len(chapters), files=current, text_only=text_only, updated=updated,
                                unchanged=unchanged, missing=missing, skipped=skipped, imported_at=timestamp(), issues=issues)
        last = session.scalar(owned(CourseImport))
        if last is None:
            session.add(CourseImport(owner_id=OWNER, summary=summary.model_dump()))
        else:
            last.summary = summary.model_dump()
    return summary


def latest_import(session) -> ImportSummary | None:
    row = session.scalar(owned(CourseImport))
    return ImportSummary.model_validate(row.summary) if row else None


def file_summary(row: CourseFile, version: CourseVersion) -> FileSummary:
    return FileSummary(id=row.id, chapter=row.chapter, name=row.name, relative_path=row.relative_path,
                       version_id=version.id, available=row.available, text_only=version.text_only)


def is_primary_source(row: CourseFile) -> bool:
    return row.chapter.startswith("07") and row.name == PRIMARY_FILE


def note_matches(term: str):
    tags = func.json_each(Note.tags).table_valued("value")
    return or_(Note.body.icontains(term, autoescape=True), Note.title.icontains(term, autoescape=True),
               select(1).select_from(tags).where(tags.c.value.icontains(term, autoescape=True)).exists())


def list_files(session, query: str):
    statement = (
        select(CourseFile, CourseVersion)
        .join(CourseVersion, CourseVersion.id == CourseFile.version_id)
        .where(CourseFile.owner_id == OWNER, CourseVersion.owner_id == OWNER)
        .order_by(CourseFile.chapter, CourseFile.relative_path)
    )
    term = query.strip()
    if term:
        terms = [term]
        if term in ("字符频次", "字符频率"):
            terms.extend(("字符出现的次数", "每个字符出现", "count("))
        matching_note_files = (
            select(CourseVersion.file_id)
            .join(Note, Note.version_id == CourseVersion.id)
            .where(CourseVersion.owner_id == OWNER, Note.owner_id == OWNER,
                   note_matches(term))
        )
        searchable = [CourseFile.relative_path, CourseVersion.content]
        statement = statement.where(or_(
            CourseFile.id.in_(matching_note_files),
            *(col.icontains(word, autoescape=True) for col in searchable for word in terms),
        ))
    return [file_summary(row, version) for row, version in session.execute(statement)]


def file_detail(session, file_id: int, version_id: int | None) -> FileDetail:
    row = required(session, CourseFile, file_id)
    version = required(session, CourseVersion, version_id if version_id is not None else row.version_id)
    if version.file_id != row.id:
        raise AppError(404, "not_found")
    return FileDetail(**file_summary(row, version).model_dump(), content=version.content,
                      current_version_id=row.version_id, can_generate=is_primary_source(row),
                      syntax={} if version.text_only else python_syntax(version.content))


def check_anchor(session, anchor: Anchor) -> tuple[CourseVersion, list[str]]:
    version = required(session, CourseVersion, anchor.version_id)
    lines = version.content.splitlines()
    if not (anchor.start_line <= anchor.end_line <= len(lines)) or anchor.end_line - anchor.start_line >= 30:
        raise AppError(422, "invalid_lines")
    return version, lines


def note_view(session, note: Note) -> NoteView:
    if note.version_id is None:
        return format_note(note, None, None)
    version = required(session, CourseVersion, note.version_id)
    row = required(session, CourseFile, version.file_id)
    return format_note(note, version, row)


def format_note(note: Note, version: CourseVersion | None, row: CourseFile | None) -> NoteView:
    excerpt = ""
    if version and note.start_line is not None and note.end_line is not None:
        excerpt = "\n".join(version.content.splitlines()[note.start_line - 1:note.end_line])
    return NoteView(id=note.id, version_id=note.version_id, start_line=note.start_line, end_line=note.end_line,
                    title=note.title, tags=note.tags, body=note.body, updated_at=note.updated_at,
                    file_id=row.id if row else None, file_name=row.name if row else None,
                    excerpt=excerpt, can_generate=bool(row and is_primary_source(row)))


def list_notes(session, file_id: int | None, query: str = "", limit: int = 100, anchored_only: bool = False):
    statement = (select(Note, CourseVersion, CourseFile)
                 .outerjoin(CourseVersion, and_(CourseVersion.id == Note.version_id, CourseVersion.owner_id == OWNER))
                 .outerjoin(CourseFile, and_(CourseFile.id == CourseVersion.file_id, CourseFile.owner_id == OWNER))
                 .where(Note.owner_id == OWNER).order_by(Note.updated_at.desc(), Note.id.desc()))
    if file_id is not None:
        statement = statement.where(CourseVersion.file_id == file_id)
    elif anchored_only:
        statement = statement.where(Note.version_id.is_not(None))
    term = query.strip()
    if term:
        statement = statement.where(or_(note_matches(term), CourseFile.name.icontains(term, autoescape=True)))
    return [format_note(note, version, row) for note, version, row in session.execute(statement.limit(limit))]

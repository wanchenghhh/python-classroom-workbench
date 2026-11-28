from datetime import date, timedelta
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import OWNER, Settings
from app.errors import AppError
from app.main import create_app
from app.models import ModelUsage, Question
from app.provider import ProviderResult
from app.questions import approved_question
from app.repository import owned

BASE = "/api/v1"


class FakeModel:
    def __init__(self, behavior="normal"):
        self.behavior = behavior
        self.calls = []

    def generate(self, sample, excerpt, kind="read_output"):
        self.calls.append((sample, excerpt))
        if self.behavior == "retry" and len(self.calls) == 1:
            return ProviderResult(error="model_format", retryable=True, input_tokens=10, output_tokens=8)
        draft = approved_question(sample, kind)
        if self.behavior == "conflict":
            draft.answer = sorted(draft.answer)
        return ProviderResult(draft=draft, input_tokens=10, output_tokens=8, elapsed_ms=50)


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "courses"
    chapter = root / "07-容器练习"
    chapter.mkdir(parents=True)
    lesson = chapter / "01-列表练习.py"
    lesson.write_text("# 列表去重\nitems = [3, 1, 3]\n", encoding="utf-8")
    (chapter / "讲解.py").write_text('"""统计每个字符出现的次数，可使用 count。"""\n', encoding="utf-8")
    config = Settings(_env_file=None, course_root=root, db_path=tmp_path / "learning.sqlite3", deepseek_api_key="mock")
    return config, lesson


def import_source(client):
    assert client.post(BASE + "/import", json={}).status_code == 200
    files = client.get(BASE + "/files").json()
    return next(row for row in files if row["name"] == "01-列表练习.py")


def question_payload(source, **kwargs):
    return {"request_id": str(uuid4()), "version_id": source["version_id"], "start_line": 1,
            "end_line": 2, **kwargs}


def question_result(client, question_id):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        row = client.get(f"{BASE}/questions/{question_id}").json()
        if row["status"] not in ("queued", "running"):
            return row
        time.sleep(0.05)
    pytest.fail("Question did not reach a terminal state")


def test_import_search_and_repeat(workspace):
    config, _ = workspace
    with TestClient(create_app(config, FakeModel())) as client:
        initial = client.post(BASE + "/import", json={}).json()
        repeat = client.post(BASE + "/import", json={}).json()
        assert (initial["chapters"], initial["files"], initial["text_only"], repeat["unchanged"]) == (1, 2, 1, 2)
        for query in ("字符频次", "count"):
            assert [item["name"] for item in client.get(BASE + "/files", params={"q": query}).json()] == ["讲解.py"]


def test_versions_notes_search_and_restart(workspace):
    config, lesson = workspace
    with TestClient(create_app(config, FakeModel())) as client:
        file = import_source(client)
        payload = {"version_id": file["version_id"], "start_line": 2, "end_line": 2, "body": "首次出现"}
        note = client.post(BASE + "/notes", json=payload).json()
        lesson.write_text("# 新讲解\nitems = [9]\n", encoding="utf-8")
        assert client.post(BASE + "/import", json={}).json()["updated"] == 1
    with TestClient(create_app(config, FakeModel())) as client:
        assert client.get(f"{BASE}/notes/{note['id']}").json()["excerpt"] == "items = [3, 1, 3]"
        edit = client.patch(f"{BASE}/notes/{note['id']}", json={"body": "保序"})
        assert edit.json()["body"] == "保序"
        assert client.get(BASE + "/files", params={"q": "保序"}).json()[0]["id"] == file["id"]
        lesson.unlink()
        assert client.post(BASE + "/import", json={}).json()["missing"] == 1
        detail = client.get(f"{BASE}/files/{file['id']}", params={"version_id": file["version_id"]}).json()
        assert not detail["available"] and "3, 1, 3" in detail["content"]


def test_independent_notes_metadata_search_and_import_summary(workspace):
    config, *_ = workspace
    with TestClient(create_app(config, FakeModel())) as client:
        assert client.get(BASE + "/import").json() is None
        source = import_source(client)
        summary = client.get(BASE + "/import").json()
        assert summary["files"] == 2 and summary["imported_at"]
        saved = client.post(BASE + "/notes", json={
            "title": "字符串练习", "body": "```python\nprint('a')\n```", "tags": ["冒号测试", "冒号测试"],
        }).json()
        assert saved["version_id"] is None and saved["file_id"] is None and saved["tags"] == ["冒号测试"]
        assert client.post(BASE + "/notes", json={"body": "partial", "version_id": source["version_id"]}).status_code == 422
        attached = client.post(BASE + "/notes", json={
            "body": "相关片段", "title": "保留标题", "tags": ["已归档关键词"], "version_id": source["version_id"],
            "start_line": 1, "end_line": 1,
        }).json()
        assert attached["can_generate"] and attached["file_id"] == source["id"]
        edited = client.patch(f"{BASE}/notes/{attached['id']}", json={"body": "编辑原引用"}).json()
        assert edited["title"] == "保留标题" and edited["tags"] == ["已归档关键词"]
        assert edited["excerpt"] == attached["excerpt"]
    with TestClient(create_app(config, FakeModel())) as client:
        assert client.get(BASE + "/import").json() == summary
        assert [item["id"] for item in client.get(BASE + "/notes", params={"q": "冒号"}).json()] == [saved["id"]]
        assert [item["id"] for item in client.get(BASE + "/files", params={"q": "归档关键词"}).json()] == [source["id"]]
        assert [item["id"] for item in client.get(BASE + "/notes", params={"file_id": source["id"]}).json()] == [attached["id"]]
        assert [item["id"] for item in client.get(BASE + "/notes", params={"anchored_only": True}).json()] == [attached["id"]]


def test_python_reader_highlights_tokens_without_changing_source(workspace):
    config, lesson = workspace
    source = 'def 问候(name):\n    """示例\n    保留行号"""\n    print("🐍 # 这是字符串", 42)  # 注释\n    return f"你好，{name}"\n'
    lesson.write_bytes(source.replace("\n", "\r\n").encode("utf-8"))
    with TestClient(create_app(config, FakeModel())) as client:
        entry = import_source(client)
        payload = client.get(f"{BASE}/files/{entry['id']}").json()
        assert payload["content"] == source.replace("\n", "\r\n")
        tokens = payload["syntax"]

        def pieces(line):
            text = source.splitlines()[line - 1]
            return [(item["kind"], text[item["start"]:item["end"]]) for item in tokens[str(line)]]

        assert pieces(1) == [("keyword", "def"), ("definition", "问候")]
        assert pieces(3) == [("string", '    保留行号"""')]
        assert pieces(4) == [("builtin", "print"), ("string", '"🐍 # 这是字符串"'), ("number", "42"), ("comment", "# 注释")]
        assert pieces(5)[0] == ("keyword", "return")
        plain = next(item for item in client.get(BASE + "/files").json() if item["text_only"])
        assert client.get(f"{BASE}/files/{plain['id']}").json()["syntax"] == {}


def test_unreadable_file_names_are_reported_and_old_excerpt_survives(workspace):
    config, lesson = workspace
    with TestClient(create_app(config, FakeModel())) as client:
        source = import_source(client)
        lesson.write_bytes(b"\x00")
        result = client.post(BASE + "/import", json={}).json()
        assert result["skipped"] == 1 and result["missing"] == 0
        assert result["issues"] == [{"path": source["relative_path"], "reason": "文件包含空字节，无法作为 Python 文本读取。"}]
        archived = client.get(f"{BASE}/files/{source['id']}", params={"version_id": source["version_id"]}).json()
        assert not archived["available"] and "items = [3, 1, 3]" in archived["content"]
        assert client.get(BASE + "/import").json() == result


def test_missing_source_and_invalid_lines(workspace):
    config, _ = workspace
    with TestClient(create_app(config, FakeModel())) as client:
        file = import_source(client)
        response = client.post(BASE + "/notes", json={
            "version_id": file["version_id"], "start_line": 2, "end_line": 9, "body": "无效范围",
        })
        assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_lines"
    config.course_root = config.course_root / "missing"
    with TestClient(create_app(config, FakeModel())) as client:
        assert client.post(BASE + "/import", json={}).json()["error"]["code"] == "source_unavailable"
        assert client.get(BASE + "/files").json()[0]["available"]


def test_model_consent_and_request_idempotency(workspace):
    config, _ = workspace
    model = FakeModel()
    with TestClient(create_app(config, model)) as client:
        source = import_source(client)
        payload = question_payload(source, excerpt="# 列表去重")
        response = client.post(BASE + "/questions", json=payload)
        assert response.json()["error"]["code"] == "consent_required"
        payload["consent"] = True
        first = client.post(BASE + "/questions", json=payload).json()
        assert client.post(BASE + "/questions", json=payload).json()["id"] == first["id"]
        assert question_result(client, first["id"])["status"] == "ready"
        assert model.calls == [([3, 1, 3, 2, 1], "# 列表去重")]


def test_sensitive_content_and_foreign_origin(workspace):
    config, _ = workspace
    with TestClient(create_app(config, FakeModel())) as client:
        source = import_source(client)
        response = client.post(BASE + "/questions", json=question_payload(source, excerpt="C:/work", consent=True))
        assert response.json()["error"]["code"] == "sensitive_excerpt"
        response = client.post(BASE + "/import", json={}, headers={"Origin": "https://example.test"})
        assert response.status_code == 403
        response = client.get(BASE + "/files", headers={"Host": "example.test"})
        assert response.status_code == 403


def test_conflicting_model_requires_review_and_fixed_answer(workspace):
    config, _ = workspace
    with TestClient(create_app(config, FakeModel("conflict"))) as client:
        source = import_source(client)
        question_id = client.post(BASE + "/questions", json=question_payload(source)).json()["id"]
        flagged = question_result(client, question_id)
        assert flagged["status"] == "needs_review" and flagged["candidate"]["answer"] == [1, 2, 3]
        base = f"{BASE}/questions/{question_id}"
        answer = {"answer": [3, 1, 2], "submission_id": str(uuid4())}
        assert client.post(base + "/answers", json=answer).status_code == 409
        assert client.post(base + "/review", json={"decision": "approve"}).json()["status"] == "ready"
        first = client.post(base + "/answers", json=answer).json()
        assert first["correct"] and first["id"] == client.post(base + "/answers", json=answer).json()["id"]
        assert client.post(base + "/answers", json={**answer, "answer": [1, 2, 3]}).status_code == 409
        wrong = client.post(base + "/answers", json={"answer": [1, 2, 3], "submission_id": str(uuid4())}).json()
        assert not wrong["correct"] and wrong["expected"] == [3, 1, 2]


def test_invalid_format_retries_once_and_records_both(workspace):
    config, _ = workspace
    model = FakeModel("retry")
    app = create_app(config, model)
    with TestClient(app) as client:
        source = import_source(client)
        question_id = client.post(BASE + "/questions", json=question_payload(source)).json()["id"]
        ready = question_result(client, question_id)
        assert ready["status"] == "ready" and ready["candidate"] is None
        with app.state.db.read() as session:
            usage = list(session.scalars(owned(ModelUsage).order_by(ModelUsage.id)))
            assert [(row.attempt, row.result) for row in usage] == [(0, "failed"), (1, "passed")]
        assert len(model.calls) == 2


def test_unconfigured_and_budget_refuse_calls(workspace):
    config, _ = workspace
    model = FakeModel()
    with TestClient(create_app(config.model_copy(update={"model_monthly_limit_cny": 0}), model)) as client:
        source = import_source(client)
        question_id = client.post(BASE + "/questions", json=question_payload(source)).json()["id"]
        assert question_result(client, question_id)["error"]["code"] == "budget_exhausted"
    with TestClient(create_app(Settings(_env_file=None, db_path=config.db_path, deepseek_api_key=""), model)) as client:
        assert client.post(BASE + "/questions", json=question_payload(source)).status_code == 503
    assert model.calls == []


def test_interrupted_generation_recovers_state_without_duplicate_call(workspace):
    config, _ = workspace
    model = FakeModel()
    app = create_app(config, model)
    with TestClient(app) as client:
        source = import_source(client)
        with app.state.db.write() as session:
            row = Question(owner_id=OWNER, request_id=str(uuid4()), version_id=source["version_id"],
                           start_line=1, end_line=2, sample_id=0, status="running", created_at="2026-11-27")
            session.add(row)
            session.flush()
            row_id = row.id
    with TestClient(create_app(config, model)) as client:
        assert client.get(f"{BASE}/questions/{row_id}").json()["error"]["code"] == "interrupted"
    assert model.calls == []


def test_find_bug_feedback_and_incremental_hints_survive_restart(workspace):
    config, _ = workspace
    with TestClient(create_app(config, FakeModel())) as client:
        source = import_source(client)
        body = question_payload(source, kind="find_bug")
        question_id = client.post(BASE + "/questions", json=body).json()["id"]
        path = f"{BASE}/questions/{question_id}"
        result = question_result(client, question_id)
        assert result["kind"] == "find_bug" and result["hints"] == [] and "value in result" in result["exercise_code"]
        assert client.post(path + "/hint", json={"level": 2}).status_code == 409
        assert len(client.post(path + "/hint", json={"level": 1}).json()["hints"]) == 1
        assert len(client.post(path + "/hint", json={"level": 2}).json()["hints"]) == 2
        assert len(client.post(path + "/hint", json={"level": 1}).json()["hints"]) == 2
        assert client.post(path + "/answers", json={"submission_id": str(uuid4()), "answer": [3, 1, 2]}).status_code == 422
        wrong = client.post(path + "/answers", json={
            "submission_id": str(uuid4()), "answer": {"line": 4, "behavior": "unchanged"},
        }).json()
        assert not wrong["correct"] and wrong["hints_used"] == 2
        correct = client.post(path + "/answers", json={
            "submission_id": str(uuid4()), "answer": {"line": 4, "behavior": "empty"},
        }).json()
        assert correct["correct"] and "条件写反" in correct["feedback"]["message"]
        assert client.post(BASE + "/questions", json={**body, "kind": "short_code"}).status_code == 409
    with TestClient(create_app(config, FakeModel())) as client:
        restored = client.get(path).json()
        assert len(restored["hints"]) == 2 and restored["last_attempt"]["id"] == correct["id"]


def test_short_code_draft_commits_before_failed_evaluation(workspace):
    config, _ = workspace

    class FailingEvaluator:
        ready = True

        def grade(self, code, sample):
            raise AppError(422, "evaluation_timeout")

    code = "def dedupe(items):\n    while True:\n        pass\n"
    with TestClient(create_app(config, FakeModel(), FailingEvaluator())) as client:
        source = import_source(client)
        question_id = client.post(BASE + "/questions", json=question_payload(source, kind="short_code")).json()["id"]
        question_result(client, question_id)
        path = f"{BASE}/questions/{question_id}"
        assert client.patch(path + "/draft", json={"code": "# draft"}).json()["code_draft"] == "# draft"
        failure = client.post(path + "/answers", json={"submission_id": str(uuid4()), "answer": {"code": code}})
        assert failure.json()["error"]["code"] == "evaluation_timeout"
    with TestClient(create_app(config, FakeModel())) as client:
        result = client.get(path).json()
        assert result["code_draft"] == code and result["last_attempt"] is None


def test_unavailable_evaluator_keeps_submission_draft(workspace):
    config, _ = workspace
    config.evaluator_root = config.db_path.parent / "no-runtime"
    code = "def dedupe(items):\n    return list(dict.fromkeys(items))"
    with TestClient(create_app(config, FakeModel())) as client:
        source = import_source(client)
        question_id = client.post(BASE + "/questions", json=question_payload(source, kind="short_code")).json()["id"]
        question_result(client, question_id)
        path = f"{BASE}/questions/{question_id}"
        response = client.post(path + "/answers", json={"submission_id": str(uuid4()), "answer": {"code": code}})
        assert response.status_code == 503 and response.json()["error"]["code"] == "sandbox_unavailable"
        assert client.get(path).json()["code_draft"] == code


def test_due_review_and_two_independent_variants(workspace):
    config, _ = workspace
    day = date(2026, 11, 27)
    model = FakeModel()
    with TestClient(create_app(config, model, review_day=lambda: day)) as client:
        source = import_source(client)
        question = client.post(BASE + "/questions", json=question_payload(source)).json()["id"]
        question_result(client, question)
        original_path = f"{BASE}/questions/{question}"
        answer = {"submission_id": str(uuid4()), "answer": [1, 2, 3]}
        wrong = client.post(original_path + "/answers", json=answer).json()
        assert client.post(original_path + "/answers", json=answer).json()["id"] == wrong["id"]
        queue = client.get(BASE + "/reviews").json()
        assert queue["due_count"] == 0 and len(queue["records"]) == 1
        first = queue["records"][0]
        assert first["status"] == "pending" and first["due_on"] == "2026-11-28"
        assert "首次出现" in first["reason"]
        path = f"{BASE}/reviews/{first['id']}"
        assert client.post(path + "/variant", json={}).json()["error"]["code"] == "review_not_due"
        assert client.patch(path, json={"reason": "我先排序了"}).json()["reason"] == "我先排序了"
        client.post(original_path + "/hint", json={"level": 1})
        client.post(original_path + "/answers", json={"submission_id": str(uuid4()), "answer": [3, 1, 2]})
        hinted = client.get(path).json()
        assert hinted["status"] == "hinted" and hinted["streak"] == 0 and len(hinted["history"]) == 2
        assert hinted["history"][0]["hints_used"] == 1
        day += timedelta(days=1)
        assert client.get(BASE + "/reviews").json()["due_count"] == 1
        variant = client.post(path + "/variant", json={}).json()
        assert client.post(path + "/variant", json={}).json()["id"] == variant["id"]
        assert variant["version_id"] == first["version_id"] and variant["start_line"] == first["start_line"]
        ready = question_result(client, variant["id"])
        assert ready["is_variant"] and all(type(item) is str for item in ready["inputs"])
        variant_path = f"{BASE}/questions/{variant['id']}/answers"
        response = {"submission_id": str(uuid4()), "answer": list(dict.fromkeys(ready["inputs"]))}
        client.post(variant_path, json=response)
        client.post(variant_path, json=response)
        first_pass = client.get(path).json()
        assert first_pass["status"] == "verifying" and first_pass["streak"] == 1
        assert first_pass["due_on"] == "2026-12-01" and len(first_pass["history"]) == 3
        assert client.post(path + "/variant", json={}).status_code == 409
        day += timedelta(days=3)
        second = client.post(path + "/variant", json={}).json()
        next_ready = question_result(client, second["id"])
        assert ready["inputs"] != next_ready["inputs"]
        client.post(f"{BASE}/questions/{second['id']}/answers", json={
            "submission_id": str(uuid4()), "answer": list(dict.fromkeys(next_ready["inputs"])),
        })
        mastered = client.get(path).json()
        assert mastered["status"] == "mastered" and mastered["streak"] == 2 and mastered["due_on"] is None
        assert mastered["reason"] == "我先排序了"
    with TestClient(create_app(config, model, review_day=lambda: day)) as client:
        mastered = client.get(path).json()
        assert len(mastered["history"]) == 4 and mastered["history"][0]["variant"]
        assert mastered["history"][-1]["answer"] == [1, 2, 3]
        assert mastered["history"][0]["answer"] == ["lime", "fig", "kiwi"]
        client.post(original_path + "/answers", json={"submission_id": str(uuid4()), "answer": [1, 2, 3]})
        again = client.get(path).json()
        assert again["status"] == "pending" and again["streak"] == 0 and again["due_on"] == "2026-12-02"


def test_bad_variant_resets_streak_and_manual_review_is_unique(workspace):
    config, _ = workspace
    day = date(2026, 11, 27)
    with TestClient(create_app(config, FakeModel(), review_day=lambda: day)) as client:
        source = import_source(client)
        question = client.post(BASE + "/questions", json=question_payload(source)).json()["id"]
        question_result(client, question)
        manual = client.post(BASE + "/reviews", json={"question_id": question}).json()
        assert client.post(BASE + "/reviews", json={"question_id": question}).json()["id"] == manual["id"]
        path = f"{BASE}/reviews/{manual['id']}"
        day += timedelta(days=1)
        first = client.post(path + "/variant", json={}).json()["id"]
        first_ready = question_result(client, first)
        client.post(f"{BASE}/questions/{first}/answers", json={
            "submission_id": str(uuid4()), "answer": list(dict.fromkeys(first_ready["inputs"])),
        })
        day += timedelta(days=3)
        second = client.post(path + "/variant", json={}).json()["id"]
        question_result(client, second)
        graded = client.post(f"{BASE}/questions/{second}/answers", json={"submission_id": str(uuid4()), "answer": []})
        assert not graded.json()["correct"]
        status = client.get(path).json()
        assert status["streak"] == 0 and status["due_on"] == "2026-12-02" and status["status"] == "pending"
        assert client.get(BASE + "/reviews").json()["due_count"] == 0
        day += timedelta(days=1)
        third = client.post(path + "/variant", json={}).json()["id"]
        ready = question_result(client, third)
        client.post(f"{BASE}/questions/{third}/hint", json={"level": 1})
        client.post(f"{BASE}/questions/{third}/answers", json={
            "submission_id": str(uuid4()), "answer": list(dict.fromkeys(ready["inputs"])),
        })
        hinted = client.get(path).json()
        assert hinted["status"] == "hinted" and hinted["streak"] == 0


def test_failed_variant_can_retry_and_keeps_original_available(workspace):
    config, _ = workspace
    day = date(2026, 11, 27)

    class VariantModel(FakeModel):
        fail_variant = True

        def generate(self, sample, excerpt, kind="read_output"):
            if isinstance(sample[0], str) and self.fail_variant:
                return ProviderResult(error="model_rejected")
            return super().generate(sample, excerpt, kind)

    model = VariantModel()
    with TestClient(create_app(config, model, review_day=lambda: day)) as client:
        source = import_source(client)
        original = client.post(BASE + "/questions", json=question_payload(source)).json()["id"]
        question_result(client, original)
        review = client.post(BASE + "/reviews", json={"question_id": original}).json()["id"]
        path = f"{BASE}/reviews/{review}"
        day += timedelta(days=1)
        failed = client.post(path + "/variant", json={}).json()["id"]
        assert question_result(client, failed)["status"] == "failed"
        assert client.get(path).json()["variant_status"] == "failed"
        assert client.get(f"{BASE}/questions/{original}").json()["status"] == "ready"
        model.fail_variant = False
        retry = client.post(path + "/variant", json={}).json()["id"]
        assert retry != failed and question_result(client, retry)["status"] == "ready"
        assert client.get(path).json()["is_due"]

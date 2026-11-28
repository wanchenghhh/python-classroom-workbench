"""Run the five approved synthetic samples using the local product and official model."""

import argparse
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import sys
import time
from uuid import uuid4

import httpx

PRODUCT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCT / "backend"))

from app.config import Settings
from app.exercise_samples import SAMPLES, expected_output
from app.questions import TERMINAL_STATUSES
from app.repository import local_now

KINDS = {"read_output": "读输出", "find_bug": "找错", "short_code": "短代码改写"}
ORDER = {
    "阶段2-1": ["read_output"] * 5,
    "阶段2-2": ["read_output", "find_bug", "short_code", "find_bug", "short_code"],
}
REVIEW_DATABASES = {
    "阶段2-3": "validation-stage2-3.sqlite3",
    "阶段3-1": "validation-stage3-1.sqlite3",
    "阶段3-2": "validation-stage3-2.sqlite3",
}
LOOP = """def dedupe(items):
    result = []
    for value in items:
        if value not in result:
            result.append(value)
    return result"""


def api(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    return response.json()


def terminal_question(client, question_id):
    deadline = time.monotonic() + 135
    while time.monotonic() < deadline:
        question = api(client, "GET", f"/questions/{question_id}")
        if question["status"] in TERMINAL_STATUSES:
            return question
        time.sleep(0.75)
    raise RuntimeError("模型任务未在限时内结束。")


def append_evidence(database, question_id, sample_no, stage, kind):
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        attempts = connection.execute(
            "SELECT * FROM model_usage WHERE owner_id = ? AND question_id = ? ORDER BY id", ("local", question_id),
        ).fetchall()
    if not attempts:
        return 0
    validation = {"valid": "合规", "invalid": "无效", "conflict": "结构合规，内容冲突", "pending": "结果未知"}
    outcome = {"passed": "通过", "failed": "失败", "review": "瑕疵待打分", "pending": "失败"}
    target = PRODUCT / "docs" / "evidence" / stage / "冒烟记录.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8", newline="\n") as record:
        if target.stat().st_size == 0:
            record.write(
                "# 冒烟记录（冒烟脚本自动写入，不得手填）\n"
                "- 产品：Python课堂复习工作台\n"
                f"- 阶段：{stage}\n- 模型：DeepSeek / deepseek-flash\n"
                f"- 写入时间：{local_now():%Y-%m-%d %H:%M:%S}\n\n"
                "| 时间 | 链路 | 请求 ID | 输入 token | 输出 token | 首字耗时 | 总耗时 | 结构校验 | 重试次数 | 结果 |\n"
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
            )
        for row in attempts:
            stamp = row["created_at"][:19].replace("T", " ")
            flag = validation[row["validation"]]
            if row["validation"] == "valid":
                flag = "首测合规" if row["attempt"] == 0 else "重试后合规"
            latency = f"{row['elapsed_ms'] / 1000:.2f}s" if row["elapsed_ms"] is not None else "-"
            input_count = row["input_tokens"] if row["input_tokens"] is not None else "-"
            output_count = row["output_tokens"] if row["output_tokens"] is not None else "-"
            record.write(
                f"| {stamp} | 保序去重{KINDS[kind]}样例 {sample_no} | {row['provider_id'] or '-'} | {input_count} | "
                f"{output_count} | 不适用 | {latency} | {flag} | {row['attempt']} | {outcome[row['result']]} |\n"
            )
    return sum(row["result"] == "passed" for row in attempts)


def render_scores(samples, stage):
    sections = [f"# {stage} 真实出题样例",
                "这些题使用合成列表和 DeepSeek 官方 API，源文件版本和行号由工作台保留。"
                "请按题意、来源、答案和解释四项分别给 1–3 分。"
                "1 分表示有明显问题，2 分表示可用，3 分表示清楚准确。"
                "遇到不可接受的题目请另作标记。"]
    for number, question, attempt in samples:
        kind = question["kind"]
        expected = "第 4 行，返回空列表" if kind == "find_bug" else str(attempt["expected"])
        sections.append(
            f"## 样例 {number} {KINDS[kind]}\n\n"
            f"- 来源：第 07 章 {question['file_name']}，版本 {question['version_id']}，"
            f"第 {question['start_line']}–{question['end_line']} 行\n"
            f"- 题面：{question['stem']}\n"
            f"- 输入：`{question['inputs']}`\n"
            f"- 规则答案：{expected}\n"
            f"- 首条提示：{question['hints'][0] if question['hints'] else '作答前保留独立验证'}\n"
            f"- 解释：{attempt['explanation']}\n"
            "- 评分：题意 __ / 来源 __ / 答案 __ / 解释 __\n"
        )
    sheet = PRODUCT / "docs" / "阶段文档" / f"{stage}真实样例.md"
    sheet.write_text("\n\n".join(sections), encoding="utf-8")


def answer_for(kind, sample, index):
    if kind == "find_bug":
        return {"line": 4, "behavior": "empty"}
    if kind == "short_code":
        return {"code": LOOP if index == 2 else "def dedupe(items):\n    return list(dict.fromkeys(items))"}
    return expected_output(sample)


def review_smoke(client, settings, source, clock, stage):
    database_name = REVIEW_DATABASES[stage]
    if (settings.db_path.name != database_name or not settings.db_path.resolve().is_relative_to(PRODUCT / "data")
            or clock is None or not clock.resolve().is_relative_to(PRODUCT / "data")):
        raise RuntimeError("复习验证必须使用隔离验证库和测试日历。")
    initial = date.fromisoformat(clock.read_text(encoding="utf-8-sig").strip())

    def set_day(day):
        clock.write_text(day.isoformat(), encoding="utf-8")
        assert api(client, "GET", "/reviews")["today"] == day.isoformat()

    def ready(question_id):
        question = terminal_question(client, question_id)
        number = len(samples) + 1
        successful = append_evidence(settings.db_path, question_id, number, stage, question["kind"])
        if question["status"] != "ready" or not successful:
            raise RuntimeError(f"样例 {number} 未进入可作答状态。")
        return number, question

    def submit(question, answer):
        return api(client, "POST", f"/questions/{question['id']}/answers", json={
            "answer": answer, "submission_id": str(uuid4()),
        })

    def score(number, question, attempt):
        hinted = api(client, "POST", f"/questions/{question['id']}/hint", json={"level": 1})
        samples.append((number, hinted, attempt))
        print(f"样例 {number} {KINDS[question['kind']]}：通过", flush=True)

    samples = []
    records = []
    set_day(initial)
    if stage != "阶段2-3":
        assert api(client, "GET", "/import")["imported_at"]
        note = api(client, "POST", "/notes", json={
            "title": "保序去重课堂笔记", "body": "记录第一个出现的位置。", "tags": ["保序去重课堂"],
            "version_id": source["version_id"], "start_line": 8, "end_line": 16,
        })
        separate = api(client, "POST", "/notes", json={
            "title": "独立复习笔记", "body": "```python\nitems = [3, 1, 3]\n```", "tags": ["列表复习"],
        })
        assert note["can_generate"] and note["excerpt"] and separate["file_id"] is None
        assert api(client, "GET", "/notes", params={"q": "列表复习"})[0]["id"] == separate["id"]
        assert api(client, "GET", "/files", params={"q": "保序去重课堂"})[0]["id"] == source["id"]
        assert api(client, "GET", f"/notes/{note['id']}")["version_id"] == source["version_id"]
        print("课堂来源、独立笔记与搜索：通过", flush=True)
    for index, kind in enumerate(KINDS):
        created = api(client, "POST", "/questions", json={
            "request_id": str(uuid4()), "version_id": source["version_id"], "start_line": 8, "end_line": 16,
            "sample_id": index, "kind": kind,
        })
        number, question = ready(created["id"])
        wrong = {"read_output": [], "find_bug": {"line": 4, "behavior": "sorted"},
                 "short_code": {"code": "def dedupe(items):\n    return []"}}[kind]
        attempted = submit(question, wrong)
        assert not attempted["correct"]
        saved = api(client, "GET", f"/questions/{question['id']}")
        record_id = saved["review_id"]
        path = f"/reviews/{record_id}"
        assert api(client, "GET", path)["status"] == "pending"
        api(client, "POST", f"/questions/{question['id']}/hint", json={"level": 1})
        corrected = submit(question, answer_for(kind, question["inputs"], index))
        assert corrected["correct"] and corrected["hints_used"] == 1
        record = api(client, "GET", path)
        assert record["status"] == "hinted" and record["streak"] == 0
        records.append((path, record_id))
        score(number, question, corrected)

    set_day(initial + timedelta(days=1))
    for path, record_id in records:
        created = api(client, "POST", path + "/variant", json={})
        assert api(client, "POST", path + "/variant", json={})["id"] == created["id"]
        number, question = ready(created["id"])
        assert question["is_variant"] and question["review_id"] == record_id
        assert all(type(value) is str for value in question["inputs"])
        result = submit(question, answer_for(question["kind"], question["inputs"], 5))
        assert result["correct"] and result["hints_used"] == 0
        assert api(client, "GET", path)["streak"] == 1
        score(number, question, result)

    set_day(initial + timedelta(days=4))
    path, record_id = records[0]
    created = api(client, "POST", path + "/variant", json={})
    number, question = ready(created["id"])
    result = submit(question, expected_output(question["inputs"]))
    assert result["correct"] and result["hints_used"] == 0
    review = api(client, "GET", path)
    assert review["status"] == "mastered" and review["streak"] == 2 and review["due_on"] is None
    assert len(review["history"]) == 4
    score(number, question, result)
    render_scores(samples, stage)
    print(f"真实题目与复习状态：{len(samples)}/7；两次独立通过后完成。验证记录 {record_id}。")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=[*ORDER, *REVIEW_DATABASES], default="阶段2-1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--clock-file", type=Path)
    args = parser.parse_args()
    settings = Settings()
    if not settings.model_configured:
        raise RuntimeError("真实模型未配置。")
    base = f"http://127.0.0.1:{args.port}/api/v1"
    samples = []
    with httpx.Client(base_url=base, timeout=15, trust_env=False) as client:
        if not api(client, "GET", "/health")["model_configured"]:
            raise RuntimeError("正在运行的后端尚未读取模型配置，请重启。")
        api(client, "POST", "/import", json={})
        sources = api(client, "GET", "/files", params={"q": "01-列表练习.py"})
        source = next(row for row in sources if row["name"] == "01-列表练习.py" and row["chapter"].startswith("07"))
        if args.stage in REVIEW_DATABASES:
            return review_smoke(client, settings, source, args.clock_file, args.stage)
        for index, (sample, kind) in enumerate(zip(SAMPLES, ORDER[args.stage])):
            created = api(client, "POST", "/questions", json={
                "request_id": str(uuid4()), "version_id": source["version_id"],
                "start_line": 8, "end_line": 16, "sample_id": index, "kind": kind,
            })
            question = terminal_question(client, created["id"])
            successful = append_evidence(settings.db_path, question["id"], index + 1, args.stage, kind)
            print(f"样例 {index + 1} {KINDS[kind]}：{question['status']}", flush=True)
            if question["status"] != "ready" or not successful:
                if (question.get("error") or {}).get("code") == "model_rejected":
                    raise RuntimeError("DeepSeek 拒绝模型请求。")
                continue
            path = f"/questions/{question['id']}"
            with_hint = api(client, "POST", path + "/hint", json={"level": 1})
            attempt = api(client, "POST", path + "/answers", json={
                "answer": answer_for(kind, sample, index), "submission_id": str(uuid4()),
            })
            saved = api(client, "GET", f"/questions/{question['id']}")
            if attempt["correct"] and saved["last_attempt"]["id"] == attempt["id"] and attempt["hints_used"] == 1:
                samples.append((index + 1, with_hint, attempt))
    if samples:
        render_scores(samples, args.stage)
    print(f"真实题目与判分持久化：{len(samples)}/{len(SAMPLES)}")
    return 0 if len(samples) == len(SAMPLES) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, httpx.HTTPError, StopIteration, sqlite3.Error, AssertionError) as error:
        print(f"真实冒烟中止：{type(error).__name__}。请检查后端连接、源文件、Key 或账户。", file=sys.stderr)
        sys.exit(1)

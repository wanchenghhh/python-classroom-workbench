import pytest

from app.config import Settings
from app.errors import AppError
from app.evaluator import Evaluator, validate_code

LOOP = """def dedupe(items):
    result = []
    seen = set()
    for value in items:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result"""
KEYS = "def dedupe(items):\n    return list(dict.fromkeys(items))"
SORTED = "def dedupe(items):\n    return sorted(set(items))"


@pytest.fixture(scope="module")
def sandbox():
    return Evaluator(Settings().evaluator_root)


@pytest.mark.parametrize("code", [LOOP, KEYS])
def test_real_wasi_grades_both_correct_solutions(sandbox, code):
    correct, feedback = sandbox.grade(code, [3, 1, 3, 2, 1])
    assert correct and feedback.passed == feedback.total == 4


def test_real_wasi_reports_the_first_sorting_difference(sandbox):
    correct, feedback = sandbox.grade(SORTED, [3, 1, 3, 2, 1])
    assert not correct and feedback.inputs == [3, 1, 3, 2, 1]
    assert feedback.actual == [1, 2, 3] and feedback.expected == [3, 1, 2]


def test_real_wasi_grades_words_in_review_variants(sandbox):
    sample = ["pear", "apple", "pear", "grape"]
    assert sandbox.grade(KEYS, sample)[0]
    correct, feedback = sandbox.grade(SORTED, sample)
    assert not correct and feedback.expected == ["pear", "apple", "grape"]


def test_real_wasi_interrupts_loop_and_allows_next_attempt(sandbox):
    with pytest.raises(AppError, match="evaluation_timeout"):
        sandbox.grade("def dedupe(items):\n    while True:\n        pass", [1, 2])
    assert sandbox.grade(KEYS, [1, 2])[0]


def test_real_wasi_host_capabilities_and_output(sandbox, tmp_path):
    marker = tmp_path / "outside.txt"
    marker.write_text("isolated", encoding="utf-8")
    probe = """import os, sys
checks = []
for path in (sys.argv[1], "/lib/stage2-readonly-probe.txt"):
    try:
        with open(path, "r" if path == sys.argv[1] else "w") as stream:
            checks.append("allowed")
    except OSError:
        checks.append("denied")
print(*checks, len(os.environ), hasattr(os, "fork"))"""
    assert sandbox.execute(probe, str(marker)).strip() == b"denied denied 0 False"
    with pytest.raises(AppError, match="sandbox_unavailable"):
        sandbox.execute("print('x' * 5000)")


def test_real_wasi_has_no_socket_capability(sandbox):
    probe = """import _socket
try:
    handle = _socket.socket(2, 1, 0)
except OSError:
    print("denied")
else:
    handle.close()
    print("unexpected socket")
"""
    assert sandbox.execute(probe).strip() == b"denied"


def test_real_wasi_caps_guest_memory(sandbox):
    code = "def dedupe(items):\n    result = [0] * 100000000\n    return result"
    correct, feedback = sandbox.grade(code, [3, 1, 3])
    assert not correct and "内存上限" in feedback.message


def test_short_code_language_does_not_offer_imports_or_file_access():
    for code in ("def dedupe(items):\n    import os\n    return []", "def dedupe(items):\n    return open('name')"):
        with pytest.raises(AppError, match="unsupported_code"):
            validate_code(code)

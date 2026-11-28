"""Product hooks for the root verification script's restart test."""

import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

import httpx

CHECK_DIR = Path(os.environ["RESTART_CHECK_DIR"])
SERVER_FILE = CHECK_DIR / "server.json"
ROUTE = "/api/v1"


def start():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    course_file = CHECK_DIR / "courses" / "07-验证" / "example.py"
    course_file.parent.mkdir(parents=True, exist_ok=True)
    course_file.write_text("values = [3, 1, 3]\n", encoding="utf-8")
    environment = dict(os.environ, DB_PATH=str(CHECK_DIR / "learning.sqlite3"),
                       COURSE_ROOT=str(course_file.parents[1]), DEEPSEEK_API_KEY="")
    log_path = CHECK_DIR / f"server-{port}.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port),
             "--no-access-log"],
            env=environment, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            start_new_session=os.name != "nt",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    url = f"http://127.0.0.1:{port}{ROUTE}"
    with httpx.Client(timeout=1, trust_env=False) as client:
        for _ in range(60):
            try:
                if process.poll() is None and client.get(url + "/health").status_code == 200:
                    match = re.search(r"Started server process \[(\d+)\]", log_path.read_text(encoding="utf-8"))
                    if not match:
                        time.sleep(0.15)
                        continue
                    # The Windows venv executable can be a launcher for another PID.
                    server_pid = int(match.group(1))
                    SERVER_FILE.write_text(json.dumps({"port": port, "pid": server_pid}), encoding="utf-8")
                    print(server_pid)
                    return
            except httpx.TransportError:
                pass
            if process.poll() is not None:
                break
            time.sleep(0.15)
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=3)
    raise RuntimeError("Temporary backend failed to start.")


def call(method, path, **kwargs):
    server = json.loads(SERVER_FILE.read_text(encoding="utf-8"))
    with httpx.Client(timeout=5, trust_env=False) as client:
        response = client.request(method, f"http://127.0.0.1:{server['port']}{ROUTE}{path}", **kwargs)
        response.raise_for_status()
        return response.json()


def write(marker):
    call("POST", "/import", json={})
    source = call("GET", "/files")[0]
    anchored = call("POST", "/notes", json={"version_id": source["version_id"], "start_line": 1,
                                            "end_line": 1, "body": "Archived course excerpt"})
    note = call("POST", "/notes", json={"title": "Restart verification", "tags": ["local"], "body": marker})
    (CHECK_DIR / "anchor-id.txt").write_text(str(anchored["id"]), encoding="utf-8")
    print(note["id"])


def read_marker(note_id):
    note = call("GET", f"/notes/{note_id}")
    assert note["file_id"] is None and note["title"] == "Restart verification" and note["tags"] == ["local"]
    anchor_id = int((CHECK_DIR / "anchor-id.txt").read_text(encoding="utf-8"))
    assert call("GET", f"/notes/{anchor_id}")["excerpt"] == "values = [3, 1, 3]"
    assert call("GET", "/import")["imported_at"]
    print(note["body"])


def main():
    action = sys.argv[1]
    if action == "start":
        start()
    elif action == "write":
        write(sys.argv[2])
    elif action == "read":
        read_marker(int(sys.argv[2]))
    elif action == "stop":
        # The verifier normally terminates the service itself. The hook only
        # stops an instance that still answers on its own recorded port.
        if SERVER_FILE.exists():
            try:
                call("GET", "/health")
            except httpx.TransportError:
                return
            server = json.loads(SERVER_FILE.read_text(encoding="utf-8"))
            import signal
            os.kill(server["pid"], signal.SIGTERM)
    else:
        raise ValueError("Invalid restart check action")


if __name__ == "__main__":
    main()

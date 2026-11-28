"""Start a localhost review verification server with a separate database and calendar."""
import argparse
from datetime import date
from pathlib import Path
import sys

import uvicorn

PRODUCT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCT / "backend"))

from app.config import Settings
from app.main import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--clock-file", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    database = args.database.resolve()
    runtime = (PRODUCT / "data").resolve()
    names = {"validation-stage2-3.sqlite3", "validation-stage3-1.sqlite3", "validation-stage3-2.sqlite3"}
    if database.name not in names or not database.is_relative_to(runtime):
        parser.error("Use a separate stage verification database inside the product data directory.")
    clock = args.clock_file.resolve()
    if not clock.is_relative_to(runtime) or clock.suffix != ".txt":
        parser.error("Place the test calendar .txt inside the product data directory.")

    def test_day():
        return date.fromisoformat(clock.read_text(encoding="utf-8-sig").strip())

    test_day()
    settings = Settings(db_path=database)
    uvicorn.run(create_app(settings, review_day=test_day), host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()

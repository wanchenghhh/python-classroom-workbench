"""Install the pinned CPython WASI release into the product's local data directory."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import stat
import sys
import tempfile
import urllib.request
import zipfile

PRODUCT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCT / "backend"))
from app.config import Settings
from app.evaluator import WASM_DIGEST

ARCHIVE_URL = ("https://github.com/brettcannon/cpython-wasi-build/releases/download/"
               "v3.12.10/python-3.12.10-wasi_sdk-20.zip")
ARCHIVE_DIGEST = "872808f341c1cc8c6795d1617b716300fbf79b79a8d2a45fc9f2d31b086bbc67"


def install(archive: Path, destination: Path):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_DIGEST:
        raise ValueError("The CPython WASI archive digest does not match the pinned release.")
    if destination.exists():
        if (destination / "python.wasm").is_file() and (destination / "lib" / "python3.12").is_dir():
            if hashlib.sha256((destination / "python.wasm").read_bytes()).hexdigest() == WASM_DIGEST:
                return
        raise ValueError("The existing evaluator directory is incomplete. Use a new evaluator directory.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder, zipfile.ZipFile(archive) as package:
        extracted = Path(folder) / "runtime"
        for info in package.infolist():
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError("Unexpected archive member.")
            if info.filename == "python.wasm" or path.parts[:2] == ("lib", "python3.12"):
                package.extract(info, extracted)
        extracted.rename(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    destination = Settings().evaluator_root
    if args.archive:
        install(args.archive, destination)
    else:
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "cpython.zip"
            with urllib.request.urlopen(ARCHIVE_URL, timeout=25) as response, archive.open("wb") as output:
                content = response.read(14 * 1024 * 1024)
                output.write(content)
            install(archive, destination)
    print("CPython 3.12 WASI ready.")


if __name__ == "__main__":
    main()

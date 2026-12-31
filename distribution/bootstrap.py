"""Bootstrap embedded MPI software into a version-specific user directory."""

import argparse
import base64
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

SHA = "@SHA@"
PAYLOAD = b"""@PAYLOAD@"""


def extract(payload, expected, root):
    data = base64.b64decode(b"".join(payload.split()), validate=True)
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit("安裝檔不完整，請重新下載。")
    folder = root / "versions" / expected[:16]
    folder.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(BytesIO(data)) as z:
        if folder.exists():
            for key in z.namelist():
                f = folder / key
                if not f.is_file() or f.read_bytes() != z.read(key):
                    raise SystemExit(
                        "既有版本已被修改，已保留原檔。請將此版本移至備份位置後重試。"
                    )
        else:
            with tempfile.TemporaryDirectory(dir=folder.parent) as t:
                staging = Path(t) / "stage"
                z.extractall(staging)
                staging.rename(folder)
    return folder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm-public-smoke", action="store_true")
    ap.add_argument("--replace-key", action="store_true")
    ap.add_argument("--allow-update-smoke", action="store_true")
    ap.add_argument("--automatic", action="store_true")
    ap.parse_args()
    if not (3, 11) <= sys.version_info[:2] < (3, 15):
        raise SystemExit("請用 Python 3.11 至 3.14，建議 3.12。")
    folder = extract(PAYLOAD, SHA, Path.home() / ".mpi-codex")
    venv = folder / ".venv"
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")

    def run(*cmd):
        subprocess.run(cmd, check=True, cwd=folder, env=env)

    # Use the verified, standard-library-only entry check before venv or pip.
    run(sys.executable, "-I", "-B", "install.py", "--check-entry")
    if not py.exists():
        run(sys.executable, "-m", "venv", venv)
    run(
        py,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "-q",
        "-r",
        "requirements.txt",
    )
    run(py, "-B", "install.py", *sys.argv[1:])


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None

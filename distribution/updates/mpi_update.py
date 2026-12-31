"""Resolve one installed workflow before opening a manuscript. No task data is sent."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC = "5f1474b75d5f186289099f315a823f9bd6fccab9b135203b00b3472e3e5884b7"
REPO = "zhi12458/mpi-translations"
JA_CHANNEL = "@JA_CHANNEL@"
CHANNEL = {
    "en": "https://gist.githubusercontent.com/zhi12458/@EN_CHANNEL@/raw/en.json",
    "fr": f"https://raw.githubusercontent.com/{REPO}/main/distribution/updates/fr.json",
    "ja": f"https://gist.githubusercontent.com/zhi12458/{JA_CHANNEL}/raw/ja.json",
}
PY = "env/Scripts/python.exe" if os.name == "nt" else "env/bin/python"


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def verify(lang, raw):
    envelope = json.loads(raw)
    data = envelope["release"]
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC)).verify(
        bytes.fromhex(envelope["signature"]), canonical(data))
    if (data["language"] != lang or data["channel"] != "stable" or type(data["sequence"]) is not int
            or data["sequence"] < 1 or not re.fullmatch("[0-9a-f]{64}", data["sha256"])):
        raise ValueError("无效的正式发布记录")
    pattern = (rf"https://github\.com/{REPO}/releases/download/fr-[\w.-]+/mpi-fr-setup\.zip"
               if lang == "fr" else
               r"https://gist\.githubusercontent\.com/zhi12458/[0-9a-f]+/raw/[0-9a-f]+/mpi_setup\.py"
               if lang == "en" else
               r"https://gist\.githubusercontent\.com/zhi12458/[0-9a-f]+/raw/[0-9a-f]+/mpi_ja_setup\.py")
    if not re.fullmatch(pattern, data["url"]):
        raise ValueError("非正式下载地址")
    return data


def fetch(url, limit):
    with urlopen(url, timeout=30) as f:
        data = f.read(limit + 1)
        if not f.geturl().startswith("https://") or len(data) > limit:
            raise ValueError("下载异常")
        return data


def apply(lang, release):
    data = fetch(release["url"], 32 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != release["sha256"]:
        raise ValueError("安装包校验失败")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if lang == "fr":
            archive = folder / "package.zip"
            archive.write_bytes(data)
            with ZipFile(archive) as z:
                z.extractall(folder)
            if not (folder / "codex-skills/mpi-translate-fr/SKILL.md").is_file():
                raise ValueError("缺少法语程序")
            args = ["install_fr.py"]
        elif lang == "en":
            (folder / "mpi_setup.py").write_bytes(data)
            args = ["mpi_setup.py", "--automatic"]
        else:
            (folder / "mpi_ja_setup.py").write_bytes(data)
            args = ["mpi_ja_setup.py", "--with-omp"]
        # Never configure credentials as part of a background upgrade.
        subprocess.run([sys._base_executable, "-I", "-X", "utf8", "-B", *args],
                       cwd=folder, check=True, stdout=sys.stderr)


def entry(v):
    return v / ("installed.md" if v.parent.name == "versions" else "entry.md")


def python(v):
    return v / (PY.replace("env/", ".venv/") if v.parent.name == "versions" else PY)


def versions(base):
    pattern = "*" if base.name == "versions" else "v-*"
    for v in base.glob(pattern):
        if (not v.is_symlink() and entry(v).is_file() and (v / "id").is_file()
                and python(v).is_file()):
            yield v


def active(base, dest):
    if dest.is_symlink() or dest.parent.is_symlink():
        raise ValueError("保留自定义入口")
    content = dest.read_bytes()
    for v in versions(base):
        if entry(v).read_bytes() == content:
            return v
    raise ValueError("入口已修改，保留原件")


def sequence(v):
    path = v / "flow.json"
    return json.loads(path.read_bytes())["sequence"] if path.is_file() else 0


def resolve(lang, task, *, resume=False, home=None):
    home = home or Path.home()
    base = home / (".mpi-" + lang)
    dest = home / f".agents/skills/mpi-translate-{lang}/SKILL.md"
    if lang == "en":
        base = home / ".mpi-codex/versions"
        dest = home / ".agents/skills/mpi-translate/SKILL.md"
    marker = task / f".mpi-flow-{lang}.json"
    if marker.exists():
        pin = json.loads(marker.read_bytes())
        v = next((v for v in versions(base) if v.name == pin["version"]
                  and (v / "id").read_text() == pin["id"] and sequence(v) == pin["sequence"]), None)
        if not v:
            raise ValueError("原任务版本缺失，不可改绑新版")
        status = "pinned"
    elif resume or (task / "mpi-references").exists() or (task / "work").exists() or (
            task / "inputs").exists() or (task / "source.json").exists():
        return {"status": "legacy", "message": "旧任务不联网，不改绑。按原记录定位旧版 entry.md。"}
    else:
        with (base / ".update-lock").open("a+b") as lock:
            try:
                if os.name == "nt":
                    import msvcrt
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                v, status = active(base, dest), "fallback: busy"
            else:
                v, status = refresh(lang, base, dest)
        task.mkdir(exist_ok=True, parents=True)
        pin = dict(version=v.name, id=(v / "id").read_text(), sequence=sequence(v))
        with marker.open("xb") as out:
            out.write(canonical(pin))
    return dict(status=status, entry=str(entry(v)), python=str(python(v)),
                skill=str(v if lang == "en" else v / f"codex-skills/mpi-translate-{lang}"), **pin)


def refresh(lang, base, dest):
    v = active(base, dest)
    old = v
    try:
        release = verify(lang, fetch(CHANNEL[lang], 16384))
        status = "current"
        if release["sequence"] > sequence(v):
            if lang == "en" and not (base.parent / "allow-update-smoke").is_file():
                return v, "pending-consent"
            apply(lang, release)
            v = active(base, dest)
            if sequence(v) != release["sequence"]:
                raise ValueError("安装后版本不符")
            status = "updated"
    except Exception as exc:
        # The installers stage and test before switching. Restore only a managed entry.
        current = active(base, dest)
        if current != old:
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                backup = Path(tmp) / "entry"
                backup.write_bytes(entry(old).read_bytes())
                if active(base, dest) == current:
                    backup.replace(dest)
        v = old
        status = "fallback: " + type(exc).__name__
    return v, status


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("language", choices=CHANNEL)
    parser.add_argument("task", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    print(json.dumps(resolve(args.language, args.task, resume=args.resume), ensure_ascii=False))

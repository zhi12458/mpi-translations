"""Build only allowlisted MPI skills. No working tree archive or credentials."""

import argparse
import base64
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "af795df625eca95ab138094bd25172266007f24f"
T1 = "59c0c766f0d071120ad77b004e608096549a983a"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def apply_codex_policy(files):
    """Derive a separate MPI distribution without editing the pinned sources."""
    patch = (HERE / "codex-model.patch").read_bytes().replace(b"\r\n", b"\n")
    prefix = "skills/mpi-strategy-t1-codex/"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        names = [name for name in files if name.startswith(prefix)]
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(files[name])
        subprocess.run(
            ["git", "-c", "core.autocrlf=false", "apply", "--no-index", "-"],
            cwd=root, input=patch, check=True,
        )
        subprocess.run(
            [sys.executable, "-I", "-B", "scripts/validate_package.py"],
            cwd=root / prefix, check=True, stdout=subprocess.PIPE,
        )
        subprocess.run(
            [sys.executable, "-I", "-B", HERE / "check_codex.py", root],
            check=True,
        )
        for name in names:
            files[name] = (root / name).read_bytes()
    return sha(patch)


def build(mpi, strategy, out, channel=None):
    mpi_rev = subprocess.check_output(
        ["git", "-C", str(mpi), "rev-parse", "--verify", "HEAD"], text=True
    ).strip()

    def project_file(name):
        return subprocess.check_output(
            ["git", "-C", str(mpi), "show", f"{mpi_rev}:{name}"]
        )

    files = {}
    for ref, name in [(BASE, "mpi-strategy-t1"), (T1, "mpi-strategy-t1-codex")]:
        folder = "skills/" + name
        data = subprocess.check_output(
            ["git", "-C", str(strategy), "archive", ref, folder]
        )
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for entry in archive:
                if entry.isfile():
                    files[entry.name] = archive.extractfile(entry).read()
    patch_sha = apply_codex_policy(files)
    sm = "codex-skills/mpi-supporting-material-reader-gate/"
    for line in project_file(sm + "MANIFEST.sha256").decode("utf-8").splitlines():
        digest, name = line.split("  ")
        if name.startswith("assets/"):
            continue  # generated and hash-checked at install
        if not name.startswith(("scripts/", "references/", "agents/")) and name not in (
            ".gitignore",
            "SKILL.md",
        ):
            raise ValueError(name)
        if ".." in Path(name).parts:
            raise ValueError(name)
        data = project_file(sm + name)
        if sha(data) != digest:
            raise ValueError(name)
        files[sm + name] = data
    for name in [
        sm + "MANIFEST.sha256",
        "codex-skills/mpi-pptx-translation/SKILL.md",
        "codex-skills/mpi-pptx-translation/references/implementation-notes.md",
        "references/workflows/xmind-translation.md",
    ]:
        files[name] = project_file(name)
    for name in ["install.py", "mpi.py", "mpi_keys.py", "mpi_refs.py", "entry.md", "requirements.txt", "AGENTS.md"]:
        files[name] = (HERE / "app" / name).read_bytes()
    for name in ("mpi_formats.py", "mpi_mind.py", "mpi_slides.py", "mpi_handout.py", "mpi_sample.py", "formats.md"):
        files[name] = (HERE / "formats" / name).read_bytes()
    updater = (HERE / "updates/mpi_update.py").read_bytes()
    if channel is not None:
        if not re.fullmatch("[0-9a-f]{32}", channel):
            raise ValueError("Invalid channel")
        updater = updater.replace(b"@EN_CHANNEL@", channel.encode())
    files["mpi_update.py"] = updater
    files["flow.json"] = b'{"sequence":4}'
    for name, data in files.items():
        if re.search(
            rb"(/Users/[^/\s]+/|sk-[a-zA-Z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|BEGIN [A-Z ]*PRIVATE KEY)",
            data,
        ):
            raise ValueError("Inspect " + name)
        data.decode("utf-8")
    manifest = {k: sha(v) for k, v in sorted(files.items())}
    files["checksums.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "mpi-codex.zip"
    with zipfile.ZipFile(dest, "w") as z:
        for k, v in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(k), v, compress_type=zipfile.ZIP_DEFLATED)
    binary = dest.read_bytes()
    (out / "mpi-codex.b64").write_bytes(base64.encodebytes(binary))
    (out / "SHA256SUMS").write_text(sha(binary) + "  mpi-codex.zip\n")
    (out / "checksums.json").write_bytes(files["checksums.json"])
    print(len(files), len(binary), sha(binary))

    loader = (HERE / "bootstrap.py").read_text(encoding="utf-8")
    loader = loader.replace("@SHA@", sha(binary)).replace(
        "@PAYLOAD@", base64.encodebytes(binary).decode()
    )
    (out / "mpi_setup.py").write_bytes(loader.encode())
    sources = {
        "mpi_commit": mpi_rev,
        "base_commit": BASE,
        "t1_codex_commit": T1,
        "codex_policy_patch_sha256": patch_sha,
        "zip_sha256": sha(binary),
        "installer_sha256": sha(loader.encode()),
        "checksums_sha256": sha(files["checksums.json"]),
        "builder_sha256": sha(Path(__file__).read_bytes()),
        "bootstrap_sha256": sha((HERE / "bootstrap.py").read_bytes()),
    }
    (out / "build-info.json").write_text(
        json.dumps(sources, indent=2) + "\n", encoding="utf-8"
    )
    print("installer", sources["installer_sha256"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for name in ("mpi", "strategy", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--channel")
    build(**vars(ap.parse_args()))

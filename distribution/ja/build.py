"""Build the standalone installer from a committed allowlist. No publishing."""
import base64
import hashlib
import io
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SKILL = "codex-skills/mpi-translate-ja/"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(dest, channel=None):
    if channel is not None and not re.fullmatch("[0-9a-f]{32}", channel):
        raise ValueError("Invalid Japanese channel ID")
    revision = git("rev-parse", "HEAD").decode().strip()
    names = ["distribution/updates/mpi_update.py", "distribution/ja/AGENTS.md", "distribution/app/mpi_refs.py", "distribution/app/mpi_keys.py", "distribution/app/mpi_deepseek.py", "LICENSE", "references/workflows/chinese-to-japanese.md"]
    for name in git("ls-tree", "-r", "--name-only", revision, "--", SKILL).decode().splitlines():
        if re.fullmatch(r"SKILL\.md|agents/openai\.yaml|scripts/[a-z_]+\.py|references/[a-z-]+\.md|"
                        r"assets/(manual-20261225\.docx|glossary-20261226\.xlsx)|"
                        r"vendor/(README\.md|validate_semantic_segmentation\.py)", name[len(SKILL):]):
            names.append(name)
    support = {"distribution/formats/" + f: SKILL + ("references/" if f.endswith(".md") else "scripts/") + f
               for f in ("mpi_formats.py", "mpi_mind.py", "mpi_slides.py", "mpi_handout.py", "mpi_sample.py", "formats.md")}
    names.extend(support)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name in sorted(names):
            raw = git("show", f"{revision}:{name}")
            if re.search(rb"/Users/[^/\s]+/|sk-[a-zA-Z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|BEGIN .*PRIVATE KEY", raw):
                raise ValueError(name)
            if name == "distribution/updates/mpi_update.py" and channel:
                raw = raw.replace(b"@JA_CHANNEL@", channel.encode())
            target = {**support, "distribution/updates/mpi_update.py": SKILL + "scripts/mpi_update.py",
                      "distribution/ja/AGENTS.md": "AGENTS.md",
                      "distribution/app/mpi_deepseek.py": SKILL + "scripts/mpi_deepseek.py",
                      "distribution/app/mpi_keys.py": SKILL + "scripts/mpi_keys.py",
                      "distribution/app/mpi_refs.py": SKILL + "scripts/mpi_refs.py"}.get(name, name)
            z.writestr(zipfile.ZipInfo(target), raw, compress_type=zipfile.ZIP_DEFLATED)
    archive = data.getvalue()
    digest = hashlib.sha256(archive).hexdigest()
    script = git("show", f"{revision}:distribution/ja/installer.py")
    payload = base64.b64encode(archive)
    lines = [b"    " + repr(payload[i:i+100]).encode() for i in range(0, len(payload), 100)]
    script += b"\n\nPAYLOAD = (\n" + b"\n".join(lines) + b"\n)\n"
    script += f'DIGEST = "{digest}"\nif __name__ == "__main__":\n    main(PAYLOAD, DIGEST, "{revision}")\n'.encode()
    dest.write_bytes(script)
    print("source", revision, "files", len(names), "sha256", hashlib.sha256(script).hexdigest())


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2])

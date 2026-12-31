"""Verify pinned inputs and export two synthetic Word samples. No service calls."""

import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import prepare
import scoring
import word_ja
import workflow

SKILL = Path(__file__).resolve().parents[1]
MANUAL = SKILL / "assets/manual-20261225.docx"
TERMS = SKILL / "assets/glossary-20261226.xlsx"


def verify():
    for path, digest in [
        (MANUAL, scoring.PUBLIC_MANUAL_SHA256),
        (TERMS, "b4849c2c67d05848deaa5b6b67328475c4c386b6d250657397eecd0bf3366131"),
        (SKILL / "vendor/validate_semantic_segmentation.py",
         "ae9166656dce703bbe33a95b8fb0994cd8a3522b6b4c58d9dd5d87a9af1aa81d"),
    ]:
        if prepare.sha(path.read_bytes()) != digest:
            raise ValueError(f"文件版本不符 {path.name}")
    if len(prepare.glossary(TERMS.read_bytes())[1]) != 567:
        raise ValueError("术语表行数不符")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "练习.txt"
        source.write_bytes("静坐片刻。".encode())
        prepare.prepare(argparse.Namespace(
            source=source, rules=MANUAL, glossary=TERMS, sheet=None, select=None,
            roles=None, tables=None, english=None, english_select=None,
            english_scope=None, english_sha256=None, out=root / "inputs"
        ))
        workflow.check_rubric(root)
    print("已核对日译手册、567 条术语和中文拆分校验器")


def demo(dest):
    dest.mkdir(parents=True, exist_ok=False)
    rows = [
        dict(id="P001", role="title", zh="静坐片刻", ja="ひととき、静かに座る"),
        dict(id="P002", role="body", zh="闭上眼睛，感受自己的呼吸。",
             ja="目を閉じて、自分の呼吸を感じてみましょう。",
             ruby=[dict(base="呼吸", reading="こきゅう")]),
        dict(id="P003", role="body", zh="不必着急。", ja="急ぐ必要はありません。"),
    ]
    word_ja.export(rows, dest)
    print("模拟样稿已导出并回读", dest)


def cli_support():
    cli = shutil.which("codex")
    if cli:
        result = subprocess.run([cli, "exec", "--help"], capture_output=True, timeout=30)
        if not result.returncode and all(flag in result.stdout for flag in (
            b"--no-read-memories", b"--no-subagents", b"--ignore-user-config",
            b"--effort", b"--web-search", b"--ephemeral", b"--sandbox", b"--json",
        )):
            return "Codex CLI 参数已检查，独立会话未实测"
    return "Codex CLI 未找到或参数不全，须补齐后才能独立审校"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", type=Path)
    options = parser.parse_args()
    verify()
    if options.demo:
        from credentials_ja import vault
        vault()  # Verify the platform backend without reading credentials.
        demo(options.demo)
    print(cli_support())

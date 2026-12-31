"""Offline readiness checks. No API calls and no assumed reviewer identities."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import omp_fr
import docx
import openpyxl

from scoring import MANUAL_SHA256
from terms import load_glossary, lookup

SK = Path(__file__).resolve().parents[1]
GLOSSARY_SHA256 = "b8b3eac62ade9b593c90b3d62cf15b290a4e6fa06fff017d41d926d694b61e8a"


def assets(root):
    manual = root / "法语翻译流程标准202612-V2.pdf"
    if hashlib.sha256(manual.read_bytes()).hexdigest() != MANUAL_SHA256:
        raise ValueError("V2 标准 PDF 摘要不符")
    glossary = load_glossary(root / "静心学堂中法术语库-V3.xlsx", GLOSSARY_SHA256)
    if (len(glossary.by_term) != 3177 or glossary.summary()["rows"] != 4015
            or lookup(glossary, "同喜班", "handbook")["status"] != "candidate"
            or lookup(glossary, "行", "dharma")["status"] != "human_review"):
        raise ValueError("V3 术语库数量或查询结果异常")
    return glossary.summary()


def main():
    parser = argparse.ArgumentParser(description="本地资料、隔离规则与模拟交付自检")
    parser.add_argument("--demo", type=Path, help="在新目录运行回归、生成并回读三份样稿")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or (docx.__version__, openpyxl.__version__) != ("1.2.0", "3.1.5"):
        raise RuntimeError("需要 Python 3.12、python-docx 1.2.0、openpyxl 3.1.5")
    info = assets(SK / "assets")
    print(json.dumps(dict(manual_sha256=MANUAL_SHA256, glossary=info), ensure_ascii=False))
    if args.demo:
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", SK / "tests"], check=True)
        subprocess.run([sys.executable, "-B", SK / "tests/demo.py", args.demo], check=True)
        print("模拟样稿", args.demo / "交付样例")
    cli = shutil.which("codex")
    support = False
    if cli:
        probe = subprocess.run([cli, "exec", "--help"], capture_output=True, timeout=30)
        support = probe.returncode == 0 and all(flag in probe.stdout for flag in
            (b"--ephemeral", b"--sandbox", b"--no-read-memories", b"--skip-git-repo-check"))
    print("Codex 独立会话 CLI 参数检查", "支持" if support else "未确认，请核实当前客户端的独立会话能力")
    try:
        print("OMP 路径及版本", *omp_fr.runtime())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("OMP 尚不可用，默认流程需补齐", error)
    print("默认 C＋OMP＋DeepSeek。请另核对模型权限、DeepSeek 本机凭据、额度及稿件授权。")
    print("未调用模型。真实会话隔离、语言质量、Word 逐页版面及人工审定须另验。")


if __name__ == "__main__":
    main()

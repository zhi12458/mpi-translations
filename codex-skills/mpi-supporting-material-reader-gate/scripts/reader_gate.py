"""Prepare an English-only reader copy and check unmodified reader verdicts."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


def sanitize(target):
    lines = target.read_text(encoding="utf-8").splitlines()
    if not any(line.strip() for line in lines):
        raise ValueError("Empty manuscript")
    # Remove URLs, not the surrounding attribution. Keep source line identifiers.
    lines = [re.sub(r"https?://\S+", "", line).rstrip() for line in lines]
    text = "\n".join(f"P{i:03d} {line}" for i, line in enumerate(lines))
    if re.search(r"[\u3400-\u9fff\uf900-\ufaff]|\b(?:OpenAI|GPT|DeepSeek|Codex|"
                 r"term[-_ ]map|old draft|previous draft|reviewer comments?)\b", text, re.I):
        raise ValueError("Reader copy contains possible contamination")
    return text.encode("utf-8")


def check(target, reader, replies):
    data = sanitize(target)
    if data != reader.read_bytes():
        raise ValueError("Reader input does not match current target")
    digest = hashlib.sha256(data).hexdigest()
    if len(replies) != 2 or replies[0].samefile(replies[1]):
        raise ValueError("Need separate general and Dharma replies")
    report = {"target_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
              "input_sha256": digest, "readers": {}}
    for name, path in zip(("general", "dharma"), replies):
        raw = path.read_bytes()
        reply = json.loads(raw)
        if not isinstance(reply, dict) or reply.get("input_sha256") != digest:
            raise ValueError(f"{name}: missing or stale reader digest")
        if set(reply) != {"input_sha256", "blockers", "suggestions"}:
            raise ValueError(f"{name}: unexpected verdict format")
        for key in ("blockers", "suggestions"):
            if not isinstance(reply[key], list):
                raise ValueError(f"{name}: expected {key} list")
        report["readers"][name] = dict(reply, reply_sha256=hashlib.sha256(raw).hexdigest())
    report["blocker_count"] = sum(len(r["blockers"]) for r in report["readers"].values())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check"))
    parser.add_argument("target", type=Path)
    parser.add_argument("reader", type=Path)
    parser.add_argument("replies", nargs="*", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        data = sanitize(args.target)
        with args.reader.open("xb") as out:
            out.write(data)
        print(hashlib.sha256(data).hexdigest())
        return 0
    report = check(args.target, args.reader, args.replies)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["blocker_count"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        sys.exit(str(error))

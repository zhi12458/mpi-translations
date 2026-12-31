"""Check visible translator notes against the selected Chinese and one scored edition."""

import argparse
import json
import re
from pathlib import Path

from official import load
from scoring import make_scope
from stages import checked_target

MARK = "（訳注）"
LABEL = re.compile(r"(?:^|[（(\[【〔※])\s*[訳譯译]\s*者?\s*[注註](?=[）)\]】〕：:\s\d一二三四五六七八九十]|$)")
END = re.compile(r"[。！？!?][」』）】”’]*$")


def visible_notes(rows):
    for row in rows:
        pid = row["id"]
        lines = row["ja"].split("\n")
        previous = ""
        for i, line in enumerate(lines):
            if not LABEL.search(line):
                if line.strip():
                    previous = line.strip()
                continue
            body = line[len(MARK):]
            if (
                not line.startswith(MARK)
                or LABEL.search(body)
                or not body.strip()
                or line.splitlines() != [line]
                or not previous
            ):
                raise ValueError(f"{pid} 译注须在正文之后独占一行，以{MARK}开头")
            if not END.search(previous) and any(
                s.strip() and not s.startswith(MARK) for s in lines[i + 1:]
            ):
                raise ValueError(f"{pid} 段内译注只能放在句间")
            yield pid, line


def template(root, version, rows=None):
    if not version or version in (".", "..") or Path(version).name != version:
        raise ValueError("版本须是单个目录名")
    if rows is None:
        rows = load(root / "versions" / version / "target.json")
    checked_target(root, rows)
    scope = make_scope(rows)
    result = {
        "version": version,
        "source_sha256": scope["source_sha256"],
        "target_sha256": scope["target_sha256"],
        "notes": [
            dict(
                id=pid, note=line, sources=[dict(id="", quote="")],
                scope="passage", reason="", limit="",
            )
            for pid, line in visible_notes(rows)
        ],
    }
    return result, {r["id"]: r["zh"] for r in rows}


def check_notes(root, version, rows=None):
    """Validate the same frozen rows used to build the review prompt or score."""
    expected, chinese = template(root, version, rows)
    entries = expected.pop("notes")
    path = root / "versions" / version / "translation-notes.json"
    if entries and not path.is_file():
        raise ValueError(f"{version} 有可见译注，缺少 {path.name}")
    if path.exists():
        record = load(path)
        notes = record.pop("notes", None) if isinstance(record, dict) else None
        if record != expected:
            raise ValueError(f"{version} 译注记录的版本、原文或译文摘要不匹配")
        if not isinstance(notes, list) or len(notes) != len(entries):
            raise ValueError(f"{version} 译注记录与可见译注数量不符")
        for item, visible in zip(notes, entries):
            pid = visible["id"]
            if (
                not isinstance(item, dict)
                or item.keys() != visible.keys()
                or item["id"] != pid
                or item["note"] != visible["note"]
            ):
                raise ValueError(f"{pid} 须按原顺序逐条登记译注原行及核定字段")
            if item["scope"] != "passage" or any(
                not isinstance(item[k], str) or not item[k].strip() for k in ("reason", "limit")
            ):
                raise ValueError(f"{pid} 仅限本处试用，须写明理由和适用边界")
            if not isinstance(item["sources"], list) or not item["sources"]:
                raise ValueError(f"{pid} 缺少中文原文依据")
            for source in item["sources"]:
                if not isinstance(source, dict) or source.keys() != {"id", "quote"}:
                    raise ValueError(f"{pid} 须逐条提供出处段号及中文短引")
                ref, quote = source["id"], source["quote"]
                if (
                    not isinstance(ref, str)
                    or not isinstance(quote, str)
                    or not re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", quote)
                    or quote not in chinese.get(ref, "")
                ):
                    raise ValueError(f"{pid} 所引文字须逐字连续出自所选中文原段 {ref}")
    return dict(expected, count=len(entries), ids=[entry["id"] for entry in entries])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("version")
    parser.add_argument("--template", action="store_true")
    args = parser.parse_args()
    try:
        if args.template:
            result, _ = template(args.root, args.version)
        else:
            result = check_notes(args.root, args.version)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
    print(json.dumps(result, ensure_ascii=False, indent=2))

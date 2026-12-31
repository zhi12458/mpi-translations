"""Export an internal Word revision log and two source-labelled blind backtranslations."""

import argparse
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

import differences
import word_ja
from docx.text.run import Run
from official import load
from stages import visible


def history(root, versions):
    if not versions:
        raise ValueError("至少需要一个已核对的版本")
    folders = [root / "versions" / v for v in versions]
    records = [load(folder / "differences.json") for folder in folders]
    differences.validate(records)
    for i, (folder, rows) in enumerate(zip(folders, records)):
        target = load(folder / "target.json")
        word_ja.validate(target)
        if [(r["id"], r["zh"], visible(r)) for r in target] != [
            (r["id"], r["zh"], r["ja"]) for r in rows
        ] or rows[0]["version"] != folder.name:
            raise ValueError(f"{folder.name} 的差异记录与中日稿不符")
        decisions = folder / "decisions.json"
        resolutions = load(decisions).get("resolutions", {}) if decisions.exists() else {}
        for j, row in enumerate(rows):
            if not all(row[k].strip() for k in ("gpt", "deepseek", "kind", "reason", "action")):
                raise ValueError(f"{folder.name} {row['id']} 缺少回译或裁决")
            # A carried result must reproduce both backtranslations and the reviewed Japanese.
            if row["rechecked"] != f"{folder.name} 本轮双模型回译" and (
                not i
                or any(
                    row[k] != records[i - 1][j][k] for k in ("ja", "gpt", "deepseek", "rechecked")
                )
            ):
                raise ValueError(f"{folder.name} {row['id']} 回译来源无法核实")
            row["resolution"] = resolutions.get(row["id"], "")
    return target, records


def judgment(row):
    text = f"{row['version']} 判定 · {row['kind']}\n{row['reason']}\n处理 · {row['action']}"
    if row["resolution"]:
        text += "\n最终依据 · " + row["resolution"]
    return text


def annotated_document(target, records):
    doc = word_ja.make_document(target, bilingual=False, status="work")
    doc.core_properties.subject = "内部修订工作记录 · 待人工审定"
    # Include table cells, linked TOC entries and the outer ruby runs only.
    for p, versions in zip(doc.element.body.xpath(".//w:p"), zip(*records)):
        notes = []
        for old, new in pairwise(versions):
            if old["ja"] == new["ja"]:
                continue
            notes.append(
                f"原段号 {old['id']}　{old['version']} → {new['version']}\n"
                f"原日文 · {old['ja']}\n{judgment(old)}\n{judgment(new)}"
            )
        if notes:
            runs = [Run(r, doc) for r in p.xpath("./w:r|./w:hyperlink/w:r")]
            doc.add_comment(runs, text="\n\n".join(notes), author="MPI · AI 审校", initials="AI")
    return doc


def markdown(rows, key, label):
    parts = [
        f"# {label} 中文回译稿",
        f"对应日文 {rows[0]['version']}，共 {len(rows)} 段。各段注明实际回译版本。此稿仅供核查日文含义。",
    ]
    for row in rows:
        source = row["rechecked"].split()[0]
        parts.extend([f"## {row['id']} · 回译来源 {source}", row[key]])
    return "\n\n".join(parts) + "\n"


def export(root, versions, destination=None):
    root = Path(root)
    target, records = history(root, versions)
    work, dest = root / "work", root / "交付/回译底稿"
    if destination:
        work, dest = Path(destination), Path(destination) / "回译底稿"
    work.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as tmp:
        log = Path(tmp) / "修订工作记录.docx"
        check = {"comments": 0}
        if len(records) > 1:
            doc = annotated_document(target, records)
            doc.save(log)
            check = word_ja.verify(log, target, bilingual=False)
            check["comments"] = len(doc.comments)
        for key, label in (("gpt", "GPT"), ("deepseek", "DeepSeek Pro")):
            path = Path(tmp) / f"{label} 中文回译稿.md"
            path.write_text(markdown(records[-1], key, label), encoding="utf-8")
            path.replace(dest / path.name)
        if log.exists():
            log.replace(work / log.name)
    return check


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("versions", nargs="+", help="按先后顺序给出版本，如 v1 v2 v3")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    print(export(args.root, args.versions, args.out))

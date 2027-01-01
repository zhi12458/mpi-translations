"""Freeze the original and an ordered Chinese transcript. Never rewrite the input."""
from __future__ import annotations

import hashlib
import json
from itertools import zip_longest
from pathlib import Path

from scoring import validate_focus
from word_fr import HAN, STYLES

FIELDS = ("subject", "negation", "degree", "condition", "logic")


def digest(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                           separators=(",", ":")).encode()
    return hashlib.sha256(value).hexdigest()


def read(path):
    # A duplicate key can expose extra text in a blind reader's raw JSON
    # even though an ordinary JSON decoder only returns the last value.
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError(f"{Path(path).name} 含重复字段")
        return result

    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def write(path, data):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def present(value):
    return isinstance(value, str) and bool(value.strip())


def ordered(expected, actual, label):
    seen = set()
    for value in actual:
        if value in seen:
            raise ValueError(f"{label} 重复 {value}")
        seen.add(value)
    for want, got in zip_longest(expected, actual):
        if want != got:
            raise ValueError(f"{label} 遗漏或顺序有误，应为 {want}，实际 {got}")


def extract(original: Path):
    """Simple text and Word only. Reject ambiguous layouts instead of flattening silently."""
    suffix = original.suffix.lower()
    if suffix == ".txt":
        return [("paragraph", s) for s in original.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    if suffix != ".docx":
        raise ValueError("请提供逐块核对的中文记录和转录说明")
    from docx import Document
    from docx.oxml.ns import qn

    doc = Document(original)
    body = doc.element.body
    special = {"tbl", "txbxContent", "drawing", "object", "footnoteReference",
               "endnoteReference", "ins", "del", "moveFrom", "moveTo", "sdt",
               "fldChar", "fldSimple", "numPr", "pict", "sym", "vanish",
               "headerReference", "footerReference", "altChunk", "oMath", "ruby"}
    if any(e.tag.split("}")[-1] in special for e in body.iter()):
        raise ValueError("Word 含注释、表格或复杂结构，请逐块核对转录并记录依据")
    blocks = []
    for p in doc.paragraphs:
        if "".join(e.text or "" for e in p._p.iter(qn("w:t"))) != p.text.replace("\n", "").replace("\t", ""):
            raise ValueError("Word 段落无法完整提取，请核对转录")
        if not p.text.strip():
            continue
        style = p.style.name.lower() if p.style else ""
        kind = next((kind for prefix, kind in (
            ("title", "title"), ("heading", "heading"), ("toc ", "toc"),
            ("list", "list"), ("quote", "quote"), ("footnote", "note"))
                     if style.startswith(prefix)), "paragraph")
        if kind == "list":
            raise ValueError("请核对列表编号并逐块转录")
        blocks.append((kind, p.text))
    return blocks


def index(original):
    return [dict(id=f"P{i:03}", kind=kind, zh=zh)
            for i, (kind, zh) in enumerate(extract(original), 1)]


def validate_index(blocks):
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("缺少定版中文段落")
    ids = [b["id"] for b in blocks]
    ordered([f"P{i:03}" for i in range(1, len(ids) + 1)], ids, "原文编号")
    by_id = {b["id"]: b for b in blocks}
    for b in blocks:
        code = b["id"]
        keys = {"id", "kind", "zh"}
        if b["kind"] == "toc":
            keys.add("ref")
            heading = by_id.get(b.get("ref"), {})
            if heading.get("kind") != "heading" or heading["zh"] != b["zh"]:
                raise ValueError(f"{code} 目录须同正文标题逐字对应，请核对 ref")
        if set(b) != keys or b["kind"] not in STYLES or not present(b["zh"]):
            raise ValueError(f"{code} 请核查原文、类型和字段")


def usable_reply(reply):
    # Reject obvious non-consent even when a record was incorrectly flagged as approved.
    # The operator must still check the exact reply in context before creating a record.
    if not present(reply):
        return False
    words = "".join(c for c in reply.casefold() if c.isalnum())
    return words not in {
        "", "繼續", "继续", "請繼續", "请继续", "continue", "pleasecontinue", "goon",
        "不同意", "拒絕", "拒绝", "no", "non", "不同意變更", "不同意变更",
    }


def freeze(original, blocks, folder, *, transcription=None, profile=None, approval=None):
    validate_index(blocks)
    raw = original.read_bytes()
    if transcription is None:
        for i, (b, item) in enumerate(zip_longest(blocks, extract(original)), 1):
            if not b or not item or b["zh"] != item[1]:
                raise ValueError(f"P{i:03} 原文转录有遗漏、换序或改动")
    elif not present(transcription):
        raise ValueError("请记录转录核对方式和范围")
    snapshot = dict(file="original" + original.suffix, original_sha256=digest(raw),
                    blocks=blocks, transcription=transcription)
    if profile == "c":
        if (not isinstance(approval, dict) or approval.get("profile") != "c"
                or approval.get("original_sha256") != snapshot["original_sha256"]
                or approval.get("job") != str(folder.resolve())
                or approval.get("explicit_consent") is not True
                or not usable_reply(approval.get("user_reply"))
                or not all(present(approval.get(k)) for k in ("time", "reason", "impact"))):
            raise ValueError("改用纯 C 须先取得本篇明确同意并提供与原稿和任务匹配的记录")
        snapshot["approval"] = approval
    elif approval is not None or profile not in (None, "c-omp-deepseek"):
        raise ValueError("流程与例外记录不匹配")
    if profile is not None:
        snapshot["profile"] = profile
    folder.mkdir(parents=True, exist_ok=False)
    (folder / snapshot["file"]).write_bytes(raw)
    write(folder / "source.json", {**snapshot, "source_sha256": digest(snapshot)})
    return digest(snapshot)


def frozen(folder):
    snapshot = read(folder / "source.json")
    source_hash = snapshot.pop("source_sha256")
    if digest(snapshot) != source_hash or digest((folder / snapshot["file"]).read_bytes()) != snapshot["original_sha256"]:
        raise ValueError("定版中文或原件已变更")
    validate_index(snapshot["blocks"])
    return {**snapshot, "source_sha256": source_hash}


def analysis_units(source, notes):
    if source["source_sha256"] != notes["source_sha256"]:
        raise ValueError("语义记录与定版中文不符")
    units = notes["units"]
    if not isinstance(units, list) or not units:
        raise ValueError("缺少中文语义单元")
    grouped = {b["id"]: [] for b in source["blocks"]}
    sequence = []
    for u in units:
        key = u["id"].partition(".")[0]
        if key not in grouped or not all(present(u.get(k)) for k in ("zh", *FIELDS)):
            raise ValueError(f"{u['id']} 语义编号或五项语义核查缺失")
        if "focus" in u:
            validate_focus(u["id"], u["focus"])
        grouped[key].append(u["zh"])
        sequence.append(u["id"])
    ordered([f"{k}.{n}" for k, texts in grouped.items() for n in range(1, len(texts)+1)],
            sequence, "语义单元")
    sentences = notes.get("sentences", {})
    if not isinstance(sentences, dict) or sentences.keys() - grouped.keys():
        raise ValueError("人工分句须按原段编号提供")
    for b in source["blocks"]:
        if "".join(grouped[b["id"]]) != b["zh"]:
            raise ValueError(f"{b['id']} 语义单元未完整还原原文")
        if b["id"] in sentences:
            parts = sentences[b["id"]]
            if not isinstance(parts, list) or not all(map(present, parts)) or "".join(parts) != b["zh"]:
                raise ValueError(f"{b['id']} 人工分句未完整还原原文")
    return grouped


def align(source, notes, translation):
    """A group can cover adjacent units or contain several French sentences."""
    units = analysis_units(source, notes)
    if translation["analysis_sha256"] != digest(notes):
        raise ValueError("译文所据中文分析版本有误")
    blocks = source["blocks"]
    groups = translation["groups"]
    expected = [u["id"] for u in notes["units"]]
    actual = []
    texts = {k: [] for k in units}
    for g in groups:
        if set(g) != {"ids", "fr"} or not isinstance(g["ids"], list) or not g["ids"]:
            raise ValueError("每组需要语义编号列表和法语译文")
        keys = {x.partition(".")[0] for x in g["ids"]}
        if len(keys) != 1 or not keys.issubset(units):
            raise ValueError(f"{g['ids']} 合句应在同一段内")
        actual.extend(g["ids"])
        if not present(g["fr"]) or HAN.search(g["fr"]) or "\r" in g["fr"]:
            raise ValueError(f"{g['ids']} 缺少法文、夹有汉字或回车")
        texts[keys.pop()].append(g["fr"].strip())
    ordered(expected, actual, "译文对齐")
    fr = {k: " ".join(parts) for k, parts in texts.items()}
    for b in blocks:
        if b["kind"] == "toc" and fr[b["id"]] != fr[b["ref"]]:
            raise ValueError(f"{b['id']} 与 {b['ref']} 的法语标题不一致")
    rows = [{**b, "units": units[b["id"]], "fr": fr[b["id"]]} for b in blocks]
    by_id = {row["id"]: row for row in rows}
    for u in notes["units"]:
        if "focus" in u:
            row = by_id[u["id"].partition(".")[0]]
            row.setdefault("focus", {})[u["id"]] = u["focus"]
    for row in rows:
        if row["id"] in notes.get("sentences", {}):
            row["sentences"] = notes["sentences"][row["id"]]
    return rows

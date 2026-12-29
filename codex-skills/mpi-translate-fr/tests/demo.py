"""Reproducible offline exercise. Everything, including every response, is synthetic."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from feedback_fr import feedback
from review_fr import ROLES, EARLY, audit, bind, packet, record, version_data, with_back
from scoring import score
from source_fr import digest, freeze, index, read, write
from word_fr import export_docs, verify_docs

# Each tuple contains the display kind, exact Chinese fragments, French, and a mock back translation.
SAMPLE = [
    ("title", ["窗边听雨"], "Écouter la pluie à la fenêtre", "在窗前听雨"),
    ("toc", ["一　静听"], "1. Écouter en silence", "一　静静地听"),
    ("toc", ["二　记录"], "2. Prendre des notes", "二　做笔记"),
    ("heading", ["一　静听"], "1. Écouter en silence", "一　静静地听"),
    ("paragraph", ["如果还在下雨，", "先别急着出门。"], "S’il pleut encore, ne vous pressez pas de sortir.",
     "如果仍在下雨，就别急着出去。"),
    ("paragraph", ["雨点落在玻璃上。", "屋里很安静。"],
     "Les gouttes de pluie frappent la vitre et la pièce est très calme.", "雨滴敲着窗玻璃，屋里很静。"),
    ("quote", ["“你听到了什么？”"], "« Qu’entendez-vous ? »", "“您听见了什么？”"),
    ("heading", ["二　记录"], "2. Prendre des notes", "二　做笔记"),
    ("list", ["1. 写下一个声音，再读一遍。[1]"],
     "1. Notez un son. Relisez ce que vous avez écrit. [1]", "1. 记下一种声音。再读读写下的内容。[1]"),
    ("note", ["[1] 一个词就够了。"], "[1] Un mot suffit.", "[1] 一个词就可以。"),
]


def setup(root):
    original = root / "窗边听雨.txt"
    original.write_text("\n".join("".join(row[1]) for row in SAMPLE) + "\n", encoding="utf-8")
    blocks = index(original)
    units, groups = [], []
    for b, (kind, fragments, fr, _) in zip(blocks, SAMPLE, strict=True):
        b["kind"] = kind
        if kind == "toc":
            b["ref"] = {"P002": "P004", "P003": "P008"}[b["id"]]
        ids = []
        for n, fragment in enumerate(fragments, 1):
            key = f"{b['id']}.{n}"
            ids.append(key)
            units.append(dict(id=key, zh=fragment, subject={
                "P005.1": "天气", "P006.1": "雨点", "P006.2": "屋里", "P010.1": "一个词"
            }.get(key, "读者" if kind in ("list", "quote", "paragraph") else "题名"),
                negation="别，否定着急" if key == "P005.2" else "无",
                degree={"P006.2": "很", "P010.1": "一个即可"}.get(key, "无"),
                condition="仍在下雨" if b["id"] == "P005" else "无",
                logic={"P005": "假设与建议", "P006": "并列", "P009": "先写再读"}.get(b["id"], "无")))
        groups.append({"ids": ids, "fr": fr})
    job = root / "work"
    notes = {"source_sha256": freeze(original, blocks, job), "units": units}
    write(root / "blocks.json", blocks)
    write(job / "analysis.json", notes)
    write(job / "basis.json", {"terms": [], "audience": "普通成人读者",
        "applicability": {"A3": {"ids": [], "reason": "模拟样例无专题术语"}}})
    translation = {"analysis_sha256": digest(notes), "groups": groups}
    write(root / "translation.json", translation)
    bind(job, "v1", translation)
    return job


def simulate(job, role, response, *, session=None, version="v1"):
    d = job / "records" / role
    v = None if role in EARLY else version
    packet(job, role, d, v)
    write(d / "response.json", response)
    record(job, d, {"mode": "simulation", "provider": "local-fixture", "model": "none",
                    "session": session or f"mock-{role}", "effort": "none", "settings": {}}, v)
    return d


def assess(job):
    state = version_data(job, "v1")
    scope = state["scope"]
    data = {"rows": state["rows"], "applicability": read(job / "basis.json")["applicability"],
            "scope_sha256": scope["scope_sha256"], "target_sha256": scope["target_sha256"],
            "coverage": scope["paragraphs"], "materials_complete": True, "accuracy_assessable": True}
    remark = {"root": "F1", "unit": "P006.1", "item": "R3", "severity": "P", "level": 3,
              "fr_quote": "frappent", "reason": "另一个动词轻重不同，仅属偏好",
              "suggestion": "保留", "required": False}
    before = {**data, "issues": [remark], "raw_scores": {"R3": 8, "T": 98}}
    simulate(job, "bilingual", {"issues": [remark], "raw_scores": before["raw_scores"],
                                "coverage": scope["paragraphs"]})
    first = score(before)
    write(job / "v1/initial-input.json", before)
    write(job / "v1/initial.json", first)
    simulate(job, "recheck", {"issues": [], "coverage": scope["paragraphs"]})
    after = {**data, "issues": [], "previous": first}
    result = score(after)
    write(job / "v1/review-input.json", after)
    write(job / "v1/review.json", result)
    return result


def exercise(directory):
    directory.mkdir(parents=True, exist_ok=False)
    job = setup(directory)
    simulate(job, "source", read(job / "analysis.json")["units"])
    simulate(job, "source_check", {"simulation": "编号与语义字段完整"})
    for role in ("draft", "polish"):
        simulate(job, role, read(directory / "translation.json")["groups"])
    back = simulate(job, "back", [row[3] for row in SAMPLE])
    result = assess(job)
    for role in ("general", "informed"):
        simulate(job, role, {"understanding": "On écoute la pluie avant de noter un son.",
                             "observations": [{"position": 1, "excerpt": "Écouter la pluie",
                                               "comment": "Le titre annonce une écoute.",
                                               "risk": "réussite"}]})
    comparison = dict(target_sha256=result["target_sha256"],
                      back_sha256=read(back / "receipt.json")["response_sha256"],
                      coverage=result["coverage"], blockers=[], delta=[
                          dict(id="P006", unit="P006.1", fr_quote="frappent", back="敲着",
                               why="回译的敲击感来自法语动词，核查力度")])
    dirs = [job / "records" / k for k in ("recheck", "back", "general", "informed")]
    pending = feedback(job, "v1", dirs, comparison)
    decisions = dict(binding_sha256=pending["binding_sha256"],
                     reader_review={"general": "题名与练习动作相合", "informed": "先听后记的次序正确"},
                     decisions=[dict(refs=["delta.1"], unit="P006.1", fr_quote="frappent",
                                     meaning="雨点落在玻璃上", reading="听到雨滴打在窗上的声音",
                                     action="保留", reason="听雨语境允许此动词，未增加雨势大小")])
    write(directory / "comparison.json", comparison)
    write(directory / "decisions.json", decisions)
    write(directory / "feedback.json", feedback(job, "v1", dirs, comparison, decisions))
    records = audit(job, [job / "records" / role for role in ROLES], "v1", require_all=True)
    write(directory / "模拟角色记录.json", records)
    rows, target, sample = with_back(job, "v1", back)
    folder = directory / "交付样例"
    export_docs(folder, rows, target, sample=sample)
    verify_docs(folder, rows, target, sample=sample)
    source = read(job / "source.json")
    report = f"""# 《窗边听雨》审校报告样例

**仅为离线模拟。** 原文、初译、回译、审校和阅读记录均为测试数据。未调用模型，未由真人试读或审定。不可作为文章试译、模型选型或正式交稿的依据。

| 项目 | 记录 |
| --- | --- |
| 原件 SHA-256 | {source['original_sha256']} |
| 定版中文及结构 SHA-256 | {source['source_sha256']} |
| 三稿对应的法语正文 SHA-256 | {target} |
| 回译输入 | 同一法语版本，逐段对应 P001 至 P010 |
| 覆盖 | {len(rows)} 个显示块，{sum(len(r["units"]) for r in rows)} 个中文语义单元，含目录、标题、引文、列表与注释 |
| 术语 | 本例无专题术语，A3 记 N/A。V3 分类另行验证 |

## 如何核对

- P002、P003 与正文 P004、P008 逐字对应。P005 的假设和否定都保留在回译里。
- P006 两句合译，回译的“敲着”比“落在”更具体。模拟意见将动词选择列为偏好，保留原译。P009 一句拆译为两句，先写再读的顺序未变。
- 模拟初评把 R3 偏好扣去 2 分，原分 98。按 V2 复算为 {result['previous']['T']}。模拟复核准确性 {result['A']}/50、可读性 {result['R']}/50、总分 {result['T']}/100。法文未改动。详见 work/v1 下的原始输入及复算记录。
- 两类法语阅读仅测材料隔离，阅读分数留空。历史分歧用独立测试数据，不计入此样例。

## 尚未完成

本例没有真实独立译审、法义判断、真人反馈和具名签核。实际项目须逐条列出术语裁定、回译疑点、修订依据、未决事项及相应的复核结果。
"""
    (folder / "审校报告.md").write_text(report, encoding="utf-8")
    print(f"模拟导出及回读完成，法语正文 SHA-256 {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="离线生成模拟验收资料和三份 Word 样例")
    parser.add_argument("output", type=Path, help="一个尚不存在的目录")
    exercise(parser.parse_args().output)

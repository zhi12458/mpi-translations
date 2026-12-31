"""Run one approved phase at a time. Inputs and closed role results stay in the task folder."""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import scoring
from isolated import isolated
from note_check import check_notes
from official import encode, load, save, sha
from semantics import SAFE, close_review, ready, segment
from stages import (
    changed_window,
    checked_target,
    glossary,
    post,
    post_prompt,
    recall_questions,
    selection,
    topic,
    validate_review,
    visible,
)


def validator(root, stage):
    tool = (
        Path.home()
        / ".codex/skills/mpi-strategy-t1-codex/scripts/validate_semantic_segmentation.py"
    )
    report = subprocess.run(
        [sys.executable, str(tool), str(root / "semantic"), "--stage", stage],
        text=True,
        stdout=subprocess.PIPE,
        check=False,
    )
    save(root / "semantic" / ("validation-" + stage + ".json"), json.loads(report.stdout))
    if report.returncode != 0:
        raise ValueError(report.stdout)
    return json.loads(report.stdout)


def draft(root, model, effort, genre, audience, attempt="draft"):
    src, analysis, decisions = ready(root)
    validator(root, "review")
    overview = load(root / "work/approved.json")
    en = load(root / "work/english.json")
    en_by_id = {r["id"]: r["en"] for r in en}
    data = []
    for raw, a, s, r in zip(selection(root), analysis, overview, src, strict=True):
        if raw["id"] != s["id"] or s["zh"] != r["zh"] or s["split"].replace("｜", "") != s["zh"]:
            raise ValueError("Unbound segmentation")
        data.append(
            {
                **raw,
                "role": r["role"],
                "analysis": a,
                "decision": decisions.get(raw["id"]),
                "segmentation": s["split"],
                "en_note": s["en_note"],
                "english_reference": [en_by_id[i] for i in s["english"]],
            }
        )
    prompt = (
        SAFE
        + """你是精通现代日本佛教表达的专业出版译者。把输入的全部中文原段直接译为自然、简洁、真切、有温度的现代日语，保留说话人的口吻、教学次第、语气强度、提问、譬喻、专名、经论引文和每个命题的范围、因果、否定与程度。原文 zh 唯一决定原意；配合分析、核准解释和中文语义拆分理解，切勿把辅助说明、分界符、英文专有的删节或增补带到成稿。原文有歧义时不得擅改。中文标题中不要把修饰语当中心词。各级标题准确又地道，保持并列区别。正文以现代です・ます体为主，庄重但不刻板，独白、引文、偈颂和愿文按功能处理，注意引语与日文标点。长句可在段内断句，避免中文句法、名词堆叠与泛化。不得漏译标题、数字、例证或改变段落顺序。段内原有换行按实际语义保留。审定术语须按同一义项统一，辨别复合词、普通词和语境；不机械替换、不随意改成近义词。首次出现的内部修学阶段名要自然体现修学语境，不擅加解释。日文正文不要自行加注音或译注。请在 ruby_terms 中按全文顺序提名适合普通读者首次注音的生僻佛教词，仅可列术语表中译名的原样全词、须在日文中出现，不列普通熟词，程序将读取审定读音。返回 {"rows":[{"id":"原ID","ja":"该段完整日语"}],"ruby_terms":["日文词形"],"notes":[{"id":"原ID","note":"确需人工审定的义项、引文、术语或解释问题，用中文简述"}]}。请先自行逐段检查再输出全部段落。\n"""
    )
    prompt += encode(
        {"genre": genre, "audience": audience, "approved_terms": glossary(root), "rows": data}
    ).decode()
    return isolated(root / "codex" / attempt, "Japanese draft", prompt, model, effort)


def assemble(root, output, bases=None):
    src = [r for r in load(root / "inputs/source.json") if r["zh"].strip()]
    raw = selection(root)
    if [x["id"] for x in output["rows"]] != [x["id"] for x in raw]:
        raise ValueError("Translation coverage")
    reading = {}
    for term in glossary(root):
        names, sounds = term["ja"].splitlines(), term["reading"].splitlines()
        if len(names) != len(sounds):
            continue  # Never infer a pairing from an incomplete alternatives list.
        for k, v in zip(names, sounds, strict=True):
            if k.strip() and v.strip():
                reading.setdefault(k.strip(), set()).add(v.strip())
    pending = list(dict.fromkeys(output["ruby_terms"] if bases is None else bases))
    # A short title embedded in an approved full title is not its own occurrence.
    # Leave it pending for a later standalone mention, even if the full form
    # has already been annotated in an earlier paragraph.
    compounds = {
        base: [term for term in reading if base != term and base in term] for base in pending
    }
    rows = []
    for s, r, t in zip(src, raw, output["rows"], strict=True):
        ja = t["ja"].strip()
        row = {**s, **r, "ja": ja, "ruby": []}
        for base in pending[:]:
            pos = ja.find(base)
            if pos < 0 or any(
                ja.startswith(term, pos - offset)
                for term in compounds[base]
                for offset in range(min(pos, len(term) - len(base)) + 1)
                if term.startswith(base, offset)
            ):
                continue
            if len(reading.get(base, ())) != 1:
                raise ValueError("Reading must be resolved: " + base)
            row["ruby"].append({"base": base, "reading": next(iter(reading[base]))})
            pending.remove(base)
        visible(row)
        rows.append(row)
    if pending:
        raise ValueError(
            "No independent first match for ruby. Check the full term: " + repr(pending)
        )
    checked_target(root, rows)
    return rows


def local_review(root, folder, role, rows, model, effort, old=None):
    selected = changed_window(rows, old) if role == "back" else rows
    if not selected:
        raise ValueError("No changed segments")
    mapping = {item["id"]: r["id"] for item, r in zip(topic(selected, role), selected)}
    archive = folder / "recall.json"
    question_file = archive if role == "dharma" and archive.exists() else None
    prompt = post_prompt(root, role, selected, question_file=question_file)
    result = isolated(folder / ("gpt-" + role), role, prompt, model, effort)
    validate_review(result, role, list(mapping))
    save(
        folder / ("gpt-" + role + ".json"),
        {"role": role, "mapping": mapping, "target_sha256": sha(encode(rows)), "result": result},
    )


def check_rubric(root):
    manifest = load(root / "inputs/manifest.json")
    if manifest["rules"]["sha256"] != scoring.MANUAL_SHA256:
        raise ValueError("Check the rubric against the selected manual before scoring")
    if sha((root / "inputs/rules.json").read_bytes()) != manifest["artifacts"]["rules.json"]:
        raise ValueError("The extracted rules changed after preparation")


def score_rows(root, rows):
    check_rubric(root)
    seg = {s["id"]: s["split"] for s in load(root / "work/approved.json")}
    return [dict(r, units=seg[r["id"]].split("｜")) for r in rows]


def score_evidence(folder, score):
    """Bind the score to the reviewed edition and its local decisions, including their absence."""
    files = [
        folder / name
        for name in (
            "target.json",
            "decisions.json",
            "differences.json",
            "ds-check.json",
            "ds-back.json",
            "gpt-back.json",
            "gpt-score/output.json",
            "gpt-compare/output.json",
        )
    ]
    if score["previous_version"]:
        prior = folder.parent / score["previous_version"]
        files.extend(prior / name for name in ("score.json", "target.json", "differences.json"))
    # Keep the pre-note digest unchanged for editions without this record.
    notes = folder / "translation-notes.json"
    if notes.is_file():
        files.append(notes)
    digests = [sha(p.read_bytes()) if p.is_file() else None for p in files]
    result = {k: v for k, v in score.items() if k != "evidence_sha256"}
    return sha(encode([result, digests]))


def checked_score(root, version, rows, *, require_eligible=True):
    check_notes(root, version, rows)
    folder = root / "versions" / version
    score = load(folder / "score.json")
    scope = scoring.make_scope(score_rows(root, rows))
    if (
        not score.get("evidence_sha256")
        or score["evidence_sha256"] != score_evidence(folder, score)
        or any(score[key] != scope[key] for key in ("target_sha256", "scope_sha256"))
    ):
        raise ValueError("Scoring evidence changed; recheck and score again: " + version)
    if require_eligible and (not score["eligible"] or score["blockers"]):
        raise ValueError("Not eligible for blind reading or AI-reviewed delivery")
    return score


def reviewer(root, folder, rows, model, effort, genre, audience):
    scoped = score_rows(root, rows)
    prompt = scoring.review_prompt(
        scoped, genre=genre, audience=audience, terminology=glossary(root)
    )
    return isolated(folder / "gpt-score", "bilingual assessment", prompt, model, effort)


def run_round(
    root,
    version,
    model,
    effort,
    genre,
    audience,
    old_version=None,
    reader=False,
    subset=None,
    retry=False,
):
    check_rubric(root)
    folder = root / "versions" / version
    rows = load(folder / "target.json")
    old = load(root / "versions" / old_version / "target.json") if old_version else None
    if old is not None:
        check_notes(root, old_version, old)
    if reader:
        checked_score(root, version, rows)
        questions = root / "work/recall.json"
        archived = folder / "recall.json"
        recall_questions(root, rows, archived if archived.exists() else questions)
        if questions.exists() and not archived.exists():
            save(archived, load(questions))
        jobs = {
            "general": lambda: post(root, "general", rows, folder / "sakana.json", retry=retry),
            "dharma": lambda: local_review(root, folder, "dharma", rows, model, effort),
        }
    else:
        check_notes(root, version, rows)
        jobs = {
            "back": lambda: post(root, "back", rows, folder / "ds-back.json", old, retry),
            "gpt-back": lambda: local_review(root, folder, "back", rows, model, effort, old),
            "bilingual": lambda: post(
                root, "bilingual", rows, folder / "ds-check.json", retry=retry
            ),
            "score": lambda: reviewer(root, folder, rows, model, effort, genre, audience),
        }
    chosen = list(jobs) if not subset else subset
    with ThreadPoolExecutor(max_workers=len(chosen)) as ex:
        futures = [ex.submit(jobs[name]) for name in chosen]
        for task in futures:
            task.result()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=("split", "close", "draft", "review", "read", "compare"))
    p.add_argument("--model", required=True)
    p.add_argument("--effort", required=True)
    p.add_argument("--genre", default="开示")
    p.add_argument("--audience", default="普通日本读者，兼顾佛法学习者")
    p.add_argument("--english", type=Path)
    p.add_argument("--version", default="v1")
    p.add_argument("--previous")
    p.add_argument("--only", nargs="+")
    p.add_argument("--retry", action="store_true")
    a = p.parse_args()
    root = a.root
    if a.stage == "split":
        segment(root, a.model, a.effort, a.english)
        validator(root, "draft")
    elif a.stage == "close":
        close_review(root)
        validator(root, "review")
    elif a.stage == "draft":
        data = draft(root, a.model, a.effort, a.genre, a.audience)
        rows = assemble(root, data)
        dest = root / "versions" / a.version / "target.json"
        if dest.exists() and load(dest) != rows:
            raise ValueError("Use a new version")
        save(dest, rows)
    elif a.stage == "compare":
        compare(root, a.version, a.model, a.effort, a.previous)
    else:
        run_round(
            root,
            a.version,
            a.model,
            a.effort,
            a.genre,
            a.audience,
            a.previous,
            a.stage == "read",
            a.only,
            a.retry,
        )


def comparison_data(root, version, old_version=None):
    folder = root / "versions" / version
    rows = load(folder / "target.json")
    check_notes(root, version, rows)
    previous = None
    past = {}
    if old_version:
        prev = root / "versions" / old_version
        previous = load(prev / "target.json")
        past = {r["id"]: r for r in load(prev / "differences.json")}
    current = changed_window(rows, previous)
    ids = [x["id"] for x in current]
    pairs = {}
    for name in ("gpt", "ds"):
        wrapper = load(folder / (name + "-back.json"))
        if (
            wrapper["target_sha256"] != sha(encode(rows))
            or list(wrapper["mapping"].values()) != ids
        ):
            raise ValueError("Stale backtranslation")
        validate_review(wrapper["result"], "back", list(wrapper["mapping"]))
        pairs[name] = {wrapper["mapping"][x["id"]]: x for x in wrapper["result"]["rows"]}
    dual = load(folder / "ds-check.json")
    if dual["target_sha256"] != sha(encode(rows)):
        raise ValueError("Stale bilingual review")
    validate_review(dual["result"], "bilingual", [x["id"] for x in rows])
    score = load(folder / "gpt-score/output.json")
    if score["target_sha256"] != scoring.make_scope(score_rows(root, rows))["target_sha256"]:
        raise ValueError("Verify rubric review receipt")
    aligned = []
    for r in rows:
        i = r["id"]
        if i in pairs["gpt"]:
            aligned.append(
                {
                    "id": i,
                    "zh": r["zh"],
                    "ja": visible(r),
                    "gpt": pairs["gpt"][i]["back"],
                    "deepseek": pairs["ds"][i]["back"],
                    "ambiguities": [pairs[k][i].get("ambiguity", "") for k in pairs],
                    "rechecked": version + " 本轮双模型回译",
                }
            )
        else:
            p = past[i]
            if p["zh"] != r["zh"] or p["ja"] != visible(r):
                raise ValueError("Unreviewed changes " + i)
            aligned.append({k: p[k] for k in ("id", "zh", "ja", "gpt", "deepseek", "rechecked")})
    return aligned, dual["result"], score, ids, past


def comparison_input(root, version, old_version=None):
    aligned, review, score, ids, past = comparison_data(root, version, old_version)
    return {
        "rows": aligned,
        "check_ids": ids,
        "terms": glossary(root),
        "bilingual": review["issues"],
        "rubric": score["issues"],
    }, past


def difference_rows(version, data, past, out):
    """Use one alignment for generating the report and checking it against the role outputs."""
    if [x["id"] for x in out["rows"]] != data["check_ids"]:
        raise ValueError("Difference coverage")
    result = {x["id"]: x for x in out["rows"]}
    records = []
    for row in data["rows"]:
        decision = result[row["id"]] if row["id"] in result else past[row["id"]]
        records.append(
            {
                **{k: row[k] for k in ("id", "zh", "ja", "gpt", "deepseek", "rechecked")},
                **{k: decision[k] for k in ("kind", "reason", "action")},
                "version": version,
            }
        )
    return records


def compare(root, version, model, effort, old_version=None):
    folder = root / "versions" / version
    data, past = comparison_input(root, version, old_version)
    prompt = (
        SAFE
        + """你是独立日中双语审校裁决者。请逐段比较中文原文、日文（〔〕为读音）、两份盲回译。回译相同也不代表一定正确。每项回到中日原句直接核对主语、逻辑、范围、条件、否定、程度、法义、术语、引文、数量、意象和语气。区分日文实误、读者可能误解、纯回译偏差、同义差异及待确认问题；勿随意替换审定术语。检查独立审译、审阅意见的证据。请对 check_ids 里各段按顺序给出具体但简练的结果，不写泛评，说明两份回译的有意义差异、原文依据及对日文的结论。其余段只作上下文，不重复输出。另对两份审校意见逐项裁决，包括必须改、保留、待核和依据。输出 {"rows":[{"id":"原编号","kind":"等义或回译偏差或日文歧义或日译偏差或待确认","reason":"中文具体依据","action":"保留/修改/待核及说明，需改时给建议日文"}],"decisions":[{"source":"双语或评分","index":1,"action":"采纳或保留或待核","reason":"依据及建议"}]}。index 从 1 开始。\n"""
    )
    out = isolated(
        folder / "gpt-compare", "adjudication", prompt + encode(data).decode(), model, effort
    )
    save(folder / "differences.json", difference_rows(version, data, past, out))


if __name__ == "__main__":
    main()

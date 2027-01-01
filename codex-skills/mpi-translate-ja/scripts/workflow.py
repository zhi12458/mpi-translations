"""Run one approved phase at a time. Inputs and closed role results stay in the task folder."""

import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

import scoring
from isolated import isolated
from note_check import check_notes
from official import encode, load, save, sha
from semantics import SAFE, close_review, ready, segment
from term_check import title_checks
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
    tool = Path(__file__).resolve().parents[1] / "vendor/validate_semantic_segmentation.py"
    report = subprocess.run(
        [sys.executable, "-X", "utf8", str(tool), str(root / "semantic"), "--stage", stage],
        encoding="utf-8",
        stdout=subprocess.PIPE,
        check=False,
    )
    save(root / "semantic" / ("validation-" + stage + ".json"), json.loads(report.stdout))
    if report.returncode != 0:
        raise ValueError(report.stdout)
    return json.loads(report.stdout)


def genre_focus(genre):
    if "辅材" in genre or "輔材" in genre:
        return "保留第一人称修习、具体动作、问题层级、编号、引用立场与正式题名。"
    if "开示" in genre or "開示" in genre:
        return "依现场口吻写作，保留停顿、亲切感及幽默所指，不替讲者渲染。"
    if "书" in genre or "書" in genre:
        return "核对跨章概念、论证、目录、引文与专名一致性。"
    return "保留佛法概念的区别、论证主体、因果和层次，勿擅加先后次第。"


def relation_hints(units, approved):
    """Use only unaltered source spans. Do not transfer roles across a changed boundary."""
    by_span = {}
    start = 0
    for u in units:
        text = u["text"]
        by_span[start, text] = (u["logic_relation"], u["semantic_roles"]["proposition"])
        start += len(text)
    start = 0
    result = {}
    for i, text in enumerate(approved.split("｜"), 1):
        if (start, text) in by_span:
            result[str(i)] = by_span[start, text]
        start += len(text)
    return result


def draft(root, model, effort, genre, audience):
    src, analysis, decisions = ready(root)
    validator(root, "review")
    overview = load(root / "work/approved.json")
    # Roles are translation hints, never sent to the independent reviewers.
    segments = (root / "semantic/chinese-semantic-segmentation.jsonl").read_text(encoding="utf-8").splitlines()
    hints = {r["origin"]: r["meaning_units"] for r in map(json.loads, segments)}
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
                "relations": relation_hints(hints[raw["id"]], s["split"]),
                "en_note": s["en_note"],
                "english_reference": [en_by_id[i] for i in s["english"]],
            }
        )
    emphasis = genre_focus(genre)
    prompt = (
        SAFE + "你是现代日语佛教出版译者。直接从各段 zh 写出日本读者自然听懂、读懂的日语。"
        + emphasis
        + """中文原文决定原意。分析、已核解释、分界和参考英文只帮助理解核对。按日语自然成句，可在段内分合，保留有意义的换行。不得移入解释或英文独有的增删。正文用庄重自然的です・ます体，引语、偈颂、愿文依原功能。平实处不添感叹，保留设问、譬喻、数字、例证、否定、程度和留白。
relations 按分界从1编号。逐项对回 protect 和 constraint，以原句为准。先还原省略主语、谓语和对象，再由日文助词逆查两层主语，勿把对象的施事写成主句主语。主语未定时保留原文留白。长段按相邻命题组构句，核实日语每个谓语由谁做、谁受影响，谁缺少什么，共用条件管到哪里，例证服从哪个总论。逐项检查新增指代、目的、因果、程度或次序是否有原文根据。并列不可无据变目的。最后连读成自然日语，语境清楚可省略。术语按同一义项采用审定译名，区分同形普通词。标题核对中心词、修饰范围和并列区别。title_checks 仅整题命中可作整题依据。重要专名缺证据列入 notes。
按原序完整输出所有段落，不写注音或译注。ruby_terms 按首现顺序仅提名正文中生僻佛教词，须与 approved_terms 的 ja 整词和唯一非空读音对应。返回 {"rows":[{"id":"原ID","ja":"该段完整日语"}],"ruby_terms":["日文词形"],"notes":[{"id":"原ID","note":"中文说明确需人工审定处"}]}。\n"""
    )
    prompt += encode(
        {
            "genre": genre,
            "audience": audience,
            "approved_terms": glossary(root),
            "title_checks": title_checks(src, load(root / "inputs/terms.json")),
            "rows": data,
        }
    ).decode()
    if (root / "omp").exists():
        raise ValueError("旧版 OMP 主译记录不可与新版混用，请保留原任务")
    ids = [row["id"] for row in data]
    sessions = set()

    def write_turn(name, request):
        folder = root / "codex" / name
        result = isolated(folder, "Japanese " + name, request, model, effort)
        session = load(folder / "receipt.json")["identity"]
        rows = result["rows"]
        if (not session or session in sessions or [r["id"] for r in rows] != ids
                or not all(isinstance(r.get("ja"), str) and r["ja"].strip() for r in rows)
                or not isinstance(result.get("ruby_terms"), list) or not isinstance(result.get("notes"), list)):
            raise ValueError("Codex 会话重复、译稿缺段、乱序或格式错误")
        sessions.add(session)
        return result

    initial = write_turn("draft", prompt)
    return write_turn("polish", prompt + "\n请独立对照中文润色以下初译。先核法义、增漏、主体、范围与语气，"
                      "再整篇连读，精简日语、消除翻译腔。保留原意、术语与段号，不增加解说。"
                      "依上文同一 JSON 格式交完整终稿，保留待审问题。\n" + encode(initial).decode())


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
    manual = manifest["rules"]["sha256"]
    if manual not in (scoring.MANUAL_SHA256, scoring.PUBLIC_MANUAL_SHA256):
        raise ValueError("Check the rubric against the selected manual before scoring")
    if sha((root / "inputs/rules.json").read_bytes()) != manifest["artifacts"]["rules.json"]:
        raise ValueError("The extracted rules changed after preparation")
    return manual


def score_rows(root, rows):
    manual = check_rubric(root)
    seg = {s["id"]: s["split"] for s in load(root / "work/approved.json")}
    return [dict(r, manual_sha256=manual, units=seg[r["id"]].split("｜")) for r in rows]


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
    scoped = score_rows(root, rows)
    scope = scoring.make_scope(scoped)
    if (
        score.get("manual_sha256") != scoped[0]["manual_sha256"]
        or not score.get("evidence_sha256")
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


def check_writing(root):
    """Recheck the actual production chain before review and before handoff."""
    ready(root)
    validator(root, "review")
    sessions = set()
    for name in ("draft", "polish"):
        folder = root / "codex" / name
        if not (folder / "receipt.json").is_file():
            raise ValueError(f"缺少独立 {name} 记录，暂停。变更流程须先取得本篇明确同意。")
        record = load(folder / "receipt.json")
        session = record.get("identity")
        if (record.get("role") != "Japanese " + name or record.get("status") != "complete"
                or record.get("provider") != "OpenAI via Codex CLI"
                or not session or session in sessions or record.get("tool_calls") != []
                or not record.get("requested_model") or not record.get("effort")
                or record.get("reported_model") not in (None, record["requested_model"])
                or record.get("prompt_sha256") != sha((folder / "prompt.txt").read_bytes())
                or record.get("output_sha256") != sha((folder / "output.json").read_bytes())):
            raise ValueError(f"初译或润色记录失效或会话重复：{name}")
        sessions.add(session)
    if not (root / "codex/polish/prompt.txt").read_bytes().endswith(
            encode(load(root / "codex/draft/output.json"))):
        raise ValueError("润色输入与初译不符")
    return sessions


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
    check_writing(root)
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


def _review_ids(scope, windows, bilingual, findings):
    """A current finding reopens its paragraph, even outside the backtranslation window."""
    selected = set(windows)
    selected.update(x["id"] for x in bilingual)
    for item in findings:
        unit = item["unit"]
        if item["item"] == "R5":
            selected.update(scope["joins"][unit][::2])
        elif item["item"] == "R6":
            selected.add(unit)
        else:
            selected.add(unit.rsplit(".", 1)[0])
    if not selected <= set(scope["paragraphs"]):
        raise ValueError("Unknown paragraph in current reviews")
    return [i for i in scope["paragraphs"] if i in selected]


def _aligned_units(text, units):
    """Preserve even the line breaks omitted by the Chinese segmentation editor."""
    result = []
    start = 0
    for unit in units:
        pos = start
        for char in unit:
            while pos < len(text) and text[pos] in ("\n", "\t") and text[pos] != char:
                pos += 1
            if pos >= len(text) or text[pos] != char:
                raise ValueError("Unit does not match original Chinese")
            pos += 1
        result.append(text[start:pos])
        start = pos
    if not result or text[start:].strip("\n\t"):
        raise ValueError("Incomplete Chinese alignment")
    result[-1] += text[start:]
    return result


def review_context(aligned, past, bilingual, ids):
    """Attach source checks and prior reasoning only to final adjudication."""
    current = {r["id"]: r["ja"] for r in aligned}
    disputed = []
    for i, issue in enumerate(bilingual, 1):
        q = issue.get("ja", "").strip()
        text = current[issue["id"]]
        if q and q != "漏译" and q not in text and q not in re.sub(r"〔[^〕]*〕", "", text):
            disputed.append(i)
    previous = {
        pid: {"same": past[pid]["ja"] == current[pid], "reason": past[pid]["reason"],
              "action": past[pid]["action"]}
        for pid in ids if pid in past
    }
    return {"prior": previous, "check_quote": disputed}


def edition_edits(old, current, ids):
    """Current text is already in the payload. Give the exact reversible edits by paragraph."""
    before = {r["id"]: r for r in old}
    changes = {}
    for row in current:
        pid = row["id"]
        if pid not in ids:
            continue
        prior = before[pid]
        if prior["zh"] != row["zh"]:
            raise ValueError("Source changed across editions " + pid)
        a, b = prior["ja"], row["ja"]
        spans = []
        if a != b:
            spans = [[i, a[x:y], b[i:j]] for op, x, y, i, j in
                     SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != "equal"]
        if spans or prior.get("ruby", []) != row.get("ruby", []):
            changes[pid] = {"text": spans}
            if prior.get("ruby", []) != row.get("ruby", []):
                changes[pid]["old_ruby"] = prior.get("ruby", [])
    return changes


def comparison_input(root, version, old_version=None):
    aligned, review, score, ids, past = comparison_data(root, version, old_version)
    data = {
        "rows": aligned,
        "check_ids": ids,
        "terms": glossary(root),
        "bilingual": review["issues"],
        "rubric": score["issues"],
    }
    # Historical comparisons used flat Chinese. Reproduce their payload for receipt checks.
    archived = root / "versions" / version / "gpt-compare/prompt.txt"
    if archived.is_file() and archived.read_bytes().endswith(encode(data)):
        return data, past
    rows = score_rows(root, load(root / "versions" / version / "target.json"))
    scope = scoring.make_scope(rows)
    data["check_ids"] = _review_ids(scope, ids, data["bilingual"], data["rubric"])
    data["rows"] = [
        dict(row, zh=_aligned_units(row["zh"], source["units"]))
        for row, source in zip(aligned, rows, strict=True)
    ]
    # Existing reviews used source units but no prior adjudication context.
    if archived.is_file() and archived.read_bytes().endswith(encode(data)):
        return data, past
    data.update(review_context(aligned, past, data["bilingual"], data["check_ids"]))
    if old_version and not (archived.is_file() and archived.read_bytes().endswith(encode(data))):
        old = load(root / "versions" / old_version / "target.json")
        if any(past[r["id"]]["ja"] != visible(r) for r in old):
            raise ValueError("Previous target differs from reviewed edition")
        data["edits"] = edition_edits(old, rows, data["check_ids"])
    return data, past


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
                **{k: row[k] for k in ("id", "ja", "gpt", "deepseek", "rechecked")},
                "zh": "".join(row["zh"]),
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
        + """你是独立日中双语审校裁决者。请逐段比较中文原文、日文（〔〕为读音）、两份盲回译。zh 数组按原文语义单元排列，从1起算。每段先将两份回译分别对原文核查，再看两者共同偏移，最后直接检查日文是否有被回译消除的歧义。长段按定义、对比、并列、条件与后果等命题组逐个核谓语。理由用段号.单元序号分别定位实质风险，不能用范围概括代替局部检查。上下文可消歧，不能替新增的目的或因果找理由。rechecked 仅表示回译来源，旧回译也须按本轮全文发现重新裁决，不推定已通过。每项回到中日原句直接核对主语、逻辑、范围、条件、否定、程度、法义、术语、引文、数量、意象和语气。区分日文实误、读者可能误解、纯回译偏差、同义差异及待确认问题；勿随意替换审定术语。先据原文和本稿判断，再对照 prior 的前次依据。修订稿 edits 只列有变化的段，text 逐项给[本稿正文从0起的字符位置,旧字串,新字串]，不计读音标记，old_ruby 单列旧注音。只在前稿、本稿逐字比对后判定新增，注意删除或标点变化也会形成新组合。区分旧词与改动上下文的新影响，写明具体变更，以「」逐字引用可核对的日文。""" + scoring.LIGHT_RULE + """相同 L 改为必改须指出新证据或旧判遗漏的具体偏差，不能仅以有更顺的表达改判，区分旧句首报、判定变化、未解及改稿引入。check_quote 是双语短引未在指定段原样检出的序号，从1起算，核对是否误引、漏译或仅注音断句不同，勿照单改文。已充分表达的轻微差异优先保留，明确必改及重要待核不可放行。建议改句须验证能解决原问题且不新添限制。区分误译、理解障碍、偏好和证据不足，切勿因罕见异读要求改稿。请对 check_ids 里各段按顺序给出具体但简练的结果，不写泛评，说明两份回译的有意义差异、原文依据及对日文的结论。其余段只作上下文，不重复输出。另对两份审校意见逐项裁决，索引逐一对应，不漏项。同一根因各证据键保留，解释可相互指明。两类 action 一律用「保留：具体依据」「修改：必要改法」「待核：所缺证据」之一。等义、仅偏好或纯回译偏差有据保留，不能因能润色就要求修改。实质疑义未解须待核。建议改法须复查原义、相邻分句与同义用例，勿引入新偏差。输出 {"rows":[{"id":"原编号","kind":"等义或回译偏差或日文歧义或日译偏差或待确认","reason":"中文具体依据","action":"保留/修改/待核及说明，需改时给建议日文"}],"decisions":[{"source":"双语或评分","index":1,"action":"保留或修改或待核及说明","reason":"依据及建议"}]}。index 从 1 开始。\n"""
    )
    out = isolated(
        folder / "gpt-compare", "adjudication", prompt + encode(data).decode(), model, effort
    )
    save(folder / "differences.json", difference_rows(version, data, past, out))


if __name__ == "__main__":
    main()

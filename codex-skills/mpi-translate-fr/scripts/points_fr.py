"""Validate source-bound checks at adjudication, including unchanged paragraphs."""
import re
from source_fr import present


def _term(terms, zh, ref, pid):
    if isinstance(terms, dict):
        item = terms.get("glossary", {}).get(zh, {})
        if "loc" in item and pid not in item["loc"]:
            raise ValueError(f"{pid} 不在该定名的适用位置")
        terms = [{"zh": zh, "fr": item.get("fr"), "ref": item.get("cell")}]
    matches = set()
    for item in terms:
        refs = item.get("ref")
        if item.get("zh") == zh and ref in (refs if isinstance(refs, list) else [refs]):
            matches.add(item.get("fr"))
    if len(matches) != 1 or not present(next(iter(matches))):
        raise ValueError(f"{pid} 定名与出处未唯一匹配，先查词条")
    return matches.pop()


def _contains(text, phrase):
    # Typography alone should not make a fixed name disappear.
    def norm(s):
        return " ".join(s.casefold().replace("’", "'").split())
    return bool(re.search(r"(?<!\w)" + re.escape(norm(phrase)) + r"(?!\w)", norm(text)))


def points(rows, basis):
    """Only the chair sees these checks. The source and basis are bound before translation."""
    specs = basis.get("review_points", {})
    if not isinstance(specs, dict):
        raise ValueError("review_points 应以核对编号为键")
    if specs and not (basis.get("paired_review") or basis.get("split_review")):
        raise ValueError("设置核对项须启用独立双审")
    idx = {r["id"]: r for r in rows}
    order = {key: i for i, key in enumerate(idx)}
    result = {}
    for key, spec in specs.items():
        if not present(key) or not isinstance(spec, dict) or spec.get("id") not in idx:
            raise ValueError(f"{key} 核对段落不明")
        pid, kind = spec["id"], spec.get("kind")
        r = idx[pid]
        item = dict(spec)
        if kind == "parallel":
            parts = spec.get("parts")
            if not isinstance(parts, list) or len(parts) < 2:
                raise ValueError(f"{key} 须分别列明并列项")
            rest = r["zh"]
            for piece in parts:
                if not present(piece) or piece not in rest:
                    raise ValueError(f"{key} 并列项错引、重复占用或顺序错误")
                rest = rest.partition(piece)[2]
        else:
            zh = spec.get("zh")
            if not present(zh) or zh not in r["zh"]:
                raise ValueError(f"{key} 中文错引")
            if kind == "term":
                if not present(spec.get("ref")):
                    raise ValueError(f"{key} 缺定名出处")
                item["full"] = _term(basis["terms"], zh, spec["ref"], pid)
                item["found"] = _contains(r["fr"], item["full"])
            elif kind == "reference":
                prior, anchor = spec.get("prior"), spec.get("anchor")
                if (prior not in idx or order[prior] > order[pid] or not present(anchor)
                        or anchor not in idx[prior]["zh"]
                        or (prior == pid and anchor not in r["zh"][:r["zh"].rfind(zh)])):
                    raise ValueError(f"{key} 回指依据须出自上文")
            else:
                raise ValueError(f"{key} 核对类型未知")
        result[key] = item
    return result


def pending_points(rows, tasks, answers):
    if not isinstance(answers, dict) or tasks.keys() != answers.keys():
        raise ValueError("跨轮核对编号不全或有多余项")
    fr = {r["id"]: r["fr"] for r in rows}
    pending = []
    for key, task in tasks.items():
        a = answers[key]
        if (not isinstance(a, dict) or a.get("action") not in ("保留", "修订", "待核")
                or not present(a.get("reason"))):
            raise ValueError(f"{key} 缺处置或理由")
        text = fr[task["id"]]
        if a["action"] != "保留":
            pending.append("point." + key)
            continue
        if task["kind"] == "term":
            if not task["found"]:
                raise ValueError(f"{key} 缺完整定名，须修订或待核")
        elif task["kind"] == "reference":
            for field, paragraph in (("quote", text), ("prior_quote", fr[task["prior"]])):
                if not present(a.get(field)) or a[field] not in paragraph:
                    raise ValueError(f"{key} 回指法文错引 {field}")
            if not present(a.get("excluded")):
                raise ValueError(f"{key} 缺少应排除的读法")
        else:
            parts = a.get("parts")
            if not isinstance(parts, list) or len(parts) != len(task["parts"]):
                raise ValueError(f"{key} 须逐项复述")
            used = []
            for zh, part in zip(task["parts"], parts, strict=True):
                if (not isinstance(part, dict) or part.get("zh") != zh
                        or not present(part.get("quote")) or not present(part.get("reading"))):
                    raise ValueError(f"{key} 逐项引句或读法不完整")
                quote = part["quote"]
                pos = next((m.span() for m in re.finditer(re.escape(quote), text)
                            if not any(m.start() < j and m.end() > i for i, j in used)), None)
                if not pos:
                    raise ValueError(f"{key} 法文错引或重复占用，须另引本项区别词")
                used.append(pos)
    return pending

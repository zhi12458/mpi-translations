"""Build a local Japanese audit report from selected review records. Never contacts a provider."""

import argparse
import json
import re
from hashlib import sha256
from html import escape
from pathlib import Path

from differences import STYLE, _revision
from reader_outcomes import locate_issue
from scoring import RUBRIC, make_scope


def html(value):
    if value is None or value == "":
        return '<span class="muted">未提供</span>'
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False)
    return escape(str(value))


def compact(rows):
    return sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def table(columns, rows, *, searchable=False):
    attrs = " data-row" if searchable else ""
    body = "".join(
        f"<tr{attrs}>" + "".join(f"<td>{x}</td>" for x in record) + "</tr>" for record in rows
    )
    return (
        '<div class="gridtable"><table><thead><tr>'
        + "".join(f"<th>{x}</th>" for x in columns)
        + "</tr></thead><tbody>"
        + body
        + "</tbody></table></div>"
    )


def facts(pairs):
    return "<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in pairs if v) + "</dl>"


def note(title, content, tone=""):
    return f'<div class="entry {tone}" data-row><h4>{title}</h4>{content}</div>'


def read(path, default, gaps):
    if not path.is_file():
        return default
    try:
        data = json.loads(path.read_bytes())
        if not isinstance(data, type(default)):
            raise TypeError("unexpected data type")
        return data
    except (ValueError, TypeError, OSError):
        gaps.append(f"无法读取 {path.parent.name}/{path.name}")
        return default


def bullets(values):
    return "<ul>" + "".join(f"<li data-row>{v}</li>" for v in values) + "</ul>"


def ruby(row):
    return "　".join(
        html(x.get("base")) + "〔" + html(x.get("reading")) + "〕" for x in row.get("ruby", [])
    )


def restored_zh(approved, structure, gaps):
    layout = {r["id"]: r.get("controls", []) for r in structure}
    result = []
    for r in approved:
        pid, text = r["id"], r["zh"]
        if pid not in layout:
            gaps.append(f"{pid} 缺原文结构记录")
        for ctrl in reversed(layout.get(pid, [])):
            pos = ctrl["at"]
            if not 0 <= pos <= len(r["zh"]):
                gaps.append(f"{pid} 段内换行或制表符位置异常")
                continue
            text = text[:pos] + ("\t" if ctrl["kind"] == "tab" else "\n") + text[pos:]
        result.append((pid, text))
    return result


def issue_location(issue, rows):
    """Keep the original receipt visible if both exact quotations identify another row."""
    tag = issue.get("id") or issue.get("unit")
    if not (issue.get("id") and issue.get("zh") and issue.get("ja")):
        return tag
    excerpt = re.sub(r"〔[^〕]+〕", "", issue["ja"])
    found = [r["id"] for r in rows if issue["zh"] in r["zh"] and excerpt and excerpt in r["ja"]]
    if len(found) == 1 and found[0] != tag:
        return f"{found[0]}（双语引文定位，原回执记作 {tag}）"
    return tag


def codex_receipts(root, editions, gaps, *, reading_blocked=False):
    imports = []
    sessions = [
        ("译前", "中文拆分及英文对照", root / "codex/split"),
        ("初稿", "日文主译", root / "codex/draft"),
    ]
    if (root / "codex/polish").exists():
        sessions.append(("初稿", "日文对照润色", root / "codex/polish"))
    for folder in editions:
        if (folder / "gpt-polish").exists():
            sessions.append((folder.name, "全文日语精修", folder / "gpt-polish"))
        if (folder / "polish.json").is_file():
            review = read(folder / "polish.json", {}, gaps)
            if review.get("source") == "imported":
                imports.append([html(folder.name), html(review.get("declared_session")),
                                html(review.get("prompt_sha256")), html(compact(review.get("result")))])
                gaps.append(f"{folder.name} 全文日语精修为导入结果，另核会话来源和设置")
        for pilot in sorted(folder.glob("pilot-*")):
            if pilot.is_dir():
                sessions.append((folder.name, "节选盲读 " + html(pilot.name), pilot))
        for trial in sorted(folder.glob("control-*")):
            if trial.is_dir():
                sessions.append((folder.name, "同题补测 " + html(trial.name), trial))
        if (folder / "gpt-calibration").exists():
            sessions.append((folder.name, "跨版意见核查", folder / "gpt-calibration"))
        if (folder / "gpt-evidence").exists():
            sessions.append((folder.name, "对照讲者其他原文核查", folder / "gpt-evidence"))
        if (folder / "gpt-masked").exists():
            sessions.append((folder.name, "同段多处遮蔽复核", folder / "gpt-masked"))
        if (folder / "gpt-paired").exists():
            sessions.append((folder.name, "多版隐名对照", folder / "gpt-paired"))
        if (folder / "gpt-choices").exists():
            sessions.append((folder.name, "匿名逐句择优", folder / "gpt-choices"))
        for name, label in [
            ("back", "独立回译"),
            ("score", "中日对照审阅"),
            ("compare", "差异裁决"),
            ("dharma", "佛法学习者盲读"),
        ]:
            path = folder / ("gpt-" + name)
            if name != "dharma" or path.exists() or (folder == editions[-1] and not reading_blocked):
                sessions.append((folder.name, label, path))
    seen, body = set(), []
    for version, label, path in sessions:
        r = read(path / "receipt.json", {}, gaps)
        identity = r.get("identity")
        if r.get("status") == "failed":
            label += "（调用失败，未采用）"
        if not identity or identity in seen or r.get("status") != "complete" or r.get("tool_calls"):
            gaps.append(f"{version} {label} 的会话标识、状态或隔离记录须核实")
        seen.add(identity)
        body.append(
            [
                html(version),
                label,
                html(r.get("requested_model")),
                html(r.get("effort")),
                f"<code>{html(identity)}</code>",
                f"<code>{html(r.get('prompt_sha256'))}</code><br><code>{html(r.get('output_sha256'))}</code>",
            ]
        )
    return (
        "<h3>OpenAI · 独立 Codex 会话</h3>"
        "<p>模型和推理强度按 Codex CLI 启动参数记录。未另行验证服务端权重版本。输入及输出摘要均为 SHA-256。</p>"
        + table(
            ["版本", "职责", "指定模型", "强度", "会话标识", "输入／输出摘要"],
            body,
            searchable=True,
        )
        + ("<h3>导入的日语编辑意见</h3><p>另行保存会话依据。结构核验不证明会话身份，"
           "结果摘要按紧凑 JSON 计算。失败调用不列为有效审阅。</p>"
           + table(["版本", "登记会话", "输入摘要", "结果摘要"], imports) if imports else "")
    )


def receipts(root, gaps, *, reading_blocked=False):
    labels = {
        "analysis": "全文分析",
        "explain": "难点解释",
        "challenge": "解释复核",
        "segment-review": "拆分复核",
        "back": "独立回译",
        "bilingual": "中日审译",
        "general": "普通读者盲读",
    }
    from official import allowance, encode, revision_grants, sha

    auth = read(root / "authorization.json", {}, gaps)
    limits = auth.get("limits", {})
    totals = []
    body = []
    files = sorted((root / "calls").glob("*/receipt.json"))
    for provider, display in (("deepseek", "DeepSeek"), ("sakana", "Sakana Namazu")):
        paths = [p for p in files if p.parent.name.startswith(provider + "-")]
        ceiling = limits.get(provider)
        grant = None
        revisions = {}
        if type(ceiling) is int:
            ceiling, grant = allowance(root, auth, provider)
            revisions = revision_grants(root, auth, provider)
        spent = dict.fromkeys(revisions, 0)
        legacy = 0
        unused = (reading_blocked and provider == "sakana" and not paths
                  and not any((root / "calls").glob("sakana-*")))
        if (not paths and not unused) or type(ceiling) is not int:
            gaps.append(f"{display} 的请求记录或限额须核查")
        complete = 0
        tokens = []
        for p in paths:
            r = read(p, {}, gaps)
            key = r.get("revision_grant_sha256")
            if key is not None:
                if key not in revisions or (r.get("role"), r.get("request_sha256")) not in revisions[key][1]:
                    gaps.append(f"{p.parent.name} 修订授权与请求不符")
                else:
                    spent[key] += 1
            else:
                legacy += 1
                if grant and legacy > limits[provider] and (
                    r.get("extension_sha256") != sha(encode(grant))
                    or grant["requests"].get(r.get("role")) != r.get("request_sha256")
                ):
                    gaps.append(f"{p.parent.name} 追加授权与请求不符")
            status = r.get("status")
            if not r or status not in ("complete", "failed"):
                gaps.append(f"{p.parent.name} 未取得终态")
            complete += status == "complete"
            use = r.get("usage") or {}
            if isinstance(use.get("total_tokens"), int):
                tokens.append(use["total_tokens"])
            status_text = {"complete": "完成", "reserved": "已预留", "failed": "失败"}.get(
                status, "未确认"
            )
            body.append(
                [
                    display,
                    html(r.get("index")),
                    html(labels.get(r.get("role"), r.get("role"))),
                    html(r.get("model") or r.get("requested_model")),
                    html(r.get("effort") or "默认"),
                    status_text,
                    html(use.get("total_tokens")),
                    html(r.get("started")),
                ]
            )
        if not complete and not unused:
            gaps.append(f"{display} 暂无已完成的请求记录")
        if type(ceiling) is int and legacy > ceiling:
            gaps.append(f"{display} 的请求记录或限额须核查")
        if any(spent[k] > limit for k, (limit, _) in revisions.items()):
            gaps.append(f"{display} 的单轮修订请求已超限")
        available = str(ceiling - legacy) if type(ceiling) is int else "未提供"
        if revisions:
            ceiling = "历史 " + str(ceiling) + "，修订 " + " / ".join(str(v[0]) for v in revisions.values())
            available = "修订 " + " / ".join(str(v[0] - spent[k]) for k, v in revisions.items())
        totals.append(
            [
                display,
                str(len(paths)),
                str(complete),
                html(ceiling),
                available,
                (f"{sum(tokens):,}" if tokens else "未提供")
                + ("（部分）" if len(tokens) < len(paths) else ""),
            ]
        )
    return (
        table(["服务", "已计次", "完成", "限额", "剩余", "已报告 tokens"], totals)
        + "<p>已计次包含历史请求。每家服务和各轮授权分别计次，余额不可调剂。失败和重试均计入限额。缺失的用量未按零计算。此处不含 Codex 会话。</p>"
        + table(
            ["服务", "序号", "任务", "模型", "配置", "状态", "tokens", "开始时间（UTC）"],
            body,
            searchable=True,
        )
    )


def recorded_admission(score):
    """Report the pre-reading decision. Later reader issues affect delivery separately."""
    if score.get("eligible") is not True or score.get("blockers"):
        return "未确认"
    return "符合"


def blocked_before_reading(folder, score):
    """Only describe a documented stop with no evidence of a reader attempt."""
    return (score.get("eligible") is False and bool(score.get("blockers"))
            and not any((folder / name).exists() for name in (
                "sakana.json", "gpt-dharma", "gpt-dharma.json", "reader-decisions.json",
                "reader-judgments.json", "reader-outcomes.json")))


def report(root, versions):
    if (
        not versions
        or len(set(versions)) != len(versions)
        or any(v in (".", "..") or not v or Path(v).name != v for v in versions)
    ):
        raise ValueError("按先后顺序列出互不重复的版本目录名")
    gaps = []
    manifest = read(root / "inputs/manifest.json", {}, gaps)
    terms = read(root / "inputs/terms.json", [], gaps)
    structure = read(root / "inputs/structure.json", [], gaps)
    approved = read(root / "work/approved.json", [], gaps)
    conclusion_file = root / "versions" / versions[-1] / "conclusion.json"
    conclusion = read(
        conclusion_file if conclusion_file.exists() else root / "work/conclusion.json", {}, gaps
    )
    editions = [root / "versions" / v for v in versions]
    targets = [read(f / "target.json", [], gaps) for f in editions]
    latest = targets[-1]
    by_id = {r["id"]: r for r in latest if r.get("id")}
    anchor = {p: f"para-{i}" for i, p in enumerate(by_id, 1)}
    position = re.compile(r"(?<![0-9A-Za-z])(?:T\d+R\d+C\d+)?P\d+(?![0-9A-Za-z])")

    def link(pid):
        if pid not in anchor:
            return html(pid)
        return f'<a class="id" href="#{anchor[pid]}">{html(pid)}</a>'

    def locate(value):
        if not isinstance(value, str):
            return html(value)
        return position.sub(lambda m: link(m[0]), html(value))

    if (
        not approved
        or not latest
        or len(by_id) != len(latest)
        or any(not manifest.get(k, {}).get("sha256") for k in ("source", "rules", "glossary"))
    ):
        gaps.append("缺少输入清单、拆分复核记录或完整段号")
    if len(terms) != manifest.get("glossary", {}).get("matched_rows"):
        gaps.append("术语记录和输入清单不一致")
    if restored_zh(approved, structure, gaps) != [(r.get("id"), r.get("zh")) for r in latest]:
        gaps.append("复核中文与末版段落不一致")
    if not all(conclusion.get(k) for k in ("status", "layout")) or not all(
        isinstance(conclusion.get(k), list) for k in ("pending", "comparison")
    ):
        gaps.append("尚未汇齐版本结论、排版验证或比对说明")

    index, sections = [], []

    def add(key, title, body):
        index.append(f'<a href="#{key}">{html(title)}</a>')
        sections.append(f'<section id="{key}"><h2>{html(title)}</h2>{body}</section>')

    pending = conclusion.get("pending") or []
    add(
        "pending",
        "待人工处理",
        bullets([locate(x) for x in pending])
        if pending
        else "<p>暂无逐条列出的人工事项。请结合证据完整性和各版审校意见复核。</p>",
    )
    marks, reports, outstanding, readers = [], [], [], []
    previous = {}
    for n, (f, rows) in enumerate(zip(editions, targets)):
        ver, final = f.name, n == len(editions) - 1

        def get(name, default=None, folder=f):
            return read(folder / name, {} if default is None else default, gaps)

        sc = get("score.json")
        dual = get("ds-check.json")
        ds = dual.get("result", {})
        raw = get("gpt-score/output.json")
        compare = get("gpt-compare/output.json")
        local = get("decisions.json")
        resolutions = dict(local.get("resolutions", {}))
        if local and local.get("target_sha256") != sc.get("target_sha256"):
            gaps.append(f"{ver} 本地裁决版本不一致")
        diffs = get("differences.json", [])
        rowids = [r.get("id") for r in rows]
        digest = compact(rows)
        if rowids != list(by_id) or any(r.get("zh") != by_id[r["id"]].get("zh") for r in rows):
            gaps.append(f"{ver} 段号、顺序或原文不一致")
        if not rows or not all(r.get("ja") for r in rows):
            gaps.append(f"{ver} 日文不全")
        if (
            not sc
            or not raw
            or not compare
            or not ds
            or ds.get("coverage") != rowids
            or not ds.get("summary")
            or not ds.get("titles")
            or dual.get("target_sha256") != digest
        ):
            gaps.append(f"{ver} 中日审译、标题检查、评分或裁决证据不全")
        if [r.get("id") for r in diffs] != rowids or any(
            not all(row.get(k) for k in ("gpt", "deepseek", "reason", "action", "rechecked"))
            for row in diffs
        ):
            gaps.append(f"{ver} 双回译对照不全")
        if rows and all(r.get("id") and r.get("zh") and isinstance(r.get("ja"), str) for r in rows):
            actual = make_scope(rows)["target_sha256"]
            if sc.get("target_sha256") != actual or raw.get("target_sha256") != actual:
                gaps.append(f"{ver} 受审日文或注音版本待核对")
        if (
            set(sc.get("coverage", [])) != set(rowids)
            or any(k not in sc.get("items", {}) for k in RUBRIC)
            or (previous and sc.get("scope_sha256") != previous.get("scope_sha256"))
        ):
            gaps.append(f"{ver} 评分范围或十二项记录不完整")
        previous = sc
        if final and (not sc.get("eligible") or sc.get("blockers")):
            gaps.append(f"{ver} 尚不符合盲读条件")
        obs = "暂定" if sc.get("provisional") else sc.get("grade")
        marks.append(
            [
                html(ver),
                html(sc.get("A")),
                html(sc.get("R")),
                html(sc.get("T")),
                html(obs),
                f"{len(sc.get('coverage', []))} / {len(rows)}",
                recorded_admission(sc),
            ]
        )
        title = f"{html(ver)}　十二项审议记录"
        item_rows = []
        for key, (label, wt) in RUBRIC.items():
            item = sc.get("items", {}).get(key, {})
            band = item.get("band")
            item_rows.append(
                [
                    f"{key} {label}",
                    str(wt),
                    *[html(item.get(k)) for k in "NLMSPU"],
                    f"{band}%" if isinstance(band, int) else html(band),
                    html(item.get("score")) + (" 暂定" if item.get("provisional") else ""),
                    html(item["reason"]) if item.get("reason") else "",
                ]
            )
        initial = sc.get("before_adjudication", {})
        original_score = ""
        if initial:
            original_score = (
                html(initial.get("incomplete"))
                if "incomplete" in initial
                else (
                    ("暂定，" if initial.get("provisional") else "")
                    + f"准确性 {html(initial['A'])}，可读性 {html(initial['R'])}，合计 {html(initial['T'])}。"
                    + "上表列出结合回译及中日对照裁决后的分数。"
                )
            )
        content = [
            f"<h3>{title}</h3>",
            table(
                ["项目", "满分", "N", "L", "M", "S", "P", "U", "档位", "得分", "范围说明"],
                item_rows,
            ),
            facts(
                [
                    ("规则版本", html(sc.get("rule_version"))),
                    ("独立审阅初评", original_score),
                    ("日文记录", f"<code>{html(sc.get('target_sha256'))}</code>"),
                    ("审议范围", f"<code>{html(sc.get('scope_sha256'))}</code>"),
                    (
                        "准入障碍",
                        locate("。".join(sc.get("blockers", []))) if sc.get("blockers") else "",
                    ),
                    (
                        "优点",
                        bullets([locate(s) for s in sc.get("strengths", [])])
                        if sc.get("strengths")
                        else "",
                    ),
                    ("中日审译", locate(ds.get("summary"))),
                    ("标题核对", locate(ds.get("titles"))),
                ]
            ),
        ]
        acts = {(x.get("source"), x.get("index")): x for x in compare.get("decisions", [])}
        for source, data in [("双语", ds), ("评分", raw)]:
            if not isinstance(data.get("issues"), list):
                gaps.append(f"{ver} {source} 原始意见清单缺失")
            findings = data.get("issues", [])
            content.append(f"<h3>{source}意见与处理　{len(findings)} 项</h3>")
            for j, issue in enumerate(findings, 1):
                act = acts.pop((source, j), {})
                resolved = resolutions.pop(f"{source}:{j}", "")
                if not act.get("action") or not act.get("reason"):
                    gaps.append(f"{ver} {source} 第 {j} 条缺少裁决")
                where = issue_location(issue, rows)
                label = " · ".join(
                    html(x)
                    for x in [
                        issue.get("kind"),
                        issue.get("item"),
                        issue.get("severity"),
                        issue.get("root"),
                    ]
                    if x
                )
                content.append(
                    note(
                        f"{source} {j}　{locate(where)}　{label}",
                        facts(
                            [
                                ("原文", html(issue["zh"]) if issue.get("zh") else ""),
                                (
                                    "日文",
                                    html(issue.get("ja") or issue.get("ja_quote") or "无对应译文"),
                                ),
                                ("意见", locate(issue.get("reason"))),
                                ("建议", html(issue.get("fix") or issue.get("suggestion"))),
                                ("初判", html(act.get("action"))),
                                ("初判依据", locate(act.get("reason"))),
                                ("最终依据", locate(resolved) if resolved else ""),
                            ]
                        ),
                    )
                )
        for act in acts.values():
            gaps.append(f"{ver} 存在未对应的裁决")
            content.append(note("待匹配裁决", html(act)))
        if resolutions:
            content.append("<h3>回译差异的最终裁决</h3>")
            by_diff = {r.get("id"): r for r in diffs}
            for key, resolved in resolutions.items():
                initial = by_diff.get(key, {})
                if not initial:
                    gaps.append(f"{ver} {key} 未找到原判断")
                content.append(
                    note(
                        link(key),
                        facts(
                            [
                                ("差异类别", html(initial.get("kind"))),
                                ("初判", html(initial.get("action"))),
                                ("初判依据", locate(initial.get("reason"))),
                                ("最终依据", locate(resolved)),
                            ]
                        ),
                    )
                )
        if local.get("adjudications") or local.get("closed") or local.get("unchanged_evidence"):
            content.append("<h3>审议调整与复核依据</h3>")
            for change in local.get("adjudications", []):
                revised = change.get("replacement") or change.get("addition") or {}
                content.append(
                    note(
                        f"意见 {html(change.get('index', '增补'))}　{locate(revised.get('unit'))}",
                        facts(
                            [
                                (
                                    "定项",
                                    html(revised.get("item"))
                                    + " · "
                                    + html(revised.get("severity")),
                                ),
                                ("处理依据", locate(change.get("reason"))),
                                ("意见", locate(revised.get("reason"))),
                                ("建议", html(revised.get("suggestion"))),
                            ]
                        ),
                    )
                )
            for done in local.get("closed", []):
                content.append(
                    note("已复核　" + html(done.get("root")), locate(done.get("evidence")))
                )
            if local.get("unchanged_evidence"):
                content.append(note("无需改稿的复核依据", locate(local["unchanged_evidence"])))
        for issue in sc.get("issues", []):
            if final and (issue.get("required") or issue.get("severity") == "U"):
                outstanding.append(f"{locate(issue.get('unit'))}　{locate(issue.get('reason'))}")
        if n:
            prior = {r["id"]: r for r in targets[n - 1]}
            reasons = {}
            for change in get("revision-record.json", []):
                reasons.setdefault(change["id"], []).append(locate(change["reason"]))
            revisions = []
            for r in rows:
                a = prior.get(r["id"])
                if a and (a.get("ja"), ruby(a)) != (r.get("ja"), ruby(r)):
                    diff = (
                        _revision(a.get("ja", ""), r.get("ja", ""))
                        if a.get("ja") != r.get("ja")
                        else ""
                    )
                    readings = (
                        facts([("此前注音", ruby(a) or "无"), ("现有注音", ruby(r) or "无")])
                        if ruby(a) != ruby(r)
                        else ""
                    )
                    why = reasons.get(r["id"], [])
                    revisions.append(
                        note(link(r["id"]), diff + readings + (bullets(why) if why else ""))
                    )
            content.append(
                f"<h3>较上一版有变动的段落　{len(revisions)} 段</h3>" + "".join(revisions)
            )
        reports.append((f"score-{n}", f"{ver} 审议与改动", "".join(content)))

        reading_blocked = final and blocked_before_reading(f, sc)
        if reading_blocked:
            readers.append(note(html(ver), "本版未达到盲读条件。两组均未测试，复述和重要阅读意见均无结果。"
                                + bullets([locate(x) for x in sc["blockers"]])))
            continue
        reader_notes = get("reader-decisions.json")
        if ((f / "recall.json").exists() and not final
                and not any((f / name).exists() for name in
                            ("sakana.json", "gpt-dharma.json", "gpt-dharma", "reader-decisions.json"))):
            readers.append(note(html(ver), "已有题单。该中间稿未进行正式读者盲读。"))
        elif (f / "recall.json").exists():
            from stages import check_recall

            try:
                answers = check_recall(root, ver)["rows"]
            except (OSError, ValueError, KeyError, TypeError):
                gaps.append(f"{ver} 复述证据不完整")
            else:
                readers.append(f"<h3>{html(ver)}　开放式复述</h3>")
                for row in answers:
                    readers.append(
                        note(
                            link(row["id"]),
                            facts(
                                [
                                    ("问题", html(row["question"])),
                                    ("普通读者", html(row["sakana"])),
                                    ("佛法学习者", html(row["gpt-dharma"])),
                                ]
                            ),
                        )
                    )

        for key, label in (
            ("sakana", "Sakana Namazu · 普通读者"),
            ("gpt-dharma", "Codex · 佛法学习者"),
        ):
            wrapper = get(key + ".json")
            if not wrapper and not final:
                continue
            feedback = wrapper.get("result", {})
            mapping = wrapper.get("mapping", {})
            findings, actions = feedback.get("issues", []), reader_notes.get(key, [])
            if (
                not wrapper
                or wrapper.get("target_sha256") != digest
                or feedback.get("coverage") != list(mapping)
                or list(mapping.values()) != rowids
                or not feedback.get("summary")
                or not isinstance(feedback.get("issues"), list)
                or len(actions) != len(findings)
                or key not in reader_notes
                or reader_notes.get("target_sha256") != sc.get("target_sha256")
            ):
                gaps.append(f"{ver} {label} 全文反馈或对应裁决不完整")
            readers.append(f"<h3>{html(ver)}　{label}</h3><p>{html(feedback.get('summary'))}</p>")
            for j, issue in enumerate(findings):
                ident = issue.get("id")
                act = actions[j] if j < len(actions) and actions[j].get("id") == ident else {}
                location = mapping.get(ident, ident)
                actual = locate_issue(issue, location, rows)
                decision = {"retain": "保留原译", "revise": "建议修改", "pending": "待核",
                            "defer": "待裁决", "note": "建议加注"}.get(act.get("decision"))
                if not act.get("reason") or not decision:
                    gaps.append(f"{ver} {label} 第 {j + 1} 条 {actual} 缺少处理决定或理由")
                elif final and act.get("decision") != "retain":
                    gaps.append(f"{ver} {label} 第 {j + 1} 条 {actual} {decision}，尚未关闭")
                source_label = link(location)
                if actual != location:
                    source_label = f"{link(actual)}（引文定位，回执原对应 {link(location)}）"
                readers.append(
                    note(
                        f"{source_label}　{html(ident)}　{html(issue.get('severity'))}",
                        facts(
                            [
                                ("日文", html(issue.get("ja"))),
                                ("阅读理解", html(issue.get("understood"))),
                                ("反馈", html(issue.get("reason"))),
                                ("建议", html(issue.get("fix")) if issue.get("fix") else ""),
                                ("处理", html(decision)),
                                ("依据", locate(act.get("reason"))),
                            ]
                        ),
                    )
                )

    if outstanding:
        sections[0] = sections[0].replace(
            "</section>", "<h3>末版未决意见</h3>" + bullets(outstanding) + "</section>"
        )
    add(
        "summary-scores",
        "各版评分",
        table(
            ["版本", "准确性 / 50", "可读性 / 50", "总分 / 100", "等级", "原段覆盖", "盲读前评分准入记录"],
            marks,
        )
        + "<p>末栏保留各版进入盲读前的评分结论。后续读者意见、证据缺项和交付状态请看页首。准入须在复核后同时达到总分 80 和准确性 40，全文已核，资料齐全，必改项和重大疑点已处理。"
        "可读性 35 分及阅读体验 25 分仅供试行。各版 N 为适用单元，L、M、S 分别为轻微、明显和严重偏差，"
        "P 为偏好，U 为待确认。</p>",
    )
    for record in reversed(reports):
        add(*record)
    add(
        "readers",
        "两组日文盲读",
        "<p>下列为分别阅读日文稿的 AI 意见，真人试读和具名审定另行记录。</p>" + "".join(readers),
    )
    term_rows = [
        [
            html(t.get("row")),
            html(t.get("zh")),
            html(t.get("ja")),
            html(t.get("reading")),
            "　".join(link(pid) for pid in t.get("ids", [])),
        ]
        for t in terms
    ]
    annotations = [[link(r["id"]), ruby(r)] for r in latest if r.get("ruby")]
    add(
        "terms",
        "术语与注音",
        f"<p>原文匹配 {len(terms)} 条术语，含重叠词和候选义项。命中位置供核对，"
        "实际使用以语境和末版日文为准。</p>"
        + table(["表行", "中文", "日语候选", "对应读音", "原文位置"], term_rows, searchable=True)
        + f"<h3>末版已标注读音　{sum(len(r.get('ruby', [])) for r in latest)} 处</h3>"
        + table(["原段", "词形与读音"], annotations, searchable=True),
    )
    english = manifest.get("english") or {}
    matches = [
        [link(r["id"]), html("、".join(r.get("english", []))), html(r.get("en_note"))]
        for r in approved
        if r.get("english") or r.get("en_note")
    ]
    add(
        "english",
        "英文参考与旧译比较",
        (
            facts(
                [
                    ("英文参考稿", html(english.get("name"))),
                    ("适用范围", html(english.get("scope"))),
                ]
            )
            if english
            else "<p>本次未指定英文参考稿。</p>"
        )
        + (
            table(["原段", "英文段号", "对应关系及处理"], matches, searchable=True)
            if matches
            else ""
        )
        + "<h3>旧日译对比</h3>"
        + (
            bullets([locate(x) for x in conclusion.get("comparison", [])])
            if conclusion.get("comparison")
            else "<p>未提供旧译比较。</p>"
        ),
    )
    add(
        "quality",
        "交付与局限",
        facts(
            [
                ("版面核查", locate(conclusion.get("layout"))),
                ("范围与局限", locate(conclusion.get("note"))),
            ]
        ),
    )
    api_html = receipts(root, gaps, reading_blocked=reading_blocked)
    add("calls", "接口请求与用量",
        api_html + codex_receipts(root, editions, gaps, reading_blocked=reading_blocked))
    add(
        "sources",
        "输入及版本",
        table(
            ["内容", "文件", "SHA-256"],
            [
                [
                    label,
                    html(manifest[key].get("name")),
                    f"<code>{html(manifest[key].get('sha256'))}</code>",
                ]
                for key, label in (
                    ("source", "中文原稿"),
                    ("rules", "日语组规则"),
                    ("glossary", "术语表"),
                    ("english", "英文参考"),
                )
                if key in manifest
            ],
        )
        + table(
            ["版本", "段数", "本版记录 SHA-256"],
            [
                [html(v), str(len(rows)), f"<code>{compact(rows)}</code>"]
                for v, rows in zip(versions, targets)
            ],
        ),
    )
    add(
        "paragraphs",
        "末版原段索引",
        "".join(
            f'<details class="record" id="{anchor[pid]}" data-row><summary>{html(pid)}　{html(r.get("zh", "")[:35])}</summary>'
            f'<div class="pair original"><div><h4>中文</h4><p>{html(r.get("zh"))}</p></div>'
            f'<div><h4>日文</h4><p lang="ja">{html(r.get("ja"))}</p><small>{ruby(r)}</small></div></div></details>'
            for pid, r in by_id.items()
        ),
    )
    notices = list(dict.fromkeys(gaps))
    status = str(conclusion.get("status", ""))
    complete = (
        not notices
        and not any(marker in status for marker in ("未通过", "未完成", "工作稿", "缺项"))
        and ("AI-reviewed draft" in status or ("AI" in status and "待人工审定" in status))
    )
    label = "AI 审校稿 · 待人工审定" if complete else "工作稿 · 待复核"
    alerts = (
        "<aside><h3>待补充或需核实的记录</h3>" + bullets(map(html, notices)) + "</aside>"
        if notices
        else ""
    )
    return document(
        "".join(index), "".join(sections), alerts, label, versions[-1], len(latest), len(pending)
    )


CSS = """
.layout{grid-template-columns:175px minmax(0,1fr)}
.mast .notice{margin-top:14px;font-size:14px;color:var(--teal);font-weight:600}
main{min-width:0}section,aside{padding:22px 24px;margin:0 0 22px;border:1px solid var(--line);background:white;border-radius:9px;
  scroll-margin-top:88px;overflow-wrap:anywhere}
aside{background:#fff6ec;color:#774315;border-color:#edcfaa}
aside h3{color:inherit;margin-top:0}h2{font-family:var(--serif);font-size:22px;line-height:1.5}
h3{margin:20px 0 10px}h4{font-size:14px}.entry{border-top:1px solid var(--line);padding:12px 0}
.entry dl{padding:6px 0 0}dt{min-width:68px}dd,td{white-space:pre-wrap;overflow-wrap:anywhere}
p{white-space:pre-wrap}li{padding:3px 0}ul{padding-left:21px;margin:6px 0}
.gridtable{overflow:auto;margin:6px 0 12px}
table{width:100%;border-collapse:collapse;font-size:14px;text-align:left;font-variant-numeric:tabular-nums}
th,td{vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line);min-width:40px}
th{background:#edf3ee;font-weight:550;white-space:nowrap;color:var(--teal)}
tr:nth-child(even){background:#fbfcfb}
#terms td:nth-child(5){width:48%}
#sources td:last-child{width:60%}
#calls td:last-child{min-width:135px}
#english td:nth-child(2){min-width:145px}
code{font-size:12px;overflow-wrap:anywhere;word-break:break-all}
.muted{color:var(--muted);font-size:13px}
a.id{text-decoration:underline;font-size:14px;font-weight:600;white-space:nowrap}
summary{cursor:pointer;color:var(--teal);padding:7px 2px}
.record{border-top:1px solid var(--line);scroll-margin-top:90px}
.record[open]{background:#f5f8f6;padding:4px 12px}
.entry .revision{margin-top:6px}
:target{border-color:var(--teal)}
form.ready{align-items:center}output{margin-right:6px}
@media(max-width:860px){.wrap{padding-inline:6px}section,aside{padding:16px}dl{padding:8px 0;gap:5px 10px}
table{font-size:13px}nav{display:flex;gap:5px;position:static;overflow-x:auto}nav a{flex:none}nav strong{display:none}}
@media print{
 .wrap{width:auto}.layout{display:block}nav,form.ready{display:none!important}
 section,aside{border:0;padding:0;margin:0 0 5mm}h2{font-size:14pt;padding-bottom:2mm;border-top:1pt solid var(--teal)}
 h3{font-size:11pt;margin:2mm 0}table,th,td,code,.muted,a.id{font-size:8pt}
 th,td{padding:1.5mm;min-width:0!important}th{white-space:normal}tr{break-inside:avoid}
 .gridtable{overflow:visible}table{table-layout:auto;max-width:100%}
 #calls td:last-child,#english td:nth-child(2){width:18%}
 .entry,.record{break-inside:avoid-page}.revision{display:block!important}
 dl{padding:1mm 0}dt{min-width:0}summary{break-after:avoid}
 .record .pair>div{padding:2mm 0}
 .record .pair p{font-size:9pt}
}
"""


def document(index, content, alerts, label, version, count, pending):
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>日语译稿审校报告 · MPI 中译日</title><style>{STYLE}{CSS}</style></head>
<body><div class="wrap">
<header class="mast"><small>MPI　中译日　／　审议用稿</small>
<h1>日语译稿审校报告</h1>
<p>从待处理事项、审校意见或术语表点击段号，可查看末版中日对照。各版分数保留当时的审议依据。</p>
<p class="notice">{html(label)}　／　{html(version)}　／　{count} 个原段　／　{pending} 条人工事项</p></header>
<form id="controls" class="interactive"><label class="search">
<input id="q" type="search" placeholder="查找段号、术语、审校意见或模型" aria-label="筛选审议记录"></label>
<output id="hits" aria-live="polite"></output>
<button type="button" id="reset">清除筛选</button><button type="button" id="paper" class="print">打印报告</button></form>
<div class="layout"><nav aria-label="报告目录"><strong>报告目录</strong>{index}</nav>
<main>{alerts}{content}</main></div></div><script>{BEHAVIOR}</script></body></html>"""


BEHAVIOR = """
'use strict';
const $ = id => document.getElementById(id);
const rows = [...document.querySelectorAll('[data-row]')];
const normal = text => text.normalize('NFKC').toLowerCase().replace(/\\s+/g,'');
function search() {
  const q = normal($('q').value);
  let found = 0;
  rows.forEach(row => {
    row.hidden = q && !normal(row.textContent).includes(q);
    if(!row.hidden) found++;
  });
  $('hits').textContent = q ? '匹配 ' + found + ' 条明细' : '';
}
function jump() {
  const row = $(location.hash.slice(1));
  if(!row) return;
  if(row.hidden) { $('q').value = ''; search(); }
  if(row.tagName === 'DETAILS') row.open = true;
  row.scrollIntoView({block:'start'});
}
$('controls').classList.add('ready');
$('controls').addEventListener('submit', e=>e.preventDefault());
$('q').addEventListener('input',search);
$('reset').addEventListener('click',()=>{ $('q').value=''; search(); });
$('paper').addEventListener('click',()=>window.print());
let opened;
window.addEventListener('beforeprint',()=>{
  opened = [...document.querySelectorAll('details:not([open])')];
  opened.forEach(d=>d.open=true);
});
window.addEventListener('afterprint',()=>{ (opened || []).forEach(d=>d.open=false); });
window.addEventListener('hashchange',jump);
jump();
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("versions", nargs="+")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.suffix.lower() not in (".html", ".htm"):
        p.error("审校报告须为单独的 HTML 文件")
    result = report(args.root, args.versions)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()

"""Pair independent reviews without voting away a minority objection."""
from points_fr import points, pending_points
from comparison_fr import polish_changes
from review_fr import audit, enhanced, raw_review, version_data
from source_fr import digest, present, read


def _round(job, version):
    state = version_data(job, version)
    dirs = [job / version / role for role in ("bilingual", "recheck", "second")]
    names = ["initial", "left", "right"]
    extra = []
    if enhanced(job):
        names.append("deepseek")
        dirs.append(job / version / "ds_bilingual")
        extra = [job / version / role for role in ("back", "ds_back")]
    receipts = audit(job, dirs + extra, version)
    second = "semantic" if read(job / "basis.json").get("split_review") else "recheck"
    expected = ["bilingual", "recheck", second]
    if extra:
        expected.extend(("ds_bilingual", "back", "ds_back"))
    if [r["role"] for r in receipts] != expected:
        raise ValueError("同版审校、独立复审或盲回译角色不匹配")
    modes = {r["identity"]["mode"] for r in receipts}
    if len(modes) != 1:
        raise ValueError("不能混用模拟与实际审校")
    reports, signals, required = {}, {}, {}
    for name, path in zip(names, dirs, strict=True):
        response = read(path / "response.json")
        report = raw_review(job, version, response)
        reports[name] = report
        required[name] = set()
        for i, issue in enumerate(report["issues"], 1):
            signals[f"{name}.{i}"] = issue
            if issue["required"] or issue["severity"] == "U":
                required[name].add(issue["unit"])
    left, right = required["left"], required["right"]
    return {"version_sha256": state["version_sha256"], "mode": modes.pop(),
            "receipts": receipts, "reports": reports, "signals": signals,
            "both": sorted(left & right), "only_left": sorted(left - right),
            "only_right": sorted(right - left)}


def reconcile(job, version, decisions=None, previous=None):
    if previous is not None and (not present(previous) or previous in (".", "..") or "/" in previous):
        raise ValueError("上轮版本名应为单层目录名")
    current = _round(job, version)
    changed_votes = {}
    previous_hash = None
    if previous:
        prior = _round(job, previous)
        previous_hash = digest(prior)
        sessions = {r["identity"]["session"] for r in prior["receipts"]}
        if prior["mode"] != current["mode"] or any(
                r["identity"]["session"] in sessions for r in current["receipts"]):
            raise ValueError("跨轮须使用独立会话和同类记录")
        old, new = (version_data(job, v) for v in (previous, version))
        if any(old[k] != new[k] for k in ("source_sha256", "basis_sha256")) or (
                old["scope"]["scope_sha256"] != new["scope"]["scope_sha256"]):
            raise ValueError("复审范围或术语依据不一致")
        unchanged = {a["id"] for a, b in zip(old["rows"], new["rows"], strict=True)
                     if a["fr"] == b["fr"]}
        def counts(batch):
            return {u: n for k, n in (("both", 2), ("only_left", 1), ("only_right", 1))
                    for u in batch[k]}
        before, after = counts(prior), counts(current)
        for unit in sorted(before.keys() | after.keys()):
            ids = {p for batch in (prior, current) for key, f in batch["signals"].items()
                   if key.startswith(("left.", "right.")) and f["unit"] == unit for p in f["paragraphs"]}
            votes = [before.get(unit, 0), after.get(unit, 0)]
            if ids <= unchanged and votes[0] != votes[1]:
                changed_votes[unit] = votes
    # Bind actual edits, including ones no reviewer flagged, to the prior text.
    policy = read(job / "basis.json")
    split = policy.get("split_review")
    track_edits = split or policy.get("edit_review")
    tasks = {}
    if policy.get("review_points"):
        rows = version_data(job, version)["rows"]
        tasks = points(rows, policy)
        current["point_tasks"] = tasks
    basis = [current, previous_hash]
    if track_edits:
        if not previous:
            old = version_data(job, "draft")
            new = version_data(job, version)
        basis.append(old["version_sha256"])
    binding = digest(basis)
    signals = current["signals"]
    pending = set(signals)
    if tasks and decisions is None:
        pending.update("point." + key for key in tasks)
    if decisions is not None:
        if decisions.get("binding_sha256") != binding or not isinstance(decisions.get("items"), dict):
            raise ValueError("裁定未绑定本轮原票和对照版本")
        if enhanced(job):
            ids = version_data(job, version)["scope"]["paragraphs"]
            checks = decisions.get("back_checks", {})
            if set(checks) != set(ids) or any(not present(checks[i]) for i in ids):
                raise ValueError("须逐段核实两份回译与原文及法文")
        if tasks:
            pending.update(pending_points(rows, tasks, decisions.get("point_checks")))
        if track_edits:
            if decisions.get("previous") != previous:
                raise ValueError("裁定与上轮版本名不符")
            if policy.get("edit_review") and not isinstance(decisions.get("edits"), list):
                raise ValueError("缺少改动说明 edits，无改动时请明确填空数组")
            edits = decisions.get("edits", [])
            check = polish_changes(old, new, edits)
            if split:
                for edit in (item for row in edits for item in row.get("changes", [row])):
                    if not all(present(edit.get(k)) for k in ("problem", "modality_before", "modality_after")):
                        raise ValueError("改段须说明原句问题及改前改后语气")
                    if (edit["modality_before"] != edit["modality_after"]
                            and not present(edit.get("modality_evidence"))):
                        raise ValueError("改变语气类型须说明中文依据")
            pending.update("edit." + k for k in check["pending"])
        for key, decision in decisions["items"].items():
            if key not in signals or not present(decision.get("reason")):
                raise ValueError("意见编号未知或无裁定理由")
            issue = signals[key]
            action = decision["action"]
            if action not in ("保留", "修订", "待核"):
                raise ValueError("未知裁定")
            if action == "保留":
                if issue["required"] or issue["severity"] == "U":
                    evidence = decision.get("counterevidence")
                    if not present(evidence):
                        raise ValueError("保留受质疑译文须说明反证")
                pending.remove(key)
    return {**current, "binding_sha256": binding, "unchanged_vote_changes": changed_votes,
            "decisions": decisions, "pending": sorted(pending),
            "panel_clear": decisions is not None and not pending and current["mode"] == "observed"}


def check_panel(job, version):
    """Rebuild from sealed receipts before readers see the text."""
    directory = job / version
    decisions = read(directory / "decisions.json")
    result = reconcile(job, version, decisions, decisions.get("previous"))
    if not result["panel_clear"]:
        raise ValueError("两份复审尚未核清或仅为模拟")
    if enhanced(job):
        early = [job / "records" / r for r in ("source", "source_check", "draft", "polish")]
        records = audit(job, early, version)
        if [r["role"] for r in records] != ["source", "source_check", "draft", "polish"]:
            raise ValueError("译前、初译或润色记录不匹配")
        sessions = {r["identity"]["session"] for r in result["receipts"]}
        if any(r["identity"]["mode"] != "observed" or r["identity"]["session"] in sessions for r in records):
            raise ValueError("译审会话重复或仅为模拟")
        result["production"] = records
    return digest(result)

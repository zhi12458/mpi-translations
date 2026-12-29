"""Prepare minimal role inputs. Receipts record provenance, never human approval."""
from __future__ import annotations

from pathlib import Path

from scoring import check_passages, make_scope
from source_fr import align, analysis_units, digest, frozen, present, read, write

READERS = {
    "general": "Adultes francophones sans connaissance préalable du bouddhisme.",
    "informed": "Adultes francophones ayant des connaissances de base en bouddhisme.",
}
EARLY = ("source", "source_check", "draft")
ROLES = (*EARLY, "polish", "bilingual", "recheck", "back", *READERS)
IDENTITY = ("provider", "model", "effort", "session")


def bind(job, version, translation):
    source, notes = frozen(job), read(job / "analysis.json")
    rows = align(source, notes, translation)
    basis = read(job / "basis.json")
    scope = make_scope(rows, applicability=basis.get("applicability"))
    state = {"source_sha256": source["source_sha256"], "basis_sha256": digest(basis),
             "translation": translation, "rows": rows, "scope": scope}
    directory = job / version
    directory.mkdir(exist_ok=False)
    write(directory / "version.json", {**state, "version_sha256": digest(state)})
    return scope["target_sha256"]


def version_data(job, version):
    state = read(job / version / "version.json")
    fingerprint = state.pop("version_sha256")
    source, basis = frozen(job), read(job / "basis.json")
    rows = align(source, read(job / "analysis.json"), state["translation"])
    if (digest(state) != fingerprint or source["source_sha256"] != state["source_sha256"]
            or digest(basis) != state["basis_sha256"] or rows != state["rows"]
            or make_scope(rows, applicability=basis.get("applicability")) != state["scope"]):
        raise ValueError("受审版本或其依据已被替换，请重新定版")
    return {**state, "version_sha256": fingerprint}


def check_reading_gate(report, scope):
    if (digest({k: v for k, v in report.items() if k != "report_sha256"}) != report.get("report_sha256")
            or any(report.get(k) != scope[k] for k in ("scope_sha256", "target_sha256", "rule_version"))
            or report.get("eligible") is not True or report.get("blockers") or not report.get("previous")):
        raise ValueError("缺少本版达标的 V2 复核记录，不得进入纯法语阅读")


def materials(job, role, version=None):
    if role not in ROLES or (role in EARLY) != (version is None):
        raise ValueError("分析和初译不读译稿，其余角色需指定受审版本")
    source = frozen(job)
    binding = {"role": role, "source_sha256": source["source_sha256"]}
    if role in EARLY:
        visible = {"source": source["blocks"]}
        if role != "source":
            analysis = read(job / "analysis.json")
            analysis_units(source, analysis)
            visible["units"] = analysis["units"]
            if role == "source_check" and analysis.get("sentences"):
                visible["sentences"] = analysis["sentences"]
        if role == "draft":
            basis = read(job / "basis.json")
            visible.update(terms=basis["terms"], audience=basis["audience"])
    else:
        state = version_data(job, version)
        rows, scope = state["rows"], state["scope"]
        binding.update(version_sha256=state["version_sha256"], target_sha256=scope["target_sha256"])
        if role == "back" or role in READERS:
            visible = {"texte": [r["fr"] for r in rows]}
            if role in READERS:
                report = read(job / version / "review.json")
                check_reading_gate(report, scope)
                binding["report_sha256"] = report["report_sha256"]
                visible["public"] = READERS[role]
        else:
            basis = read(job / "basis.json")
            visible = {"rows": rows, "terms": basis["terms"], "audience": basis["audience"]}
            if role == "polish":
                visible["analysis"] = read(job / "analysis.json")["units"]
    return visible, {**binding, "input_sha256": digest(visible)}


def packet(job, role, directory, version=None):
    visible, binding = materials(job, role, version)
    directory.mkdir(parents=True, exist_ok=False)
    write(directory / "input.json", visible)
    write(directory / "binding.json", binding)


def _response(job, directory, version):
    binding = read(directory / "binding.json")
    role = binding["role"]
    visible, expected = materials(job, role, version)
    if binding != expected or read(directory / "input.json") != visible:
        raise ValueError(f"{role} 可见材料或受审版本不符")
    output = read(directory / "response.json")
    if not output:
        raise ValueError(f"{role} 缺少返回结果")
    if role in ("bilingual", "recheck"):
        check_passages(visible["rows"], output)
    if role == "back":
        if (not isinstance(output, list) or not all(map(present, output))
                or len(output) != len(visible["texte"])):
            raise ValueError("盲回译与法文段落不一一对应")
    return {**expected, "response_sha256": digest(output)}


def record(job, directory, identity, version=None):
    binding = _response(job, directory, version)
    if (not all(present(identity.get(k)) for k in IDENTITY)
            or not isinstance(identity.get("settings"), dict)
            or identity.get("mode") not in ("simulation", "observed")):
        raise ValueError("缺少实际提供方、模型、推理强度、会话、配置或来源类型")
    receipt = {**binding, "identity": identity}
    write(directory / "receipt.json", {**receipt, "receipt_sha256": digest(receipt)})


def audit(job, directories, version=None, *, require_all=False):
    """Audit every supplied receipt, including earlier roles, without inferring absent ones."""
    sessions = set()
    receipts = []
    for location in directories:
        d = Path(location)
        record = read(d / "receipt.json")
        if record.pop("receipt_sha256") != digest(record):
            raise ValueError(f"{d.name} 记录已改变")
        identity = record["identity"]
        request = _response(job, d, None if record["role"] in EARLY else version)
        if record != {**request, "identity": identity}:
            raise ValueError(f"{d.name} 受审版本、输入或返回记录不匹配")
        if identity["session"] in sessions:
            raise ValueError(f"{d.name} 重用了会话")
        sessions.add(identity["session"])
        receipts.append(record)
    if require_all:
        missing = sorted(set(ROLES) - {r["role"] for r in receipts})
        if missing:
            raise ValueError("缺少角色记录 " + "、".join(missing))
        if len({r["identity"]["mode"] for r in receipts}) != 1:
            raise ValueError("不能混用模拟与实际会话记录")
    return receipts


def with_back(job, version, directory):
    receipt, = audit(job, [directory], version)
    if receipt["role"] != "back":
        raise ValueError("应使用全文盲回译的返回记录")
    rows = version_data(job, version)["rows"]
    result = [{**row, "back": back} for row, back in zip(rows, read(directory / "response.json"), strict=True)]
    return result, receipt["target_sha256"], receipt["identity"]["mode"] == "simulation"

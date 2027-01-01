"""Local bridge for Codex. Translation and independent reviews follow the bundled skills."""

import argparse
import json
import re
import shutil
import subprocess
import sys
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from mpi_refs import pin

from install import (
    BASE,
    BIN,
    HERE,
    ROOT,
    SM,
    T1,
    atomic,
    digest,
    paths,
    ready,
    verify,
)


def save(file, value):
    atomic(file, json.dumps(value, ensure_ascii=False, indent=2).encode())


def classify(f):
    suffix = f.suffix.lower()
    if suffix == ".ppt":
        return "convert-ppt"
    if suffix in {".pptx", ".xmind"}:
        with zipfile.ZipFile(f) as z:
            if suffix == ".pptx" and "ppt/presentation.xml" in z.namelist():
                return "slides"
            if suffix == ".xmind" and set(z.namelist()) & {
                "content.json",
                "content.xml",
            }:
                return "map"
        raise ValueError("文件格式與副檔名不符")
    if suffix == ".docx":
        from docx import Document

        doc = Document(f)
        text = "\n".join(p.text for p in doc.paragraphs)
        if doc.tables or not text.strip():
            return "inspect"
    elif suffix in {".txt", ".dj", ".md"}:
        text = f.read_text(encoding="utf-8-sig")
    else:
        return "inspect"
    cues = re.findall(
        r"(?m)^\s*[#*【\[（(一二三四五六七八九十、.\d\s]*"
        r"(課程輔材|课程辅材|輔助材料|辅助材料|學習要求|学习要求|思惟題|思惟题|思考題|思考题|"
        r"觀察修|观察修|討論題|讨论题|自我檢查|自我检查|觀修題|观修题|分享題|分享题)",
        text,
    )
    if len(set(cues)) >= 2 or (cues and re.search("[？?]", text)):
        return "handout"
    if (
        cues
        or re.search("輔材|辅材|學習單|学习单|研討|研讨", f.stem)
        or text.count("？") >= 2
    ):
        return "inspect"
    return (
        "article"
        if re.search("[\u3400-\u9fff]", text) and re.search("[。！]", text)
        else "inspect"
    )


def scope(project):
    p = project.resolve(strict=True)
    if not p.is_dir() or p == Path.home() or p == Path(p.anchor):
        raise ValueError("請選擇本次翻譯專案資料夾")
    s = p.stat()
    return {
        "directory": str(p),
        "volume": str(s.st_dev),
        "identity": str(s.st_ino),
        "provider": "DeepSeek",
        "scope": "selected-source-translation-structure-v1",
    }


def permit_path(project):
    import hashlib

    return (
        HERE.parent.parent
        / "consent"
        / (hashlib.sha256(str(project.resolve()).encode()).hexdigest() + ".json")
    )


def permitted(project):
    path = permit_path(project)
    if not path.is_file():
        return False
    return json.loads(path.read_bytes()).get("scope") == scope(project)


def inside(path, directory):
    result = path.resolve(strict=True)
    if not result.is_relative_to(directory.resolve()) or not result.is_file():
        raise ValueError("文件超出本次範圍")
    return result


def start(project, source, task=None):
    scope(project)
    src = inside(source, project)
    if src.is_relative_to(project / "MPI-譯稿"):
        raise ValueError("請選擇原稿，避免把工作目錄當原稿")
    parent = project / "MPI-譯稿"
    if parent.is_symlink():
        raise ValueError("輸出目錄不能是連結")
    new = task is None
    if new:
        task = parent / (
            datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        )
    elif task.parent != parent or task.is_symlink() or (task / "source.json").exists():
        raise ValueError("無效的開工目錄")
    flow = None
    if (HERE / "flow.json").exists():
        from mpi_update import resolve
        flow = resolve("en", task, resume=not new)
        if flow["status"] == "legacy":
            raise ValueError("缺少本篇版本記錄")
        if Path(flow["skill"]) != HERE:
            if not new:
                raise ValueError("請使用本篇原版本")
            import subprocess
            result = subprocess.check_output([
                flow["python"], "-E", "-s", "-X", "utf8", "-B",
                Path(flow["skill"]) / "mpi.py", project, "start", src, "--task", task,
            ], cwd=flow["skill"])
            return {**json.loads(result), "workflow": flow}
    route = classify(src)
    for name in ("source", "review", "build", "output"):
        (task / name).mkdir(parents=True, exist_ok=False)
    copy = task / "source" / src.name
    shutil.copyfile(src, copy)
    hashval = digest(copy)
    if digest(src) != hashval:
        raise ValueError("複製期間原稿已更改")
    info = {
        "project": scope(project),
        "route_hint": route,
        "source": copy.name,
        "sha256": hashval,
    }
    save(task / "source.json", info)
    refs = pin("en", task, ROOT / "repos/mpi-translations/references/guide")
    return {**info, "workflow": flow, "task": str(task), "consent": permitted(project), "references": refs}


def checked_task(project, path):
    task = path.resolve(strict=True)
    if task.parent != project / "MPI-譯稿":
        raise ValueError("工作目錄不屬於此專案")
    info = json.loads((task / "source.json").read_bytes())
    if (
        info["project"] != scope(project)
        or digest(inside(task / "source" / info["source"], task)) != info["sha256"]
    ):
        raise ValueError("請重新核對專案和原文")
    if (task / ".mpi-flow-en.json").exists():
        from mpi_update import resolve
        if Path(resolve("en", task, resume=True)["skill"]) != HERE:
            raise ValueError("請以本篇原版本續做")
    return task


def review_list(task):
    path = task / "output/審閱清單.txt"
    if (
        path.is_symlink()
        or not inside(path, task).read_text(encoding="utf-8-sig").strip()
    ):
        raise ValueError("輔材須附審閱清單，沒有待審事項時請明確寫明。")
    return path


def send(project, task, role, prompt):
    if not permitted(project):
        raise PermissionError("尚未獲得本專案的 DeepSeek 授權")
    task = checked_task(project, task)
    if prompt.is_symlink():
        raise ValueError("請提供本次任務的審校檔")
    doc = inside(prompt, task / "review")
    if not doc.is_relative_to(task) or doc.suffix not in (".md", ".txt"):
        raise ValueError("請核對審閱包")
    if not ready():
        raise ValueError("請重新驗證 DeepSeek 安裝")
    sys.path.insert(0, str(BASE / "scripts"))
    from omp_runtime import run_file

    isolate = task / "review" / uuid.uuid4().hex
    isolate.mkdir()
    packet = isolate / "input.txt"
    shutil.copyfile(doc, packet)
    result = run_file(role, packet, isolate / "output.txt", cwd=isolate)
    result["task_source_sha256"] = json.loads((task / "source.json").read_bytes())["sha256"]
    save(isolate / "receipt.json", result)
    return {"review": str(isolate), "receipt_id": result["receipt_id"]}


def check_process(task, kind, hashes):
    """Recheck evidence before handoff. A format-only check is never a release."""
    info = json.loads((task / "source.json").read_bytes())
    hint = info["route_hint"]
    if hint == "convert-ppt":
        hint = "slides"
    if kind != hint and (hint in ("map", "slides") or kind in ("map", "slides")):
        raise ValueError("專項載體和交付流程不符")
    build = task / "build"
    manifest = build / "handoff.json"
    if not manifest.is_file():
        raise ValueError("缺少本版交付證據。暫停交付，變更流程須先取得明確同意。")
    manifest_hash = digest(inside(manifest, task))
    data = json.loads(manifest.read_bytes())
    if (data.get("kind") != kind or data.get("source_sha256") != info["sha256"]
            or data.get("files") != hashes):
        raise ValueError("交付紀錄與本版原稿、流程或輸出檔不符")

    def evidence(key):
        item = data.get(key)
        if not isinstance(item, dict) or not item.get("path"):
            raise ValueError("缺少證據 " + key)
        path = inside(task / item["path"], task)
        if not path.stat().st_size or digest(path) != item.get("sha256"):
            raise ValueError("證據為空或已更改 " + key)
        return path

    # Reuse the route's own validators, including the final manuscript binding.
    target = evidence("target")
    evidence("layout")
    evidence("adjudication")
    post_edit = kind == "article" and (target.parent / "post-edit-baseline.json").is_file()

    def validate(tool, *args):
        result = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", tool, *args],
                                capture_output=True, timeout=120)
        if result.returncode:
            raise ValueError(tool.name + " 未通過，請先查明未完成項目")
        return json.loads(result.stdout)

    if kind == "article":
        folder = target.parent
        if target.name != "target.dj":
            raise ValueError("請提供本次 T1-Codex target.dj")
        scripts = T1 / "scripts"
        if post_edit:
            report = validate(scripts / "validate_post_translation_editing.py", folder)
        else:
            segmented = validate(scripts / "validate_semantic_segmentation.py", folder, "--stage", "review")
            report = validate(scripts / "validate_reader_gate.py", folder)
            if (segmented.get("status") != "PASS" or segmented["source_sha256"] != report["source_sha256"]
                    or any(report["final_reader_actionable_findings"].values())):
                raise ValueError("語義拆分、原文或最終雙讀者查核未通過")
        key = "final_target_sha256" if post_edit else "target_sha256"
        if report.get("status") != "PASS" or report.get(key) != digest(target):
            raise ValueError("本版 T1-Codex 證據未通過")
    else:
        sessions = set()
        paths = set()
        for role in ("general", "dharma"):
            path = evidence(role)
            reader = data[role]
            if (not reader.get("session") or reader["session"] in sessions or path in paths
                    or reader.get("target_sha256") != digest(target)
                    or reader.get("blockers") != 0 or reader.get("unresolved") != 0):
                raise ValueError("兩位最終讀者須獨立且核對本版全文，無未結問題")
            paths.add(path)
            sessions.add(reader["session"])
        if kind == "handout":
            validate(SM / "scripts/reader_gate.py", "check", target, evidence("reader"),
                     evidence("general"), evidence("dharma"))

    if kind == "slides":
        evidence("bilingual")
    elif not post_edit:
        required = ["bilingual_first", "regression"]
        if kind in ("article", "map"):
            required += ["source_analysis", "bilingual_second"]
        seen = set()
        for stage in required:
            receipt = evidence(stage)
            r = json.loads(receipt.read_bytes())
            folder = receipt.parent
            role = "source_analysis" if stage == "source_analysis" else "bilingual_review"
            if (receipt.name != "receipt.json" or folder.parent != task / "review"
                    or not r.get("receipt_id") or r["receipt_id"] in seen
                    or r.get("task_source_sha256") != info["sha256"]
                    or r.get("prompt_path") != str(folder / "input.txt")
                    or r.get("output_path") != str(folder / "output.txt")
                    or r.get("provider") != "deepseek" or r.get("role") != role
                    or r.get("exit_code") != 0 or r.get("usage", {}).get("actual_model_invocations") != 1
                    or r.get("prompt_sha256") != digest(inside(folder / "input.txt", task))
                    or r.get("output_sha256") != digest(inside(folder / "output.txt", task))):
                raise ValueError("獨立審校證據缺失、重複或不符 " + stage)
            seen.add(r["receipt_id"])
    if digest(manifest) != manifest_hash:
        raise ValueError("交付檢查途中紀錄被替換")
    return manifest_hash


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ["status", "revoke", "authorize", "start", "review", "outputs"]:
        cmd = commands.add_parser(name)
        if name == "authorize":
            cmd.add_argument("--explicit-consent", action="store_true", required=True)
        if name == "start":
            cmd.add_argument("source", type=Path)
            cmd.add_argument("--task", type=Path)
        if name in ("review", "outputs"):
            cmd.add_argument("task", type=Path)
        if name == "review":
            cmd.add_argument("role", choices=["source_analysis", "bilingual_review"])
            cmd.add_argument("prompt", type=Path)
        if name == "outputs":
            cmd.add_argument("--format-only", action="store_true", help="只作內部預覽，不得交付")
            cmd.add_argument("kind", choices=["article", "handout", "slides", "map"])
    a = parser.parse_args()
    project = a.project.resolve(strict=True)
    current = scope(project)
    verify()
    if a.action != "start":
        paths()
    if a.action == "authorize":
        save(
            permit_path(project),
            {"scope": current, "authorized_at": datetime.now(UTC).isoformat()},
        )
    if a.action == "revoke":
        permit_path(project).unlink(missing_ok=True)
    if a.action == "start":
        return start(project, a.source, a.task)
    if a.action == "review":
        return send(project, a.task, a.role, a.prompt)
    if a.action == "outputs":
        task = checked_task(project, a.task)
        ext = {"slides": "pptx", "map": "xmind"}.get(a.kind, "docx")
        names = ["英文版"] if a.kind == "map" else ["英文版", "中英對照版"]
        hashes = {}
        for n in names:
            file = inside(task / "output" / (n + "." + ext), task)
            with zipfile.ZipFile(file) as z:
                required = {
                    "pptx": {"ppt/presentation.xml"},
                    "docx": {"word/document.xml"},
                    "xmind": {"content.json", "content.xml"},
                }
                if z.testzip() or not required[ext].intersection(z.namelist()):
                    raise ValueError("成品格式不正確")
            hashes[file.name] = digest(file)
        if len(set(hashes.values())) != len(names):
            raise ValueError("英文稿與對照稿完全相同")
        if a.kind == "handout":
            review = review_list(task)
            hashes[review.name] = digest(review)
        if a.format_only:
            return {"format_check_only": hashes, "status": "內部預覽，不得交付"}
        record = {"files": hashes, "handoff_sha256": check_process(task, a.kind, hashes)}
        save(task / "build/outputs.json", record)
        return {**record, "output": str(task / "output"), "status": "已核對所列證據，仍須完成專項及人工核查"}
    return {
        "consent": permitted(project),
        "scope": current,
        "provider_ready": ready(),
        "locked_repo": str(ROOT / "repos/mpi-translations"),
        "toolkit": str(ROOT / "repos/mpi-translations/toolkit"),
        "article": str(T1),
        "handout": str(SM),
        "bin": str(BIN),
    }


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except Exception as exc:  # noqa: BLE001 - never print vault or provider errors
        print(
            type(exc).__name__,
            str(exc)
            if type(exc) in (PermissionError, ValueError)
            else "請檢查文件、工具及授權狀態。",
            file=sys.stderr,
        )
        sys.exit(1)

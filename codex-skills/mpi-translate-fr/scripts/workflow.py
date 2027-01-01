"""MPI Chinese-to-French tools. Only the confirmed deepseek command sends a packet."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from comparison_fr import calibrate, pairs, polish_changes, polish_diff, reader_panel
from feedback_fr import feedback
from panel_fr import reconcile
from review_fr import EXTRA, ROLES, audit, bind, packet, record, send_deepseek, with_back
from source_fr import analysis_units, digest, freeze, frozen, index, read
from word_fr import export_docs, verify_docs


def main():
    parser = argparse.ArgumentParser(description="中译法本地准备和工作稿核对")
    sub = parser.add_subparsers(dest="command", required=True)
    for command, names in {
        "polish-diff": "draft polished",
        "polish-check": "draft polished notes", "reader-panel": "manifest",
        "pairs": "manifest", "calibrate": "manifest",
        "index": "original", "freeze": "original blocks job", "analysis": "job",
        "bind": "job version translation", "packet": "job role directory",
        "deepseek": "job directory",
        "record": "job directory identity", "audit": "job", "export": "job version back folder",
        "verify": "job version back folder",
        "reconcile": "job version",
        "feedback": "job version recheck back general informed comparison",
    }.items():
        p = sub.add_parser(command)
        for key in names.split():
            if key == "role":
                p.add_argument("role", choices=(*ROLES, *EXTRA, "semantic"))
            else:
                p.add_argument(key, type=str if key == "version" else Path)
        if command == "reconcile":
            p.add_argument("--previous")
        if command in ("feedback", "reconcile"):
            p.add_argument("--decisions", type=Path, help="核对本轮意见的逐项裁定")
        if command == "freeze":
            p.add_argument("--profile", choices=("c-omp-deepseek", "c"), default="c-omp-deepseek")
            p.add_argument("--transcription", help="仅用于已逐块核对的转录，记录依据与范围")
        if command == "deepseek":
            p.add_argument("--confirm-send", action="store_true", required=True)
        if command in ("packet", "record", "audit", "deepseek"):
            p.add_argument("--version", help="绑定在工作目录下的版本目录名")
        if command == "audit":
            p.add_argument("directories", type=Path, nargs="+")
            p.add_argument("--require-all", action="store_true", help="检查本流程所需角色是否齐全")
    a = parser.parse_args()
    if getattr(a, "version", None) is not None and (
            Path(a.version).name != a.version or a.version in ("", ".", "..")):
        parser.error("版本名应为单层目录名")
    if getattr(a, "previous", None) is not None and (Path(a.previous).name != a.previous or a.previous in ("", ".", "..")):
        parser.error("上轮版本名应为单层目录名")
    try:
        match a.command:
            case "polish-diff":
                result = polish_diff(read(a.draft), read(a.polished))
            case "polish-check":
                result = polish_changes(read(a.draft), read(a.polished), read(a.notes))
            case "reader-panel":
                result = reader_panel(read(a.manifest))
            case "reconcile":
                result = reconcile(a.job, a.version, read(a.decisions) if a.decisions else None, a.previous)
            case "pairs":
                result = pairs(read(a.manifest))
            case "calibrate":
                result = calibrate(read(a.manifest))
            case "index":
                result = index(a.original)
            case "freeze":
                result = {"source_sha256": freeze(a.original, read(a.blocks), a.job, transcription=a.transcription, profile=a.profile), "profile": a.profile}
            case "analysis":
                notes = read(a.job / "analysis.json")
                analysis_units(frozen(a.job), notes)
                result = {"analysis_sha256": digest(notes),
                          "focus_units": [u["id"] for u in notes["units"] if "focus" in u]}
            case "bind":
                result = {"target_sha256": bind(a.job, a.version, read(a.translation))}
            case "packet":
                packet(a.job, a.role, a.directory, a.version)
                result = {"visible_only": str(a.directory / "input.json")}
            case "deepseek":
                send_deepseek(a.job, a.directory, a.version, confirmed=a.confirm_send)
                result = {"receipt": str(a.directory / "receipt.json")}
            case "record":
                record(a.job, a.directory, read(a.identity), a.version)
                result = {"receipt": str(a.directory / "receipt.json")}
            case "audit":
                result = audit(a.job, a.directories, a.version, require_all=a.require_all)
            case "feedback":
                result = feedback(a.job, a.version, [a.recheck, a.back, a.general, a.informed],
                                  read(a.comparison), read(a.decisions) if a.decisions else None)
            case "export" | "verify":
                rows, target, sample = with_back(a.job, a.version, a.back)
                action = export_docs if a.command == "export" else verify_docs
                action(a.folder, rows, target, sample=sample)
                result = {"target_sha256": target, "paragraphs": len(rows),
                          "status": "模拟样例" if sample else "工作稿，尚需核实全部审校与签核"}
    except (KeyError, TypeError, AttributeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

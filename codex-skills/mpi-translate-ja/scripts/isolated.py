"""New, non-resumed Codex session and local evidence per role. No implicit tool work."""

import argparse
import json
import os
import subprocess
import shutil
import tempfile
from pathlib import Path

from official import load, save, sha, stamp


def isolated(folder, role, prompt, model, effort, timeout=3600):
    if not model.strip() or not effort.strip():
        raise ValueError("Specify the selected Codex model and supported effort")
    folder = Path(folder).resolve()
    record = folder / "receipt.json"
    source = prompt.encode()
    if record.exists():
        previous = load(record)
        if (
            previous["status"] == "complete"
            and previous["role"] == role
            and previous.get("identity")
            and previous.get("reported_model") in (None, model)
            and previous["requested_model"] == model
            and previous["effort"] == effort
            and previous["prompt_sha256"] == sha(source)
            and previous["output_sha256"] == sha((folder / "output.json").read_bytes())
        ):
            return load(folder / "output.json")
        raise RuntimeError("Use a fresh attempt directory for a different or failed review")
    folder.mkdir(parents=True, exist_ok=True)
    receipt = {
        "role": role,
        "requested_model": model,
        "effort": effort,
        "provider": "OpenAI via Codex CLI",
        "started": stamp(),
        "prompt_sha256": sha(source),
        "status": "started",
    }
    save(record, receipt)
    (folder / "prompt.txt").write_bytes(source)
    try:
        with tempfile.TemporaryDirectory(prefix="mpi-iso-") as tmp:
            cmd = [
                shutil.which("codex") or "codex",
                "exec",
                "--ignore-user-config",
                "--no-read-memories",
                "--no-subagents",
                "--skip-git-repo-check",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--web-search",
                "disabled",
                "--model",
                model,
                "--effort",
                effort,
                "-c",
                "project_doc_max_bytes=0",
                "-c",
                'approval_policy="never"',
                "--json",
                "-o",
                str(folder / "answer.txt"),
                "-C",
                tmp,
                "-",
            ]
            with (folder / "events.jsonl").open("w", encoding="utf-8") as out, (folder / "stderr.log").open("w", encoding="utf-8") as err:
                subprocess.run(
                    cmd,
                    input=source,
                    env={k: v for k, v in os.environ.items()
                         if k.upper() not in ("DEEPSEEK_API_KEY", "SAKANA_API_KEY")},
                    stdout=out,
                    stderr=err,
                    cwd=tmp,
                    check=True,
                    timeout=timeout,
                )
        events = [
            json.loads(l)
            for l in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines()
            if l.startswith("{")
        ]
        identity = next(e["thread_id"] for e in events if e["type"] == "thread.started")
        complete = next(e for e in events if e["type"] == "turn.completed")
        tools = [
            e["item"]["type"]
            for e in events
            if e.get("item", {}).get("type")
            in (
                "command_execution",
                "mcp_tool_call",
                "web_search",
                "file_change",
                "collab_tool_call",
                "dynamic_tool_call",
            )
        ]
        receipt.update(
            identity=identity,
            usage=complete.get("usage"),
            tool_calls=tools,
            reported_model=next((e["model"] for e in events if e.get("model")), None),
        )
        if not identity or receipt["reported_model"] not in (None, model):
            raise RuntimeError("Missing Codex session or unexpected model")
        if tools or any(e.get("type") == "turn.failed" for e in events):
            raise RuntimeError("Isolation or completion failure")
        text = (folder / "answer.txt").read_text(encoding="utf-8").strip()
        if text.startswith("```json") and text.endswith("```"):
            text = text[7:-3].strip()
        result = json.loads(text)
        save(folder / "output.json", result)
        receipt.update(status="complete", output_sha256=sha((folder / "output.json").read_bytes()))
        return result
    except BaseException as exc:
        receipt.update(status="failed", error=type(exc).__name__)
        raise
    finally:
        save(record, dict(receipt, ended=stamp()))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("folder", "role", "prompt", "model", "effort"):
        p.add_argument(k)
    x = p.parse_args()
    isolated(x.folder, x.role, Path(x.prompt).read_text(encoding="utf-8"), x.model, x.effort)

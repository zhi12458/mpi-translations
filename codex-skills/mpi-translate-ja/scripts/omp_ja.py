"""Isolated OMP writing only. Review providers never use this transport."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
from urllib.request import urlopen

from official import encode, load, save, sha, stamp

FLAGS = ("--no-tools", "--no-session", "--no-context-files", "--no-skills",
         "--no-extensions", "--no-rules", "--no-title", "--offline")
POLISH = ("\n请在全新会话中独立对照中文润色以下初译。先核法义、增漏、主体、范围与语气，"
          "再整篇连读，精简日语、消除翻译腔。保留原意、术语与段号，不增加解说。"
          "依上文同一 JSON 格式交完整终稿，保留待审问题。\n")


def check(exe):
    with tempfile.TemporaryDirectory() as tmp:
        def query(option):
            return subprocess.check_output([str(exe), option], cwd=tmp, timeout=45,
                                           stderr=subprocess.DEVNULL).decode("utf-8", "replace")
        version = query("--version").strip()
        help_text = query("--help")
    missing = [s for s in (*FLAGS, "--mode", "--model", "--thinking", "--print")
               if s not in help_text]
    if missing or not version:
        raise ValueError("OMP 缺少必要功能，请更新 Oh My Pi " + ", ".join(missing))
    return version


def download(destination):
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}
    machine = arch.get(platform.machine().lower())
    system = platform.system().lower()
    if not machine or system not in ("windows", "darwin"):
        raise ValueError("请先安装本平台的 Oh My Pi")
    name = f"omp-{system}-{machine}" + (".exe" if system == "windows" else "")
    repo = "can1357/oh-my-pi"
    with urlopen(f"https://api.github.com/repos/{repo}/releases/latest", timeout=45) as f:
        release = json.load(f)
    asset, = [a for a in release["assets"] if a["name"] == name]
    url = asset["browser_download_url"]
    if (not url.startswith(f"https://github.com/{repo}/releases/download/")
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", asset.get("digest") or "")):
        raise ValueError("官方 OMP 下载地址或摘要无效")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        path = Path(tmp) / destination.name
        with urlopen(url, timeout=180) as response, path.open("xb") as out:
            shutil.copyfileobj(response, out)
        with path.open("rb") as file:
            if "sha256:" + hashlib.file_digest(file, "sha256").hexdigest() != asset["digest"]:
                raise ValueError("OMP 下载校验失败")
        path.chmod(0o700)
        check(path)
        if destination.exists():
            raise FileExistsError(destination)
        path.rename(destination)


def runtime(install=False):
    name = "omp.exe" if os.name == "nt" else "omp"
    private = Path.home() / ".mpi-ja/bin" / name
    found = shutil.which(name)
    exe = Path(found).absolute() if found else private
    if not exe.is_file():
        if not install:
            raise FileNotFoundError("未找到 Oh My Pi，请先运行 omp_ja.py --install")
        download(private)
    return exe, check(exe)


def parse(raw, prompt, model):
    events = [json.loads(line) for line in raw.decode().splitlines() if line.strip().startswith("{")]
    session, = [x["id"] for x in events if x.get("type") == "session"]
    msg, = [x["message"] for x in events if x.get("type") == "turn_end"]
    user, = [x["message"]["content"] for x in events
             if x.get("type") == "message_end" and x["message"]["role"] == "user"]
    if isinstance(user, list):
        user = "".join(x["text"] for x in user if x["type"] == "text")
    if (not session or user.strip() != prompt.strip() or msg.get("model") != model
            or msg.get("provider") != "openai" or msg.get("stopReason") != "stop"
            or any(x.get("toolResults") or x.get("type") == "tool_execution_start" for x in events)
            or any(x["type"] == "toolCall" for x in msg["content"])):
        raise ValueError("OMP 模型、输入、停止状态或隔离检查不符")
    text = "".join(x["text"] for x in msg["content"] if x["type"] == "text")
    result = json.loads(re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text))
    return result, session, msg.get("usage")


def turn(folder, prompt, model, effort, exe, version, ids, prior=None):
    receipt = folder / "receipt.json"
    source = prompt.encode()
    binding = dict(prompt_sha256=sha(source), model=model, effort=effort, provider="openai",
                   role=folder.name, prior=prior)
    if folder.exists():
        rec = load(receipt)
        out = load(folder / "output.json")
        if (any(rec.get(k) != v for k, v in binding.items()) or rec["status"] != "complete"
                or rec["output_sha256"] != sha(encode(out))
                or (folder / "prompt.txt").read_bytes() != source):
            raise ValueError("已有 OMP 记录不匹配，保留原件，另建任务")
        return out, rec["session"]
    folder.mkdir(parents=True)
    (folder / "prompt.txt").write_bytes(source)
    rec = dict(binding, status="started", started=stamp(), omp=version)
    save(receipt, rec)
    cmd = [str(exe), "-p", *FLAGS, "--model", "openai/" + model,
           "--thinking", effort, "--mode", "json"]
    env = {k: v for k, v in os.environ.items() if k.upper() not in
           ("DEEPSEEK_API_KEY", "SAKANA_API_KEY", "CODEX_THREAD_ID", "CODEX_INTERNAL_ORIGINATOR_OVERRIDE")}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            raw = subprocess.check_output(cmd, input=source, cwd=tmp, env=env,
                                          stderr=subprocess.DEVNULL, timeout=3600)
        out, session, usage = parse(raw, prompt, model)
        if (session == prior or [x["id"] for x in out["rows"]] != ids
                or not all(isinstance(x["ja"], str) and x["ja"].strip() for x in out["rows"])
                or not isinstance(out.get("ruby_terms"), list) or not isinstance(out.get("notes"), list)):
            raise ValueError("OMP 会话重复、译稿缺段、乱序或格式错误")
        save(folder / "output.json", out)
        rec.update(status="complete", session=session, usage=usage, output_sha256=sha(encode(out)))
        return out, session
    except Exception:
        rec.update(status="failed")
        raise
    finally:
        save(receipt, dict(rec, ended=stamp()))


def translate(root, prompt, model, effort, ids):
    exe, version = runtime()
    model = model.removeprefix("openai/")
    if not model or not effort or "/" in model:
        raise ValueError("请指定本次实际 OpenAI 模型与推理强度")
    folder = root / "omp"
    args = model, effort, exe, version, ids
    initial, first = turn(folder / "draft", prompt, *args)
    final, second = turn(folder / "polish", prompt + POLISH + encode(initial).decode(), *args, first)
    if not first or not second or first == second:
        raise ValueError("OMP 主译和润色必须使用两个独立会话")
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true")
    print(*runtime(parser.parse_args().install))

"""DeepSeek-only OMP calls for the Japanese and French translation workflows."""
import json
import os
import re
import subprocess
import tempfile

FLAGS = ("--no-tools", "--no-session", "--no-context-files", "--no-skills",
         "--no-extensions", "--no-rules", "--no-title", "--offline")


def environment(home):
    # Isolate provider selection from the user's OMP settings and other accounts.
    inherit = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL",
               "TMPDIR", "TMP", "TEMP", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY",
               "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS"}
    env = {k: v for k, v in os.environ.items() if k.upper() in inherit}
    env.update(HOME=home, USERPROFILE=home, APPDATA=home, LOCALAPPDATA=home)
    return env


def check(exe):
    with tempfile.TemporaryDirectory() as tmp:
        def query(option):
            return subprocess.check_output([str(exe), option], cwd=tmp, env=environment(tmp),
                                           timeout=45, stderr=subprocess.DEVNULL).decode("utf-8", "replace")
        version = query("--version").strip()
        help_text = query("--help")
    missing = [s for s in (*FLAGS, "--mode", "--model", "--thinking", "--print")
               if not re.search(re.escape(s) + r"(?![\w-])", help_text)]
    if missing or not version:
        raise ValueError("OMP 缺少必要功能或版本信息 " + ", ".join(missing))
    return version


def parse(raw, prompt, model):
    events = [json.loads(line) for line in raw.decode().splitlines() if line.strip().startswith("{")]
    session, = [x["id"] for x in events if x.get("type") == "session"]
    msg, = [x["message"] for x in events if x.get("type") == "turn_end"]
    user, = [x["message"]["content"] for x in events
             if x.get("type") == "message_end" and x["message"]["role"] == "user"]
    if isinstance(user, list):
        user = "".join(x["text"] for x in user if x["type"] == "text")
    if (not session or user.strip() != prompt.strip() or msg.get("model") != model
            or msg.get("provider") != "deepseek" or msg.get("stopReason") != "stop"
            or any(x.get("toolResults") or x.get("type") == "tool_execution_start" for x in events)
            or any(x["type"] == "toolCall" for x in msg["content"])):
        raise ValueError("OMP 的 DeepSeek 模型、输入、停止状态或隔离检查不符")
    text = "".join(x["text"] for x in msg["content"] if x["type"] == "text")
    return json.loads(re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text)), session, msg.get("usage")


def deepseek(exe, key, model, effort, prompt):
    if (model, effort) not in {("deepseek-flash", "high"), ("deepseek-v4-pro", "max")}:
        raise ValueError("OMP 仅用于已指定的 DeepSeek 角色")
    if not key or not prompt.strip():
        raise ValueError("缺少 DeepSeek 凭据或输入")
    cmd = [str(exe), "--print", *FLAGS, "--model", "deepseek/" + model,
           "--thinking", effort, "--mode", "json"]
    with tempfile.TemporaryDirectory() as tmp:
        raw = subprocess.check_output(cmd, input=prompt.encode(), cwd=tmp, timeout=900,
                                      env=dict(environment(tmp), DEEPSEEK_API_KEY=key),
                                      stderr=subprocess.DEVNULL)
    return parse(raw, prompt, model)

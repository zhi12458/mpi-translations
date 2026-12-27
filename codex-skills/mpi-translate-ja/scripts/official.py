"""Audited, single-attempt official API transport. Workspaces have independent authorizations."""

import datetime
import fcntl
import getpass
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib import error, request

ENDPOINTS = {
    "deepseek": "https://api.deepseek.com/chat/completions",
    "sakana": "https://api.sakana.ai/v1/chat/completions",
}
ROLES = {
    "analysis": ("deepseek", "deepseek-flash", "high"),
    "explain": ("deepseek", "deepseek-flash", "high"),
    "challenge": ("deepseek", "deepseek-v4-pro", "max"),
    "segment-review": ("deepseek", "deepseek-v4-pro", "max"),
    "back": ("deepseek", "deepseek-v4-pro", "max"),
    "bilingual": ("deepseek", "deepseek-v4-pro", "max"),
    "general": ("sakana", "sakana-namazu", None),
}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2).encode())
    os.replace(f.name, path)


def stamp():
    return datetime.datetime.now(datetime.UTC).isoformat()


def secret(provider):
    key = os.environ.get(provider.upper() + "_API_KEY", "").strip()
    if not key and provider == "deepseek":
        key = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-a",
                getpass.getuser(),
                "-s",
                "mpi-deepseek-review",
                "-w",
            ],
            capture_output=True,
            timeout=12,
            text=True,
            check=True,
        ).stdout.strip()
    elif not key:
        key = (
            (Path.home() / ".config/mpi-translations/credentials/sakana-api-key.txt")
            .read_text()
            .strip()
        )
    if not key:
        raise ValueError("Missing API credential")
    return key


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def allowance(root, auth, provider):
    """Keep prior receipts bound to their original grant. Extensions are per request digest."""
    path = root / f"extension-{provider}.json"
    if not path.exists():
        return auth["limits"][provider], None
    grant = load(path)
    if (
        grant["base_sha256"] != sha(encode(auth))
        or grant["provider"] != provider
        or type(grant["extra"]) is not int
        or grant["extra"] < 1
        or not grant["approval"].strip()
        or not grant["requests"]
    ):
        raise ValueError("Invalid additional authorization")
    return auth["limits"][provider] + grant["extra"], grant


def revision_grants(root, auth, provider):
    """Each subsequent approval has a separate budget. Revisions can share it."""
    grants = {}
    for path in sorted((root / "revision-grants").glob("*/grant.json")):
        grant = load(path)
        limit = grant["limits"].get(provider, 0)
        if (grant["base_sha256"] != sha(encode(auth)) or not grant["approval"].strip()
                or type(limit) is not int or limit < 0):
            raise ValueError("Invalid revision grant")
        if not limit:
            continue
        key = sha(encode(grant))
        requests = set()
        for file in sorted(path.parent.glob("requests-*.json")):
            binding = load(file)
            if binding["grant_sha256"] != key or not binding["target_sha256"]:
                raise ValueError("Request list does not match grant")
            for role, digest in binding["requests"].items():
                if role not in ("back", "bilingual", "general") or not digest:
                    raise ValueError("Unexpected revision request")
                if ROLES[role][0] == provider:
                    requests.add((role, digest))
        if key in grants:
            raise ValueError("Duplicate revision grant")
        grants[key] = (limit, requests)
    return grants


def reserve(root, provider, role, digest, retry=False):
    auth = load(root / "authorization.json")
    runs = root / "calls"
    runs.mkdir(exist_ok=True)
    with (runs / ".lock").open("a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        receipts = sorted(runs.glob(provider + "-*/receipt.json"))
        for p in reversed(receipts):
            item = load(p)
            if item["request_sha256"] != digest:
                continue
            if item["status"] == "complete":
                if sha((p.parent / "output.json").read_bytes()) != item["output_sha256"]:
                    raise RuntimeError("Cached result changed")
                return p.parent, True
            if not retry or item["status"] == "reserved":
                raise RuntimeError("Check the previous attempt before retrying")
        limit, grant = allowance(root, auth, provider)
        extra = {}
        grants = revision_grants(root, auth, provider)
        if grants:
            keys = [key for key, (_, pairs) in grants.items() if (role, digest) in pairs]
            if len(keys) != 1:
                raise RuntimeError("Outside approved revision requests")
            key = keys[0]
            spent = sum(load(p).get("revision_grant_sha256") == key for p in receipts)
            if spent >= grants[key][0]:
                raise RuntimeError("Revision limit reached: " + provider)
            extra["revision_grant_sha256"] = key
        elif grant and len(receipts) >= auth["limits"][provider]:
            if grant["requests"].get(role) != digest:
                raise RuntimeError("Request outside authorized extension")
            extra["extension_sha256"] = sha(encode(grant))
        if not grants and len(receipts) >= limit:
            raise RuntimeError("Authorized request limit reached: " + provider)
        path = runs / f"{provider}-{len(receipts) + 1:03d}-{role}"
        path.mkdir()
        save(
            path / "receipt.json",
            {
                "provider": provider,
                "role": role,
                "started": stamp(),
                "status": "reserved",
                "request_sha256": digest,
                "authorization_sha256": sha(encode(auth)),
                "index": len(receipts) + 1,
                **extra,
            },
        )
        return path, False


def stream_body(lines, path, receipt):
    finish = None
    count = 0
    with (path / "answer.txt").open("w", encoding="utf-8") as out:
        for line in lines:
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            if not data:
                continue
            item = json.loads(data)
            if item.get("error"):
                raise RuntimeError("Provider stream error")
            for k in ("model", "id", "usage"):
                if item.get(k):
                    receipt[k] = item[k]
            for choice in item.get("choices", []):
                delta = choice.get("delta", {})
                if delta.get("tool_calls"):
                    raise ValueError("Unexpected tool call")
                out.write(delta.get("content") or "")
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
            count += 1
            if count % 100 == 0:
                out.flush()
                save(
                    path / "progress.json",
                    {"events": count, "at": stamp(), "visible_bytes": out.tell()},
                )
    receipt["finish_reason"] = finish
    if finish != "stop" or not receipt.get("id") or not receipt.get("model"):
        raise RuntimeError("Incomplete provider response")
    text = (path / "answer.txt").read_text().strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    return json.loads(text)


def payload_for(role, prompt):
    _, model, effort = ROLES[role]
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": 32768,
    }
    if effort:
        body.update(
            thinking={"type": "enabled"},
            reasoning_effort=effort,
            max_tokens=393216,
            response_format={"type": "json_object"},
        )
    else:
        body["temperature"] = 0
    return encode(body)


def call(root, role, prompt, validate, retry=False):
    provider, model, effort = ROLES[role]
    payload = payload_for(role, prompt)
    key = secret(provider)
    path, cached = reserve(root, provider, role, sha(payload), retry)
    if cached:
        result = load(path / "output.json")
        validate(result)
        return path, result
    receipt = load(path / "receipt.json")
    receipt.update(requested_model=model, effort=effort, endpoint=ENDPOINTS[provider])
    try:
        (path / "request.json").write_bytes(payload)
        req = request.Request(
            ENDPOINTS[provider],
            data=payload,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        with request.build_opener(NoRedirect).open(req, timeout=900) as response:
            result = stream_body(response, path, receipt)
        if receipt["model"] != model:
            raise ValueError("Returned model differs from requested model")
        validate(result)
        save(path / "output.json", result)
        receipt.update(status="complete", output_sha256=sha((path / "output.json").read_bytes()))
        return path, result
    except BaseException as exc:
        receipt.update(status="failed", failure=type(exc).__name__)
        if isinstance(exc, error.HTTPError):
            receipt["http_status"] = exc.code
            print("HTTP status", exc.code, flush=True)
        raise
    finally:
        receipt["ended"] = stamp()
        save(path / "receipt.json", receipt)

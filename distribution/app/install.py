"""Run inside an extracted MPI version folder using a dedicated Python 3.11+ venv."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
BASE = HERE / "skills/mpi-strategy-t1"
T1 = HERE / "skills/mpi-strategy-t1-codex"
SM = HERE / "codex-skills/mpi-supporting-material-reader-gate"
ROOT = HERE / "runtime"
BIN = HERE / "bin"
READY = ROOT / "MPI_PROVIDER_CHECK.json"
WIN = sys.platform == "win32"
EXE = "omp.exe" if WIN else "omp"
PROFILE = "mpi-omp-flex-v1"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as t:
        t.write(data)
    os.replace(t.name, path)


def verify():
    for name, want in json.loads((HERE / "checksums.json").read_text()).items():
        file = HERE / name
        if not file.is_file() or digest(file) != want:
            raise SystemExit("套件檔案不符，請重新下載。 " + name)


def target():
    arch = platform.machine().lower()
    if WIN and arch == "arm64":
        return "windows-arm64.exe"
    if WIN and arch in ("amd64", "x86_64"):
        return "windows-x64.exe"
    if sys.platform == "darwin" and arch in ("arm64", "x86_64"):
        return "darwin-" + ("arm64" if arch == "arm64" else "x64")
    raise SystemExit("此平台沒有已核對的 OMP 版本。")


def paths():
    extra = [BIN, Path(sys.executable).parent]
    if WIN:
        for key in ["ProgramFiles", "LOCALAPPDATA"]:
            root = Path(os.environ[key])
            extra.extend(
                [
                    root / "LibreOffice/program",
                    root / "Git/cmd",
                    root / "Pandoc",
                    root / "Programs/Pandoc",
                    root / "Programs/Git/cmd",
                    root / "Microsoft/WinGet/Links",
                ]
            )
    else:
        extra.extend(
            map(
                Path,
                [
                    "/Applications/LibreOffice.app/Contents/MacOS",
                    "/opt/homebrew/bin",
                    "/usr/local/bin",
                ],
            )
        )
    os.environ["PATH"] = os.pathsep.join(
        [str(p) for p in extra if p.is_dir()] + [os.environ["PATH"]]
    )
    os.environ.update(
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        MPI_STRATEGY_T1_CODEX_ROOT=str(ROOT),
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
    )
    sys.dont_write_bytecode = True


def omp():
    paths()
    found = shutil.which("omp")
    if found and Path(found).suffix.lower() not in (".bat", ".cmd", ".ps1"):
        return Path(found).resolve()
    name = "omp-" + target()
    BIN.mkdir(exist_ok=True)
    exe = BIN / EXE
    base = "https://github.com/can1357/oh-my-pi/releases/latest/download/"
    with urllib.request.urlopen(base + "SHA256SUMS.txt", timeout=45) as response:
        lines = response.read().decode().splitlines()
    hashes = [parts[0] for line in lines if len(parts := line.split()) == 2 and parts[1] == name]
    if len(hashes) != 1 or not re.fullmatch("[a-f0-9]{64}", hashes[0]):
        raise SystemExit("無法核對官方版本，請稍後再試。")
    url = base + name
    with tempfile.TemporaryDirectory(dir=BIN) as temp:
        file = Path(temp) / EXE
        with (
            urllib.request.urlopen(url, timeout=150) as response,
            file.open("wb") as out,
        ):
            shutil.copyfileobj(response, out)
        if digest(file) != hashes[0]:
            raise SystemExit("OMP 下載驗證失敗，未啟用。")
        file.chmod(0o755)
        file.replace(exe)
    paths()
    return exe


def load_helpers():
    for folder in (BASE, T1):
        scripts = str(folder / "scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)


def current_runtime():
    """Recheck both pinned worktrees and doctors without network or vault access."""
    load_helpers()
    from install_runtime import verify_base_package
    from provider_runtime import ds_lock
    from t1_bootstrap import repository_evidence

    lock = ds_lock(verify_base_package(BASE))
    repo = ROOT / "repos/mpi-translations"
    return lock, repository_evidence(repo, repo / "toolkit", lock)


def passed_checks(smoke, fault, lock):
    models = lock["models"]
    calls = smoke["model_executions"]
    tools = smoke["tool_executions"]
    cases = fault["cases"]
    return (
        smoke["status"] == "PASS"
        and smoke["contains_private_content"] is False
        and len(calls) == 2
        and {c["role"] for c in calls} == set(models)
        and all(
            c["exit_code"] == 0
            and c["marker"] == lock["smoke_policy"]["markers"][c["role"]]
            and all(c[k] == v for k, v in models[c["role"]].items())
            for c in calls
        )
        and {t["label"] for t in tools}
        == {
            "gen-bilingual",
            "check-translation",
            "dj2docx-target",
            "check-docx-target",
            "dj2docx-bilingual",
            "check-docx-bilingual",
        }
        and all(t["exit_code"] == 0 for t in tools)
        and fault["status"] == "PASS"
        and fault["restored_installation_verified"] is True
        and {c["case"] for c in cases}
        == {
            "missing_mpi_agents",
            "wrong_mpi_origin",
            "modified_scripts/check-translation.py",
            "modified_terms-database/termlib.sqlite",
        }
        and all(c["blocked"] is True for c in cases)
    )


def ready():
    # A status query must never install OMP, read a secret or start a paid check.
    if not READY.is_file():
        return False
    try:
        r = json.loads(READY.read_bytes())
        exe = shutil.which("omp")
        if (
            not exe
            or r["profile"] != PROFILE
            or r["provider_ready"] is not True
            or r["release_ready"] is not False
            or not r["omp"]
            or datetime.fromisoformat(r["checked_at"]).utcoffset() is None
            or r["bundle"] != digest(HERE / "checksums.json")
            or r["omp_sha256"] != digest(Path(exe))
        ):
            return False
        smoke = Path(r["smoke"]).resolve(strict=True)
        if (
            smoke.parent.parent != (ROOT / "attempts").resolve()
            or smoke.name != "smoke-test-report.json"
        ):
            return False
        fault = smoke.with_name("fault.json")
        if (
            r != json.loads(smoke.with_name("verified.json").read_bytes())
            or digest(smoke) != r["smoke_hash"]
            or digest(fault) != r["fault_hash"]
        ):
            return False
        lock, repos = current_runtime()
        if r["models"] != lock["models"] or len(r["repositories"]) != 2:
            return False
        for then, now in zip(r["repositories"], repos, strict=True):
            # Doctor output can contain timings. Compare repository identity and
            # critical hashes, and require both the recorded and fresh doctors.
            if (
                then["doctor"]["exit_code"] != 0
                or now["doctor"]["exit_code"] != 0
                or not then["doctor"]["report_sha256"]
                or dict(then, doctor=None) != dict(now, doctor=None)
            ):
                return False
        return passed_checks(
            json.loads(smoke.read_bytes()), json.loads(fault.read_bytes()), lock
        )
    except Exception:  # noqa: BLE001 - all failed local checks block provider access
        # Missing or malformed evidence and failed local verification are not readiness.
        return False


def check_provider(key):
    # Mutable version policy lives here. Never overwrite the old runtime lock or READY.
    from install_runtime import omp_version, verify_base_package
    from provider_runtime import ds_lock
    from t1_bootstrap import repository_evidence
    from t1_fault_injection import run_fault_tests
    from t1_smoke_test import run_smoke_test

    lock = ds_lock(verify_base_package(BASE))
    tool = omp()
    version = omp_version(str(tool))
    if not version:
        raise SystemExit("無法辨識 OMP 版本。")
    # A clean profile lists no models until the provider has credentials.
    catalog = subprocess.run(
        [str(tool), "models", "--json"],
        env={**os.environ, "DEEPSEEK_API_KEY": key},
        capture_output=True,
        timeout=90,
        check=True,
    )
    models = {m["selector"]: m for m in json.loads(catalog.stdout)["models"]}
    for spec in lock["models"].values():
        if spec["reasoning_effort"] not in models.get(spec["selector"], {}).get(
            "thinking", []
        ):
            raise SystemExit("此 OMP 無法執行指定的 DeepSeek 審校角色，請更新後重試。")
    evidence = ROOT / "attempts" / uuid.uuid4().hex
    evidence.mkdir(parents=True)
    print("正在驗證 OMP", version, "及兩個公開樣本…", flush=True)
    fault = run_fault_tests(ROOT)
    if fault["status"] != "PASS":
        raise SystemExit("環境檢查失敗。")
    (ROOT / "fault-injection-report.json").replace(evidence / "fault.json")
    smoke = run_smoke_test(evidence, ROOT / "repos/mpi-translations/toolkit", lock)
    if not passed_checks(smoke, fault, lock):
        raise SystemExit("公開測試或故障檢查未通過，請重新驗證。")
    repo = ROOT / "repos/mpi-translations"
    repos = repository_evidence(repo, repo / "toolkit", lock)
    report = {
        "profile": PROFILE,
        "provider_ready": True,
        "omp": version,
        "omp_sha256": digest(tool),
        "checked_at": datetime.now(UTC).isoformat(),
        "models": lock["models"],
        "bundle": digest(HERE / "checksums.json"),
        "smoke": smoke["report_absolute_path"],
        "smoke_hash": smoke["report_sha256"],
        "fault_hash": digest(evidence / "fault.json"),
        "repositories": repos,
        "release_ready": False,
    }
    atomic(evidence / "verified.json", json.dumps(report, indent=2).encode())
    return report


def reusable_toolkit(path):
    # Shallow, filtered submodules cannot reliably serve a local git clone.
    # Let the locked bootstrap fetch just the toolkit when history is shallow.
    depth = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--is-shallow-repository"],
        capture_output=True, timeout=30,
    )
    return path if depth.returncode == 0 and depth.stdout.strip() == b"false" else None


def prepare():
    verify()
    subprocess.run([sys.executable, "-E", "-s", "-X", "utf8", "-B",
                    HERE / "mpi_sample.py", "en"], check=True)
    omp()
    # The locked repository doctor looks up python3 even on Windows.
    if WIN:
        # Use a venv redirector alongside its original pyvenv.cfg.
        alias = Path(sys.executable).with_name("python3.exe")
        if not alias.exists() and sys.prefix != sys.base_prefix:
            shutil.copyfile(sys.executable, alias)
    load_helpers()
    import install_runtime
    import t1_bootstrap
    import t1_runtime

    lock = install_runtime.verify_base_package(BASE)
    t1_runtime.verify_manifest()
    install_runtime.run_json((sys.executable, "scripts/validate_package.py"), T1)
    missing = install_runtime.missing_dependencies()
    if missing:
        raise SystemExit("缺少工具，請由 Codex 安裝後重試。 " + ", ".join(missing))
    t1_runtime.require_dependencies(lock)

    subprocess.run(
        [sys.executable, "scripts/create_template_asset.py"],
        cwd=SM,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    for line in (SM / "MANIFEST.sha256").read_text().splitlines():
        wanted, rel = line.split("  ")
        if digest(SM / rel) != wanted:
            raise SystemExit("輔材模板或流程版本不符。 " + rel)
    repo = ROOT / "repos/mpi-translations"
    if not repo.exists():
        print("正在下載並核對 MPI 及 toolkit 的固定版本…", flush=True)
        for previous in (HOME / ".mpi-codex/versions").glob("*/runtime/repos/mpi-translations"):
            try:
                t1_runtime.verify_repo(previous, lock["mpi_translations"])
                t1_runtime.verify_repo(previous / "toolkit", lock["translation_toolkit"])
            except (OSError, t1_runtime.StrategyT1Error):
                continue
            t1_bootstrap.prepare_repositories(ROOT, lock, previous, reusable_toolkit(previous / "toolkit"))
            break
        else:
            t1_bootstrap.prepare_repositories(ROOT, lock)
    t1_bootstrap.repository_evidence(repo, repo / "toolkit", lock)
    print("四類流程與本機依賴已核對。DeepSeek 連線須另行驗證。", flush=True)


MAC_DIALOG = """text returned of (display dialog "請貼上另行收到的 DeepSeek API 金鑰。金鑰只存入系統鑰匙圈。" default answer "" with hidden answer buttons {"取消", "繼續"} default button "繼續" cancel button "取消" with title "MPI 翻譯 · 金鑰設定")"""
WINDOWS_DIALOG = """
Add-Type -AssemblyName PresentationFramework
$w=New-Object Windows.Window
$w.Title='MPI 翻譯 · 金鑰設定'
$w.Width=440; $w.Height=192; $w.WindowStartupLocation='CenterScreen'
$p=New-Object Windows.Controls.StackPanel
$p.Margin='18'
$t=New-Object Windows.Controls.TextBlock
$t.Text='請貼上 DeepSeek API 金鑰。金鑰只存入系統憑證庫。'
$k=New-Object Windows.Controls.PasswordBox
$k.Margin='0,14'; $k.Padding='5'
$b=New-Object Windows.Controls.Button
$b.Content='繼續'; $b.IsDefault=$true; $b.Padding='5'
$b.Add_Click({$w.DialogResult=$true})
$t,$k,$b | ForEach-Object {[void]$p.Children.Add($_)}
$w.Content=$p
$w.Add_ContentRendered({[void]$k.Focus()})
if ($w.ShowDialog()) {[Console]::Write($k.Password)}
"""


def ask():
    if WIN:
        import base64

        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-STA",
            "-EncodedCommand",
            base64.b64encode(WINDOWS_DIALOG.encode("utf-16-le")).decode(),
        ]
    else:
        cmd = ["/usr/bin/osascript", "-e", MAC_DIALOG]
    result = subprocess.run(cmd, capture_output=True, timeout=300, check=False)
    v = result.stdout.decode("utf8").strip()
    if result.returncode or not v:
        raise SystemExit("已取消或無法開啟密碼框。未儲存金鑰，請重新執行金鑰設定。")
    if (
        not v.startswith("sk-")
        or len(v) < 20
        or not v.isascii()
        or any(c.isspace() for c in v)
    ):
        raise SystemExit("金鑰格式不符，請在密碼框重新輸入。")
    return v


def entry_destination():
    dest = HOME / ".agents/skills/mpi-translate/SKILL.md"
    roots = {HOME / ".codex"}
    if os.environ.get("CODEX_HOME"):
        roots.add(Path(os.environ["CODEX_HOME"]).expanduser())
    for root in roots:
        other = root / "skills/mpi-translate/SKILL.md"
        if (other.exists() or other.is_symlink()) and other.resolve() != dest.resolve():
            raise SystemExit("其他位置已有同名技能，請先處理衝突：" + str(other))
    if (
        dest.is_symlink()
        or dest.parent.is_symlink()
        or (
            dest.exists()
            and "<!-- MPI-DISTRIBUTION-v1 -->"
            not in dest.read_text(encoding="utf8").splitlines()
        )
    ):
        raise SystemExit("現有同名技能，已保留原檔。請處理名稱衝突。")
    return dest


def activate():
    dest = entry_destination()
    entry = (HERE / "entry.md").read_text(encoding="utf8")
    new = (
        entry.replace("{ROOT}", str(HERE)).replace("{PYTHON}", sys.executable).encode()
    )
    atomic(HERE / "installed.md", new)
    atomic(HERE / "id", HERE.name.encode())
    if dest.exists() and dest.read_bytes() != new:
        atomic(HERE / "previous-entry.md", dest.read_bytes())
    atomic(dest, new)


def connect(replace=False, automatic=False):
    import credential_store as vault
    import keyring

    dest = entry_destination()
    prior = dest.read_bytes() if dest.exists() else None
    svc, user = vault.policy()
    old = keyring.get_password(svc, user)
    if automatic and (replace or not old):
        raise SystemExit("自動升級不設定金鑰。")
    changed = False
    pending = b'{"provider_ready":false}'
    atomic(READY, pending)
    try:
        if replace or not old:
            value = ask()
            keyring.set_password(svc, user, value)
            changed = True
        try:
            report = check_provider(value if changed else old)
        except Exception:
            print(
                "審校服務驗證失敗。請檢查網路、DeepSeek 額度、金鑰及 OMP 可用模型。修正後重試，需要更換金鑰時使用 --replace-key。",
                file=sys.stderr,
            )
            raise
        atomic(READY, json.dumps(report, indent=2).encode())
        if (dest.read_bytes() if dest.exists() else None) != prior:
            raise SystemExit("入口已變動，停止切換。")
        activate()
    except BaseException:
        try:
            atomic(READY, pending)
        finally:
            if changed:
                if old:
                    keyring.set_password(svc, user, old)
                else:
                    keyring.delete_password(svc, user)
        raise
    print("安裝完成。請在新對話中選擇文件，輸入或說「幫我翻譯」。")


def main():
    if sys.argv[1:] == ["--check-entry"]:
        entry_destination()
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-public-smoke", action="store_true")
    parser.add_argument("--replace-key", action="store_true")
    parser.add_argument("--allow-update-smoke", action="store_true")
    parser.add_argument("--automatic", action="store_true")
    args = parser.parse_args()
    permission = HOME / ".mpi-codex/allow-update-smoke"
    if args.automatic and (args.replace_key or not permission.is_file()):
        parser.error("未授權自動驗證。")
    if args.allow_update_smoke and not args.confirm_public_smoke:
        parser.error("須先同意公開樣本測試。")
    if sys.version_info < (3, 11) or sys.prefix == sys.base_prefix:
        raise SystemExit("請在專用 Python 3.11 以上虛擬環境安裝。")
    if args.replace_key and not args.confirm_public_smoke:
        parser.error("更換金鑰須確認公開樣本測試。")
    entry_destination()
    prepare()
    import mpi_update
    if args.automatic:
        if mpi_update.active(HERE.parent, entry_destination()) == HERE:
            raise SystemExit("不可自動重新驗證現用版本。")
        # Never spend quota repeatedly after an unsuccessful verification.
        with (HERE / "automatic-attempt").open("xb"):
            pass
        connect(automatic=True)
    elif args.confirm_public_smoke:
        connect(args.replace_key)
        if args.allow_update_smoke:
            atomic(permission, b"public samples only")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - never print vault or provider errors
        # Do not expose vault errors, provider responses or user data.
        print("安裝未完成。", type(exc).__name__, file=sys.stderr)
        if type(exc).__name__ == "RuntimeInstallError":
            try:
                print("失敗階段", json.loads(str(exc))["stage"], file=sys.stderr)
            except (ValueError, KeyError):
                pass
        sys.exit(1)

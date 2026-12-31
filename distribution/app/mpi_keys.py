"""Manage credentials without accepting keys in arguments or returning provider output. The CLI only reports status."""
import argparse
import base64
import getpass
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys

GROUPS = {"en": "英语组", "fr": "法语组", "ja": "日语组"}
PROVIDERS = {"deepseek": "DeepSeek", "sakana": "Sakana"}
ENDPOINTS = {"deepseek": ("api.deepseek.com", "/user/balance"),
             "sakana": ("api.sakana.ai", "/v1/models")}


def vault():
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        raise RuntimeError("需要 macOS 或 Windows 系统凭据库")
    return Keyring()


def identity(group, provider):
    if group == "en":
        return "mpi-strategy-t1-deepseek", "default"
    return f"mpi-{group}-{provider}", getpass.getuser()


def current(group, provider, store, pair):
    # Match the installed translator's lookup order, including Japanese legacy settings.
    if group != "en":
        override = os.environ.get(provider.upper() + "_API_KEY", "").strip()
        if override:
            return override, "env"
    value = store.get_password(*pair)
    if value:
        return value, "vault"
    if group == "ja":
        if provider == "deepseek" and sys.platform == "darwin":
            legacy = store.get_password("mpi-deepseek-review", pair[1])
            if legacy:
                return legacy.strip(), "legacy"
        if provider == "sakana":
            path = Path.home() / ".config/mpi-translations/credentials/sakana-api-key.txt"
            if path.is_file():
                return path.read_text(encoding="utf-8").strip(), "legacy"
    return "", "missing"


def ask(group, provider):
    message = f"{GROUPS[group]} · 请输入新的 {PROVIDERS[provider]} API Key。向官方验证通过后才会保存。取消保留原设置。"
    if sys.platform == "darwin":
        dialog = (f'display dialog "{message}" default answer "" with hidden answer '
                  'with title "MPI 翻译 · 更换密钥" buttons {"取消", "验证并保存"} default button "验证并保存" cancel button "取消"')
        cmd = ["/usr/bin/osascript", "-e", "text returned of (" + dialog + ")"]
    elif sys.platform == "win32":
        script = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework
$win = New-Object Windows.Window
$win.Title = 'MPI 翻译 · 更换密钥'
$win.Width = 460
$win.SizeToContent = 'Height'
$win.WindowStartupLocation = 'CenterScreen'
$panel = New-Object Windows.Controls.StackPanel
$panel.Margin = '18'
$text = New-Object Windows.Controls.TextBlock
$text.TextWrapping = 'Wrap'
$text.Text = '@message@'
$box = New-Object Windows.Controls.PasswordBox
$box.Margin = '0,12'
$save = New-Object Windows.Controls.Button
$save.Content = '验证并保存到 Windows 凭据管理器'
$save.IsDefault = $true
$save.Add_Click({$win.DialogResult = $true})
$cancel = New-Object Windows.Controls.Button
$cancel.Content = '取消'
$cancel.IsCancel = $true
$cancel.Margin = '0,6,0,0'
$text,$box,$save,$cancel | ForEach-Object {[void]$panel.Children.Add($_)}
$win.Content = $panel
$win.Add_ContentRendered({[void]$box.Focus()})
if ($win.ShowDialog()) {[Console]::Write($box.Password)}
""".replace("@message@", message)
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        cmd = [str(shell), "-NoProfile", "-STA", "-EncodedCommand",
               base64.b64encode(script.encode("utf-16-le")).decode("ascii")]
    else:
        raise RuntimeError("无法打开系统密码框")
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    if result.returncode:
        if sys.platform == "darwin" and b"(-128)" in result.stderr:
            return ""
        raise RuntimeError("密码框未能正常运行")
    return result.stdout.decode().strip().removeprefix("Bearer ").strip()


def verify(provider, value):
    """One authenticated GET to the fixed service origin. Never follow redirects."""
    if not value or not value.isascii() or not value.isprintable() or " " in value or len(value) > 2048:
        return False, "密钥格式不正确。"
    host, path = ENDPOINTS[provider]
    conn = http.client.HTTPSConnection(host, timeout=15)
    try:
        conn.request("GET", path, headers={"Authorization": "Bearer " + value, "Accept": "application/json"})
        reply = conn.getresponse()
        if reply.status == 401:
            return False, "身份验证未通过，请检查密钥。"
        if reply.status == 403:
            return False, "服务拒绝访问，请检查权限。"
        if reply.status == 429:
            return False, "服务限流，请稍后再试。"
        if reply.status != 200:
            return False, "未能确认密钥，请稍后再试。"
        data = json.loads(reply.read(262144))
        if not isinstance(data, dict):
            return False, "服务响应异常，未能确认密钥。"
        if provider == "deepseek":
            if data.get("is_available") is False:
                return False, "身份验证通过，但余额不足。"
            if data.get("is_available") is True:
                return True, "身份验证通过，余额可用。"
        elif isinstance(data.get("data"), list):
            if any(isinstance(m, dict) and m.get("id") == "sakana-namazu" for m in data["data"]):
                return True, "身份验证通过，模型列表包含 Sakana Namazu，未验证额度。"
            return False, "模型列表中没有 Sakana Namazu，未能确认日语组所需权限。"
        return False, "服务响应异常，未能确认密钥。"
    except (OSError, ValueError, http.client.HTTPException):
        return False, "网络或服务异常，暂时无法验证。"
    finally:
        conn.close()


def save(store, pair, original, value):
    if store.get_password(*pair) != original:
        return 1, "原设置已被其他程序更改，请重新检查。"
    try:
        store.set_password(*pair, value)
        if store.get_password(*pair) == value:
            return 0, "已验证并保存到本机系统凭据库。"
    except Exception:
        pass
    # A backend may have written the new item before reporting a failure.
    try:
        actual = store.get_password(*pair)
        if actual == value:
            if original is None:
                store.delete_password(*pair)
            else:
                store.set_password(*pair, original)
        if store.get_password(*pair) == original:
            return 1, "保存失败，已保留原设置。"
    except Exception:
        pass
    return 1, "无法确认凭据库状态，请检查系统权限后重新检查密钥。"


def manage(group, provider, action, confirmed):
    if provider == "sakana" and group != "ja":
        return 1, "仅日语组使用 Sakana。"
    if action != "status" and not confirmed:
        return 1, "需要先同意向对应的官方服务验证密钥。未联网，未更改。"
    pair = identity(group, provider)
    store = vault()
    old, source = current(group, provider, store, pair)
    if action == "status":
        return (0, "已配置，未联网验证。") if old else (1, "未配置。")
    if action == "check":
        if not old:
            return 1, "未配置，请先设置密钥。"
        valid, message = verify(provider, old)
        return (0 if valid else 1), message
    if action != "replace":
        return 1, "操作无效，未更改设置。"
    if source == "env":
        return 1, f"当前由 {provider.upper()}_API_KEY 环境变量指定。请先在系统中更新或停用它，再重新打开 Codex。未更改凭据库。"
    candidate = ask(group, provider)
    if not candidate:
        return 1, "已取消或未输入，未更改原设置。"
    valid, message = verify(provider, candidate)
    if not valid:
        return 1, message + "未更改原设置。"
    return save(store, pair, old if source == "vault" else None, candidate)


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unexpected arguments, including accidental pastes.
        self.exit(2, "参数有误，密钥只能在本机密码框中输入。\n")


def main():
    parser = SafeParser(allow_abbrev=False, description="仅在本机密码框输入，不要把密钥放入命令。")
    parser.add_argument("group", choices=GROUPS)
    parser.add_argument("provider", choices=PROVIDERS)
    action = parser.add_mutually_exclusive_group(required=True)
    for name in ("status", "check", "replace"):
        action.add_argument("--" + name, dest="action", action="store_const", const=name)
    parser.add_argument("--confirm-online", action="store_true", help="已同意向官方服务验证，不发送稿件")
    args = parser.parse_args()
    try:
        code, message = manage(args.group, args.provider, args.action, args.confirm_online)
    except Exception:
        code, message = 1, "操作未完成，请检查桌面、网络和系统凭据权限。"
    print(GROUPS[args.group], PROVIDERS[args.provider], message)
    return code


if __name__ == "__main__":
    sys.exit(main())

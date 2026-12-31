"""Local account credentials. No API calls, secrets in arguments or credential logging."""

import argparse
import base64
import getpass
import os
from pathlib import Path
import subprocess
import sys

NAMES = {"deepseek": "DeepSeek", "sakana": "Sakana"}


def vault():
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        raise RuntimeError("请在 macOS 或 Windows 上设置系统凭据")
    return Keyring()


def lookup(provider):
    key = os.environ.get(provider.upper() + "_API_KEY", "").strip()
    if key:
        return key
    if sys.platform in ("darwin", "win32"):
        try:
            key = vault().get_password("mpi-ja-" + provider, getpass.getuser())
        except ModuleNotFoundError:
            # Source checkouts may still use only the original credential locations.
            key = None
        if key:
            return key.strip()
    if provider == "deepseek" and sys.platform == "darwin":
        result = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-a", getpass.getuser(),
             "-s", "mpi-deepseek-review", "-w"], capture_output=True, timeout=12
        )
        if not result.returncode:
            return result.stdout.decode().strip()
    if provider == "sakana":
        legacy = Path.home() / ".config/mpi-translations/credentials/sakana-api-key.txt"
        if legacy.is_file():
            return legacy.read_text(encoding="utf-8").strip()
    return ""


def ask(provider):
    label = NAMES[provider]
    message = f"输入个人或项目组提供的 {label} API 密钥。取消可跳过。"
    if sys.platform == "darwin":
        dialog = f'display dialog "{message}" default answer "" with hidden answer with title "MPI 日译"'
        cmd = ["/usr/bin/osascript", "-e", "text returned of (" + dialog + ")"]
    elif sys.platform == "win32":
        script = """
Add-Type -AssemblyName PresentationFramework
$win = New-Object Windows.Window
$win.Title = 'MPI 日译'
$win.Width = 480
$win.Height = 185
$win.WindowStartupLocation = 'CenterScreen'
$panel = New-Object Windows.Controls.StackPanel
$panel.Margin = '16'
$text = New-Object Windows.Controls.TextBlock
$text.Text = '@message@'
$box = New-Object Windows.Controls.PasswordBox
$box.Margin = '0,12'
$save = New-Object Windows.Controls.Button
$save.Content = '保存到 Windows 凭据管理器'
$save.IsDefault = $true
$save.Add_Click({$win.DialogResult = $true})
$cancel = New-Object Windows.Controls.Button
$cancel.Content = '取消'
$cancel.IsCancel = $true
$text,$box,$save,$cancel | ForEach-Object {[void]$panel.Children.Add($_)}
$win.Content = $panel
$win.Add_ContentRendered({[void]$box.Focus()})
if ($win.ShowDialog()) {[Console]::Write($box.Password)}
""".replace("@message@", message)
        cmd = ["powershell.exe", "-NoProfile", "-STA", "-EncodedCommand",
               base64.b64encode(script.encode("utf-16-le")).decode()]
    else:
        raise RuntimeError("无法打开系统密码框")
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    return "" if result.returncode else result.stdout.decode().strip()


def configure(provider, prompt=False):
    if lookup(provider):
        return "已配置，未联网验证"
    if prompt:
        value = ask(provider)
        if value:
            if not value.isascii() or not value.isprintable() or " " in value:
                raise ValueError("密钥格式不正确")
            vault().set_password("mpi-ja-" + provider, getpass.getuser(), value)
            if lookup(provider) != value:
                raise RuntimeError("保存后未核实")
            return "已保存，未联网验证"
    return "未配置，完整流程需补充"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--configure", action="store_true", help="仅为缺失的服务打开本机密码框")
    args = parser.parse_args()
    for provider, name in NAMES.items():
        try:
            print(name, configure(provider, args.configure))
        except Exception:
            print(name, "凭据检查未完成，请检查系统凭据权限后重试")
            sys.exit(1)

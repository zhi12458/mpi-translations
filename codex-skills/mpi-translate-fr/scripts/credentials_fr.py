"""DeepSeek credentials for French translation. The CLI only reports status."""
import argparse
import base64
import getpass
import os
from pathlib import Path
import subprocess
import sys

SERVICE = "mpi-fr-deepseek"


def vault():
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        raise RuntimeError("需要 macOS 或 Windows 系统凭据库")
    return Keyring()


def lookup():
    """Read inside the authorised DeepSeek client. Never log the return value."""
    existing = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if existing:
        return existing
    return (vault().get_password(SERVICE, getpass.getuser()) or "").strip()


def ask():
    message = "请输入 DeepSeek API Key。可自行购买或联系多语言中心申请。取消可跳过。"
    if sys.platform == "darwin":
        dialog = (f'display dialog "{message} 保存到本机钥匙串。" default answer "" with hidden answer '
                  'with title "MPI 法语翻译" buttons {"取消", "保存"} default button "保存" cancel button "取消"')
        cmd = ["/usr/bin/osascript", "-e", "text returned of (" + dialog + ")"]
    elif sys.platform == "win32":
        script = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework
$win = New-Object Windows.Window
$win.Title = 'MPI 法语翻译'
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
$save.Content = '保存到 Windows 凭据管理器'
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
    return result.stdout.decode().strip()


def configure():
    if lookup():
        return "已配置，沿用已有设置，未联网验证"
    value = ask()
    if not value:
        return "未配置。可稍后运行 credentials_fr.py --configure，完整流程需要此密钥"
    if not value.isascii() or not value.isprintable() or " " in value:
        raise ValueError("密钥格式不正确")
    vault().set_password(SERVICE, getpass.getuser(), value)
    if lookup() != value:
        raise RuntimeError("保存后未能核实")
    return "已保存到系统凭据库，未联网验证"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--configure", action="store_true", help="缺少密钥时打开本机密码框")
    args = parser.parse_args()
    try:
        if args.configure:
            status = configure()
        else:
            status = "已配置，未联网验证" if lookup() else "未配置，请运行 credentials_fr.py --configure"
    except Exception:
        # Dialog and vault errors may contain input or backend diagnostics.
        raise SystemExit("DeepSeek 设置未完成。请检查输入、桌面和系统凭据权限后重试。") from None
    print("DeepSeek", status)


if __name__ == "__main__":
    main()

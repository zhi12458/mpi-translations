"""Exercise real password dialogs and a disposable vault entry on hosted runners."""
import base64
import getpass
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "codex-skills/mpi-translate-fr/scripts"))
import credentials_fr as credentials


SAMPLE = "mpi-ci-synthetic-input"
RUN = subprocess.run


def mac_script(script, cancel):
    # Standard Additions displays the actual masked dialog. A timer supplies
    # the result without requiring Accessibility privileges or keystrokes.
    assert 'default answer "" with hidden answer' in script
    prefix = "text returned of ("
    assert script.startswith(prefix) and script.endswith(")")
    dialog = script[len(prefix):-1].replace('default answer ""', f'default answer "{SAMPLE}"')
    finish = "error number -128" if cancel else "return text returned of answerRecord"
    return f"""set answerRecord to ({dialog} giving up after 1)
if not (gave up of answerRecord) then error "Unexpected interaction"
{finish}"""


def windows_script(encoded, cancel):
    # Invoke the actual WPF buttons on their dispatcher after rendering.
    script = base64.b64decode(encoded).decode("utf-16-le")
    assert "PasswordBox" in script and "if ($win.ShowDialog())" in script
    button = "$cancel" if cancel else "$save"
    driver = f"""
$win.Add_ContentRendered({{
    if ($box -isnot [Windows.Controls.PasswordBox]) {{ throw 'Expected masked input' }}
    $box.Password = '{SAMPLE}'
    [Windows.Controls.Button].GetMethod('OnClick', [Reflection.BindingFlags]'Instance,NonPublic').Invoke({button}, $null)
}})
"""
    script = script.replace("if ($win.ShowDialog())", driver + "if ($win.ShowDialog())")
    return base64.b64encode(script.encode("utf-16-le")).decode()


@unittest.skipUnless(os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
                     and os.environ.get("GITHUB_ACTIONS") == "true", "hosted CI only")
class NativeCredentials(unittest.TestCase):
    def run_dialog(self, cancel):
        def drive(cmd, **kwargs):
            cmd = list(cmd)
            if sys.platform == "darwin":
                self.assertEqual(cmd[:2], ["/usr/bin/osascript", "-e"])
                cmd[-1] = mac_script(cmd[-1], cancel)
            else:
                self.assertEqual(cmd[-2], "-EncodedCommand")
                cmd[-1] = windows_script(cmd[-1], cancel)
            kwargs["timeout"] = 25
            result = RUN(cmd, **kwargs)
            if cancel and sys.platform == "darwin":
                self.assertIn(b"-128", result.stderr)
            else:
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout.strip(), b"" if cancel else SAMPLE.encode())
            return result

        with patch.object(subprocess, "run", side_effect=drive) as runner:
            credentials.configure()
            runner.assert_called_once()

    def test_cancel_save_reuse_and_delete(self):
        service = "mpi-fr-ci-" + uuid4().hex
        user = getpass.getuser()
        vault = credentials.vault()
        with patch.object(credentials, "SERVICE", service), patch.dict(os.environ, DEEPSEEK_API_KEY=""):
            self.assertIsNone(vault.get_password(service, user))
            try:
                self.run_dialog(cancel=True)
                self.assertIsNone(vault.get_password(service, user))
                self.run_dialog(cancel=False)
                self.assertEqual(vault.get_password(service, user), SAMPLE)
                with patch.object(credentials, "ask", side_effect=AssertionError("duplicate dialog")):
                    credentials.configure()
                    self.assertEqual(credentials.lookup(), SAMPLE)
            finally:
                if vault.get_password(service, user) is not None:
                    vault.delete_password(service, user)
            self.assertIsNone(vault.get_password(service, user))


if __name__ == "__main__":
    unittest.main(verbosity=2)

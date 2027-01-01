"""Exercise a real pip/venv install inside an isolated home, without a Codex account."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from install_fr import FLOW, NAME, REL, SOURCE, PYTHON, install


class InstallationTest(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "新 用户"
            source = Path(td) / "src" / REL
            shutil.copytree(SOURCE, source)
            for name in ("mpi_refs.py", "mpi_keys.py", "mpi_deepseek.py"):
                shared = Path("distribution/app") / name
                (source.parents[1] / shared).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SOURCE.parents[1] / shared, source.parents[1] / shared)
            shutil.copyfile(SOURCE.parents[1] / "LICENSE", source.parents[1] / "LICENSE")
            shutil.copytree(SOURCE.parents[1] / "distribution/formats", source.parents[1] / "distribution/formats")
            update = Path("distribution/updates/mpi_update.py")
            (source.parents[1] / update).parent.mkdir(parents=True)
            shutil.copyfile(SOURCE.parents[1] / update, source.parents[1] / update)
            entry = home / ".agents/skills" / NAME / "SKILL.md"
            with patch.dict(os.environ, CODEX_HOME=str(home / ".codex"), HOME=str(home), USERPROFILE=str(home)):
                v1 = install(home, source)
                self.assertTrue((v1 / REL / "LICENSE").is_file())
                self.assertEqual(install(home, source), v1)
                # Exercise the exact manual setup path. No real user key, vault or network check.
                sample = "synthetic-credential-for-installation-test"
                manual = subprocess.run(
                    [sys.executable, "-I", "-X", "utf8", "-B", SOURCE.parents[1] / "install_fr.py",
                     "--without-omp", "--configure"],
                    env={**os.environ, "DEEPSEEK_API_KEY": sample}, capture_output=True, timeout=180)
                self.assertNotIn(sample.encode(), manual.stdout + manual.stderr)
                self.assertEqual(manual.returncode, 0, manual.stderr[-500:])
                self.assertIn("沿用已有设置".encode(), manual.stdout)
                self.assertIn("credentials_fr.py --configure".encode(), entry.read_bytes())
                self.assertEqual(entry.read_bytes(), (v1 / "entry.md").read_bytes())
                self.assertTrue((v1 / "env" / PYTHON).is_file())
                self.assertEqual(len(list((home / ".mpi-fr").glob("demo-*/example/交付样例/*.docx"))), 9)
                original = entry.read_bytes()
                self.assertIn(str(v1 / REL).encode(), original)
                self.assertIn("默认按 C＋OMP＋DeepSeek".encode(), original)
                text = original.decode()
                self.assertIn("未同意则暂停", text)
                self.assertIn("流程與例外同意", (v1 / REL / "SKILL.md").read_text(encoding="utf-8"))
                self.assertIn("OMP 仅用于 DeepSeek", text)
                self.assertIn("由 Codex 直接调用", text)
                self.assertEqual((v1 / REL / "scripts/mpi_deepseek.py").read_bytes(),
                                 (SOURCE.parents[1] / "distribution/app/mpi_deepseek.py").read_bytes())
                self.assertIn("幫我更換 API Key", text)
                self.assertIn("帮我检查 API Key 是否有效", text)
                self.assertLess(text.index("mpi_keys.py"), text.index("mpi_update.py"))
                self.assertIn("fr deepseek", text)
                manager = v1 / REL / "scripts/mpi_keys.py"
                status = subprocess.run(
                    [v1 / "env" / PYTHON, "-I", "-X", "utf8", "-B", manager, "fr", "deepseek", "--status"],
                    env={**os.environ, "DEEPSEEK_API_KEY": sample}, capture_output=True, check=True, timeout=20)
                self.assertIn("未联网验证".encode(), status.stdout)
                self.assertNotIn(sample.encode(), status.stdout + status.stderr)
                self.assertEqual(manager.read_bytes(), (SOURCE.parents[1] / "distribution/app/mpi_keys.py").read_bytes())
                for name in ("scripts/points_fr.py", "references/points.md", "scripts/panel_fr.py"):
                    self.assertEqual((v1 / REL / name).read_bytes(), (source / name).read_bytes())
                workbook = next((source / "assets").glob("*.xlsx"))
                saved = workbook.read_bytes()
                workbook.write_bytes(b"broken")
                with self.assertRaises(subprocess.CalledProcessError):
                    install(home, source)
                self.assertEqual(entry.read_bytes(), original)
                self.assertEqual(list((home / ".mpi-fr").glob("v-*")), [v1])
                workbook.write_bytes(saved)
                with (source / "SKILL.md").open("a", encoding="utf-8") as stream:
                    stream.write("\nUpdated\n")
                v2 = install(home, source, with_omp=True)
                self.assertNotEqual(v1, v2)
                self.assertIn(str(v2 / REL).encode(), entry.read_bytes())
                self.assertEqual((v1 / "entry.md").read_bytes(), original)
                self.assertIn("GPT 型号和 OMP 版本不限".encode(), entry.read_bytes())
                import io
                from zipfile import ZipFile
                sys.path.insert(0, str(SOURCE.parents[1] / "distribution/updates"))
                from test_updates import exercise
                buf = io.BytesIO()
                with ZipFile(buf, "w") as archive:
                    for path in source.parents[1].rglob("*"):
                        if path.is_file():
                            archive.write(path, path.relative_to(source.parents[1]).as_posix())
                    installer = (SOURCE.parents[1] / "install_fr.py").read_bytes()
                    archive.writestr("install_fr.py", installer.replace(f"FLOW = {FLOW}".encode(), f"FLOW = {FLOW+1}".encode(), 1))
                exercise(home, "fr", buf.getvalue())
                latest = entry.read_bytes()
                with self.assertRaisesRegex(RuntimeError, "不降级"):
                    install(home, source)
                self.assertEqual(entry.read_bytes(), latest)
                entry.write_bytes(original)
                self.assertEqual(entry.read_bytes(), (v1 / "entry.md").read_bytes())
                entry.write_bytes(b"custom")
                with self.assertRaises(FileExistsError):
                    install(home, source)
                self.assertEqual(entry.read_bytes(), b"custom")


if __name__ == "__main__":
    unittest.main()

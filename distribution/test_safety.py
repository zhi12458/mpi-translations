"""Offline regression cases. Never touch a real vault, HOME or provider."""

import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parent / "app"))
import install
import mpi


class Sandbox(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.bundle = self.home / "versions/test"
        self.bundle.mkdir(parents=True)
        self.root = self.bundle / "runtime"
        self.ready = self.root / "MPI_PROVIDER_CHECK.json"
        self.enterContext(
            patch.multiple(
                install,
                HOME=self.home,
                HERE=self.bundle,
                ROOT=self.root,
                READY=self.ready,
            )
        )
        self.enterContext(patch.multiple(mpi, HERE=self.bundle, ROOT=self.root))
        self.enterContext(
            patch.dict("os.environ", CODEX_HOME=str(self.home / ".codex"))
        )
        self.vault = Mock()
        self.vault.get_password.return_value = "previous"
        self.enterContext(
            patch.dict(
                sys.modules,
                keyring=self.vault,
                credential_store=SimpleNamespace(policy=lambda: ("test", "demo")),
            )
        )
        self.enterContext(patch.object(install, "ask", return_value="dummy"))
        self.probe = self.enterContext(
            patch.object(
                install, "check_provider", return_value={"provider_ready": True}
            )
        )
        self.dest = self.home / ".agents/skills/mpi-translate/SKILL.md"
        (self.bundle / "entry.md").write_text(
            "<!-- MPI-DISTRIBUTION-v1 -->\n{ROOT} {PYTHON}"
        )

    def test_activated_key_management_precedes_translation(self):
        template = Path(__file__).parent / "app/entry.md"
        (self.bundle / "entry.md").write_bytes(template.read_bytes())
        install.activate()
        entry = self.dest.read_text(encoding="utf8")
        header, instructions = entry.split("\n---\n", 1)
        for request in ("幫我更換 API Key", "帮我更换 API Key",
                        "幫我檢查 API Key 是否有效", "帮我检查 API Key 是否有效"):
            self.assertIn(request, header)
        management, _ = instructions.split("## 翻譯任務", 1)
        self.assertIn(str(self.bundle), management)
        self.assertIn(sys.executable, management)
        for args in ("--status", "--check --confirm-online", "--replace --confirm-online"):
            self.assertIn(f"P -I -X utf8 -B R/mpi_keys.py en deepseek {args}", management)
        self.assertNotIn("mpi.py PROJECT start", management)
        self.assertNotIn("--confirm-public-smoke", management)
        self.vault.get_password.assert_not_called()
        self.probe.assert_not_called()

    def test_conflicts_before_network_or_key_change(self):
        for folder in (".agents", ".codex", "custom"):
            with self.subTest(folder=folder):
                dest = self.home / folder / "skills/mpi-translate/SKILL.md"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text("existing")
                with (
                    patch.dict("os.environ", CODEX_HOME=str(self.home / "custom")),
                    patch.object(install, "prepare") as prepare,
                    patch.object(
                        sys,
                        "argv",
                        ["install.py", "--confirm-public-smoke", "--replace-key"],
                    ),
                ):
                    with self.assertRaises(SystemExit):
                        install.main()
                    prepare.assert_not_called()
                    self.vault.get_password.assert_not_called()
                    self.probe.assert_not_called()
                self.assertEqual(dest.read_text(), "existing")
                dest.unlink()

    def test_activation_failure_rolls_back(self):
        for old in (None, "previous"):
            self.vault.get_password.return_value = old
            with (
                patch.object(install, "activate", side_effect=OSError("write failed")),
                self.assertRaises(OSError),
            ):
                install.connect(True)
            self.assertFalse(json.loads(self.ready.read_bytes())["provider_ready"])
            if old:
                self.vault.set_password.assert_called_with("test", "demo", old)
            else:
                self.vault.delete_password.assert_called_with("test", "demo")

    def test_owned_upgrade_keeps_previous_entry(self):
        self.dest.parent.mkdir(parents=True)
        old = b"<!-- MPI-DISTRIBUTION-v1 -->\nold"
        self.dest.write_bytes(old)
        install.connect()
        self.assertEqual((self.bundle / "previous-entry.md").read_bytes(), old)
        self.assertIn(str(self.bundle), self.dest.read_text())
        self.vault.set_password.assert_not_called()

    def test_incomplete_evidence_is_not_ready(self):
        mpi.save(self.ready, {"profile": install.PROFILE, "provider_ready": True})
        self.assertFalse(mpi.ready())
        self.ready.write_text("{")
        self.assertFalse(mpi.ready())

    def test_handout_list(self):
        folder = self.home / "output"
        folder.mkdir()
        review = folder / "審閱清單.txt"
        for text in (None, "  \n"):
            if text is not None:
                review.write_text(text)
            with self.assertRaises((OSError, ValueError)):
                mpi.review_list(self.home)
        review.write_text("無待審事項", encoding="utf-8")
        self.assertEqual(mpi.review_list(self.home), review)
        review.write_text("請核對術語。", encoding="utf-8")
        self.assertEqual(mpi.review_list(self.home), review)

    def test_provider_evidence(self):
        models = {
            role: {
                "provider": "deepseek",
                "model": name,
                "selector": "deepseek/" + name,
                "reasoning_effort": effort,
            }
            for role, name, effort in [
                ("source_analysis", "deepseek-v4-flash", "high"),
                ("bilingual_review", "deepseek-v4-pro", "max"),
            ]
        }
        lock = {"models": models, "smoke_policy": {"markers": {r: r for r in models}}}
        tool = self.home / "omp"
        tool.write_bytes(b"test")
        (self.bundle / "checksums.json").write_text("{}")
        attempt = self.root / "attempts" / "test"
        attempt.mkdir(parents=True)
        smoke = attempt / "smoke-test-report.json"
        fault = attempt / "fault.json"
        repos = [
            {"git_sha": x, "doctor": {"exit_code": 0, "report_sha256": "a" * 64}}
            for x in ("mpi", "toolkit")
        ]
        report = {
            "profile": install.PROFILE,
            "provider_ready": True,
            "release_ready": False,
            "checked_at": datetime.now(UTC).isoformat(),
            "omp": "19.8.10",
            "omp_sha256": install.digest(tool),
            "models": models,
            "smoke": str(smoke),
            "bundle": install.digest(self.bundle / "checksums.json"),
            "repositories": repos,
        }
        data = {
            "status": "PASS",
            "contains_private_content": False,
            "model_executions": [
                dict(role=r, exit_code=0, marker=r, **v) for r, v in models.items()
            ],
            "tool_executions": [
                {"label": l, "exit_code": 0}
                for l in (
                    "gen-bilingual",
                    "check-translation",
                    "dj2docx-target",
                    "check-docx-target",
                    "dj2docx-bilingual",
                    "check-docx-bilingual",
                )
            ],
        }
        faults = {
            "status": "PASS",
            "restored_installation_verified": True,
            "cases": [
                {"case": n, "blocked": True}
                for n in (
                    "missing_mpi_agents",
                    "wrong_mpi_origin",
                    "modified_scripts/check-translation.py",
                    "modified_terms-database/termlib.sqlite",
                )
            ],
        }

        def record():
            mpi.save(smoke, data)
            mpi.save(fault, faults)
            report.update(
                smoke_hash=install.digest(smoke), fault_hash=install.digest(fault)
            )
            mpi.save(attempt / "verified.json", report)
            mpi.save(self.ready, report)

        with (
            patch.object(
                install, "current_runtime", return_value=(lock, repos)
            ) as runtime,
            patch.object(install.shutil, "which", return_value=str(tool)),
        ):
            record()
            self.assertTrue(mpi.ready())
            for obj, key, value in [
                (report, "checked_at", "bad"),
                (report, "models", {}),
                (report, "release_ready", True),
                (report, "repositories", []),
                (data, "status", "FAIL"),
                (data, "model_executions", []),
                (data["model_executions"][0], "reasoning_effort", "low"),
                (data["model_executions"][1], "exit_code", 1),
                (data["tool_executions"][0], "exit_code", 1),
                (faults, "status", "FAIL"),
                (faults["cases"][0], "blocked", False),
            ]:
                with self.subTest(key=key), patch.dict(obj, {key: value}):
                    record()
                    self.assertFalse(mpi.ready())
            record()
            with patch.dict(repos[0], git_sha="different"):
                self.assertFalse(mpi.ready())
            runtime.side_effect = FileNotFoundError()
            self.assertFalse(mpi.ready())
            runtime.side_effect = None
            self.assertTrue(mpi.ready())
            smoke.write_text("{}")
            self.assertFalse(mpi.ready())


class Guide(unittest.TestCase):
    def test_package_binding_and_redaction(self):
        import hashlib

        from make_guide import make_guide, verified_build

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            test = d / "test"
            dist = test / "dist"
            dist.mkdir(parents=True)
            app = d / "app"
            app.mkdir()

            def sha(data):
                return hashlib.sha256(data).hexdigest()

            file = app / "entry.md"
            file.write_bytes(b"current")
            manifest = json.dumps({"entry.md": sha(file.read_bytes())}).encode()
            (app / "checksums.json").write_bytes(manifest)
            info = {
                "installer_sha256": sha(b"candidate"),
                "checksums_sha256": sha(manifest),
            }
            mpi.save(dist / "build-info.json", info)
            (dist / "mpi_setup.py").write_bytes(b"candidate")
            url = "https://gist.githubusercontent.com/" + "placeholder/raw/installer.py"
            (test / "installer.url").write_text(url)
            fetched = test / "fetched.py"
            fetched.write_bytes(b"old")
            with self.assertRaises(ValueError):
                make_guide(d)
            fetched.write_bytes(b"candidate")
            self.assertEqual(verified_build(d, app), info)
            file.write_bytes(b"modified")
            with self.assertRaises(ValueError):
                verified_build(d, app)
            make_guide(d)
            prompt = (d / "delivery/安裝提示詞.txt").read_text(encoding="utf-8")
            demo = (d / "media/demo.html").read_text(encoding="utf-8")
            for value in (url, info["installer_sha256"]):
                self.assertIn(value, prompt)
                self.assertNotIn(value, demo)
            (test / "installer.url").write_text(
                "https://example.invalid/raw/installer.py"
            )
            with self.assertRaises(ValueError):
                make_guide(d)

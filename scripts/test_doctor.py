"""Offline regression tests for Strategy C readiness failures."""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import doctor


class DoctorTests(unittest.TestCase):
    def check_report(self, *, lock=None, pointer="a" * 40, actual="a" * 40,
                     marker=" ", downstream='{"ok": true}', exit_code=0,
                     missing_doctor=False, missing_toolkit=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            toolkit = root / "toolkit"
            (root / "AGENTS.md").write_text("Project rules")
            (root / "strategy-c-release.json").write_text(
                lock if lock is not None else json.dumps({"toolkit_expected_sha": "a" * 40})
            )
            if not missing_toolkit:
                (toolkit / "scripts").mkdir(parents=True)
                (toolkit / "AGENTS.md").write_text("Toolkit rules")
                if not missing_doctor:
                    (toolkit / "scripts/doctor.py").write_text("# mock entrypoint")

            def run(*args, **kwargs):
                if args[:3] == ("git", "submodule", "status"):
                    output = f"{marker}{actual} toolkit\n"
                    code = 0
                elif args[:2] == ("git", "ls-tree"):
                    output = f"160000 commit {pointer}\ttoolkit\n"
                    code = 0
                else:
                    self.assertFalse(missing_doctor or missing_toolkit)
                    output, code = downstream, exit_code
                return subprocess.CompletedProcess(args, code, output, "")

            output = io.StringIO()
            with patch.object(doctor, "ROOT", root), patch.object(doctor, "TOOLKIT", toolkit), \
                 patch.object(doctor, "run", side_effect=run), \
                 patch("sys.argv", ["doctor.py", "--strategy-c", "--json"]), \
                 contextlib.redirect_stdout(output):
                code = doctor.main()
            report = json.loads(output.getvalue())
            self.assertEqual(code, 0 if report["ok"] else 1)
            return report

    def test_matching_release_and_successful_toolkit(self):
        self.assertTrue(self.check_report()["ok"])

    def test_drift_from_parent_pointer(self):
        self.assertFalse(self.check_report(actual="b" * 40, marker="+")["ok"])

    def test_matching_checkout_cannot_override_release_lock(self):
        report = self.check_report(pointer="b" * 40, actual="b" * 40)
        checks = {check["name"]: check for check in report["checks"]}
        self.assertTrue(checks["toolkit-submodule-pointer"]["ok"])
        self.assertFalse(checks["toolkit-release-pointer"]["ok"])

    def test_uninitialized_submodule(self):
        self.assertFalse(self.check_report(marker="-", missing_toolkit=True)["ok"])

    def test_missing_doctor_is_structured_failure(self):
        report = self.check_report(missing_doctor=True)
        check = next(c for c in report["checks"] if c["name"] == "toolkit-doctor")
        self.assertFalse(check["ok"])
        self.assertIn("missing", check["error"])

    def test_invalid_release_locks_fail(self):
        for value in ("broken JSON", "[]", "{}", '{"toolkit_expected_sha": 123}'):
            with self.subTest(lock=value):
                self.assertFalse(self.check_report(lock=value)["ok"])

    def test_zero_exit_without_valid_success_report_fails(self):
        for output in ('{"ok": false}', "[]", "{}", "bad JSON", '{"ok": 1}'):
            with self.subTest(output=output):
                self.assertFalse(self.check_report(downstream=output)["ok"])

    def test_failed_exit_cannot_claim_success(self):
        self.assertFalse(self.check_report(exit_code=1)["ok"])


if __name__ == "__main__":
    unittest.main()

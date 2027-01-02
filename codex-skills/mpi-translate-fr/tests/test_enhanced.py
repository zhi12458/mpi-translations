import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import SAMPLE, setup
from panel_fr import reconcile
from review_fr import bind, enhanced, materials, packet, reader_ratings, record, version_data, with_back
from source_fr import digest, frozen, read, write


class EnhancedFrenchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        legacy = setup(root)
        self.assertFalse(enhanced(legacy))
        self.job = root / "new"
        subprocess.run([sys.executable, "-B", str(Path(__file__).parents[1] / "scripts/workflow.py"),
                        "freeze", root / "窗边听雨.txt", root / "blocks.json", self.job],
                       check=True, capture_output=True)
        self.assertTrue(enhanced(self.job))
        notes = dict(read(legacy / "analysis.json"), source_sha256=frozen(self.job)["source_sha256"])
        write(self.job / "analysis.json", notes)
        write(self.job / "basis.json", dict(read(legacy / "basis.json"), paired_review=True, edit_review=True))
        self.translation = dict(read(root / "translation.json"), analysis_sha256=digest(notes))
        for v in ("draft", "v1"):
            bind(self.job, v, self.translation)
        self.ids = version_data(self.job, "v1")["scope"]["paragraphs"]

    def test_only_polish_gets_style_instructions(self):
        rules = (Path(__file__).parents[1] / "references/polish.md").read_text(encoding="utf-8")
        self.assertEqual([line[:3] for line in rules.splitlines() if line.startswith("R")],
                         ["R01", "R02", "R03", "R04", "R07", "R08", "R09", "R10"])
        for role, version in (("draft", None), ("polish", "draft"), ("bilingual", "v1"),
                              ("back", "v1"), ("recheck", "v1")):
            path = self.job / role / "packet"
            packet(self.job, role, path, version)
            extra = path / "polish.md"
            self.assertEqual(extra.exists(), role == "polish")
            if extra.exists():
                self.assertEqual(extra.read_text(encoding="utf-8"), rules)
            self.assertNotIn("R01 ", (path / "input.json").read_text(encoding="utf-8"))

    def seal(self, name, runtime=None):
        path = self.job / "v1" / name
        role = "recheck" if name == "second" else name
        v = None if role == "draft" else "v1"
        packet(self.job, role, path, v)
        ds = name.startswith("ds_")
        output = [r[3] for r in SAMPLE] if name.endswith("back") else dict(coverage=self.ids, issues=[])
        write(path / "response.json", self.translation if not v else output)
        identity = dict(provider="deepseek" if ds else "openai", mode="simulation", session=name,
                        model="deepseek-v4-pro" if ds else "gpt-6.3-astra", effort="max" if ds else "medium",
                        settings={"runtime": runtime or ("omp" if ds else "codex")})
        record(self.job, path, identity, v)

    def test_version_independent_roles(self):
        from review_fr import check_runtime
        for role, runtime in (("draft", "codex"), ("polish", "codex"), ("back", "codex"),
                              ("recheck", "codex"), ("general", "codex")):
            for model, effort in (("gpt-next", "high"), ("another-openai-id", "low")):
                identity = dict(provider="openai", model=model, effort=effort,
                                settings=dict(runtime=runtime, requested_model=model,
                                              requested_effort=effort, omp_version="any"))
                check_runtime(self.job, role, identity)
                for bad in (dict(model="other"), dict(effort=""), dict(provider="other")):
                    with self.assertRaises(ValueError):
                        check_runtime(self.job, role, dict(identity, **bad))
        with self.assertRaises(ValueError):
            check_runtime(self.job, "source", dict(provider="deepseek", model="other",
                          effort="high", settings={"runtime": "direct"}))

    def test_deepseek_only_approved_bound_packets(self):
        from review_fr import send_deepseek
        import omp_fr
        import credentials_fr
        with patch.object(omp_fr, "runtime", return_value=("omp", "future")), patch.object(
                credentials_fr, "lookup", return_value="fixture"), patch.object(omp_fr, "deepseek") as call:
            for role in ("source", "source_check", "ds_back", "ds_bilingual", "draft"):
                d = self.job / "requests" / role
                v = "v1" if role.startswith("ds_") else None
                packet(self.job, role, d, v)
                (d / "instruction.txt").write_text("fixture", encoding="utf-8")
                with self.assertRaises(ValueError):
                    send_deepseek(self.job, d, v)
                before = call.call_count
                if role == "draft":
                    with self.assertRaises(ValueError):
                        send_deepseek(self.job, d, confirmed=True)
                    self.assertEqual(call.call_count, before)
                    continue
                result = dict(texte=[r[3] for r in SAMPLE]) if role == "ds_back" else dict(coverage=self.ids, issues=[])
                call.return_value = result, "test-" + role, {}
                send_deepseek(self.job, d, v, confirmed=True)
                identity = read(d / "receipt.json")["identity"]
                self.assertEqual((identity["provider"], identity["settings"]["runtime"]), ("deepseek", "omp"))
                self.assertEqual(identity["model"], "deepseek-flash" if role == "source" else "deepseek-v4-pro")
                with self.assertRaises(ValueError):
                    send_deepseek(self.job, d, v, confirmed=True)
                self.assertEqual(call.call_count, before + 1)

    def test_two_back_translations_alone_do_not_clear_delivery(self):
        from workflow import verify_production
        for role in ("back", "ds_back"):
            self.seal(role)
        with self.assertRaises(FileNotFoundError):
            verify_production(self.job, "v1")

    def test_verify_production_requires_observed_and_cleared_feedback(self):
        import workflow
        with patch.object(workflow, "audit") as audit, patch.object(workflow, "feedback") as feedback:
            audit.return_value = [{"identity": {"mode": "simulation"}}] * 12
            with self.assertRaisesRegex(ValueError, "模拟"):
                workflow.verify_production(self.job, "v1")
            self.assertTrue(audit.call_args.kwargs["require_all"])
            self.assertEqual(len(audit.call_args.args[1]), 12)
            for file in ["comparison.json", "feedback-decisions.json"]:
                write(self.job / "v1" / file, {})
            audit.return_value = [{"identity": {"mode": "observed"}}] * 12
            feedback.return_value = {"feedback_clear": False}
            with self.assertRaisesRegex(ValueError, "试读"):
                workflow.verify_production(self.job, "v1")
            feedback.return_value = {"feedback_clear": True, "target_sha256": "this-version"}
            self.assertEqual(workflow.verify_production(self.job, "v1")["sessions"], 12)

    def test_no_fallback(self):
        with self.assertRaisesRegex(ValueError, "执行方式"):
            self.seal("draft", "omp")
        with self.assertRaisesRegex(ValueError, "执行方式"):
            self.seal("ds_back", "direct")

    def test_blind_panel(self):
        for name in ("bilingual", "recheck", "second", "ds_bilingual", "back"):
            self.seal(name)
        with self.assertRaises(FileNotFoundError):
            reconcile(self.job, "v1")
        self.seal("ds_back")
        self.assertEqual(set(materials(self.job, "ds_back", "v1")[0]), {"texte"})
        rows, target, sample = with_back(self.job, "v1", self.job / "v1/back")
        self.assertTrue(sample)
        self.assertIn("\nDeepSeek　", rows[0]["back"])
        from word_fr import export_docs, verify_docs
        folder = self.job / "word"
        export_docs(folder, rows, target, sample=True)
        verify_docs(folder, rows, target, sample=True)
        report = reconcile(self.job, "v1")
        self.assertIn("deepseek", report["reports"])
        decisions = dict(binding_sha256=report["binding_sha256"], items={})
        with self.assertRaisesRegex(ValueError, "逐段"):
            reconcile(self.job, "v1", decisions)
        decisions["back_checks"] = dict.fromkeys(self.ids, "模拟核对")
        with self.assertRaisesRegex(ValueError, "edits"):
            reconcile(self.job, "v1", decisions)
        decisions["edits"] = []
        self.assertFalse(reconcile(self.job, "v1", decisions)["panel_clear"])

    def test_no_implicit_edit_opt_out(self):
        basis = self.job / "basis.json"
        params = read(basis)
        del params["edit_review"]
        basis.unlink()
        write(basis, params)
        with self.assertRaisesRegex(ValueError, "edit_review"):
            bind(self.job, "v2", self.translation)

    def test_dual_back_requires_both_records_and_matching_role(self):
        self.seal("back")
        folder = self.job / "v1"
        with self.assertRaises(FileNotFoundError):
            with_back(self.job, "v1", folder / "back")
        self.seal("ds_back")
        with self.assertRaisesRegex(ValueError, "本版 back"):
            with_back(self.job, "v1", folder / "ds_back")
        (folder / "ds_back/response.json").write_text('["changed"]', encoding="utf-8")
        with self.assertRaises(ValueError):
            with_back(self.job, "v1", folder / "back")

    def test_ratings_use_block_positions_not_dimension_numbers(self):
        blocks = [{"id": "P001"}, {"id": "P002"}]
        ratings = [dict(position=2, score=4, evidence="Une légère hésitation.") for _ in range(5)]
        output = dict(ratings=ratings)
        result = reader_ratings(output, blocks)
        self.assertEqual(result["points"], 20)
        self.assertEqual({r["location"] for r in result["ratings"].values()}, {"P002"})
        for value in (5, 0, True, "1"):
            ratings[-1]["position"] = value
            with self.assertRaisesRegex(ValueError, "块号"):
                reader_ratings(output, blocks)
        ratings.pop()
        with self.assertRaisesRegex(ValueError, "五项"):
            reader_ratings(output, blocks)

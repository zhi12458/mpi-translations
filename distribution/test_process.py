"""Offline handoff checks. All samples live below one throwaway task."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / "app"))
import mpi


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.task = Path(tmp.name).resolve()
        self.files = {"英文版.xmind": "file-hash"}
        self.source = dict(route_hint="map", sha256="frozen")
        self.manifest = dict(kind="map", source_sha256="frozen", files=self.files)
        for name in ("target", "layout", "adjudication"):
            self.artifact(name, name + ".txt", name)
        for role in ("general", "dharma"):
            self.artifact(role, role + ".txt", role)
            self.manifest[role].update(session=role, target_sha256=self.manifest["target"]["sha256"],
                                       blockers=0, unresolved=0)
        for name in ("source_analysis", "bilingual_first", "bilingual_second", "regression"):
            prefix = "review/" + name + "/"
            hashes = {}
            for key, file in (("prompt", "input"), ("output", "output")):
                p = self.task / prefix / (file + ".txt")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(file + name)
                hashes[key + "_sha256"] = mpi.digest(p)
            self.artifact(name, prefix + "receipt.json", json.dumps(dict(
                hashes, provider="deepseek", exit_code=0, receipt_id=name,
                task_source_sha256="frozen", prompt_path=str(self.task / prefix / "input.txt"),
                output_path=str(self.task / prefix / "output.txt"),
                role=name if name == "source_analysis" else "bilingual_review",
                usage={"actual_model_invocations": 1})))

    def artifact(self, name, rel, content):
        f = self.task / rel
        f.write_text(content)
        self.manifest[name] = dict(path=rel, sha256=mpi.digest(f))

    def check(self):
        mpi.save(self.task / "source.json", self.source)
        mpi.save(self.task / "build/handoff.json", self.manifest)
        return mpi.check_process(self.task, self.manifest["kind"], self.files)

    def test_no_review_no_handoff(self):
        mpi.save(self.task / "source.json", self.source)
        with self.assertRaisesRegex(ValueError, "暫停交付"):
            mpi.check_process(self.task, "map", self.files)
        with self.assertRaisesRegex(ValueError, "專項"):
            mpi.check_process(self.task, "slides", self.files)

    def test_missing_or_reused_round(self):
        self.assertTrue(self.check())
        del self.manifest["bilingual_second"]
        with self.assertRaisesRegex(ValueError, "bilingual_second"):
            self.check()
        self.manifest["bilingual_second"] = self.manifest["bilingual_first"]
        with self.assertRaisesRegex(ValueError, "重複"):
            self.check()

    def test_stale_results(self):
        self.manifest["files"] = {"英文版.xmind": "old"}
        with self.assertRaisesRegex(ValueError, "不符"):
            self.check()
        self.manifest["files"] = self.files
        (self.task / "review/regression/output.txt").write_text("stale")
        with self.assertRaisesRegex(ValueError, "regression"):
            self.check()

    def test_independent_final_readers(self):
        orig = self.manifest["general"]
        for invalid in (dict(session="dharma"), dict(blockers=1), dict(unresolved=1),
                        dict(target_sha256="wrong version")):
            self.manifest["general"] = dict(orig, **invalid)
            with self.assertRaisesRegex(ValueError, "讀者"):
                self.check()

    def test_existing_article_validator_must_pass(self):
        self.source["route_hint"] = self.manifest["kind"] = "article"
        self.artifact("target", "target.dj", "example")
        with patch.object(mpi.subprocess, "run") as run:
            run.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, "validate_semantic_segmentation"):
                self.check()
            run.return_value.returncode = 0
            run.return_value.stdout = json.dumps(dict(status="PASS", source_sha256="source",
                target_sha256=self.manifest["target"]["sha256"], final_reader_actionable_findings={"a": 0}))
            self.assertTrue(self.check())
            self.assertTrue(str(run.call_args.args[0][5]).endswith("validate_reader_gate.py"))

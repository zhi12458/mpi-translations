"""Offline checks using synthetic texts only."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import setup
from mitra_diff import check
from review_fr import bind, version_data
from source_fr import read, write

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/mitra_diff.py"


class MitraDiff(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = setup(self.root)
        self.base = version_data(self.job, "v1")
        self.translation = read(self.root / "translation.json")
        self.entry = dict(ids=["P006.1"], zh="雨点落在玻璃上。", before="frappent",
                          after="tombent sur", mitra="Les gouttes tombent sur la vitre.",
                          quote="tombent sur", decision="adopt", reason="落在没有强调冲击。")

    def candidate(self, *entries):
        return dict(source_sha256=self.base["source_sha256"],
                    base_target_sha256=self.base["scope"]["target_sha256"],
                    candidate_target_sha256=bind(self.job, "v2", self.translation),
                    entries=list(entries))

    def test_multiple_edits_and_rejection_out_of_order(self):
        self.translation["groups"][5]["fr"] = (
            "Les gouttes de pluie tombent sur la vitre et tout est très calme dans la pièce.")
        partial = dict(ids=["P006.2"], zh="屋里很安静。", before="la pièce est très calme",
                       after="tout est très calme dans la pièce", decision="partial",
                       mitra="À l’intérieur, le silence règne.", quote="À l’intérieur",
                       reason="借鉴地点状语，保留原句的程度。")
        keep = dict(self.entry, ids=["P006.1", "P006.2"], zh="雨点落在玻璃上。屋里很安静。",
                    before="la vitre", after="la vitre", mitra="la fenêtre", quote="la fenêtre",
                    decision="reject", reason="这里指玻璃。")
        log = self.candidate(partial, keep, self.entry)
        result = check(self.job, "v1", "v2", log)
        self.assertEqual(result["decisions"], {"partial": 1, "reject": 1, "adopt": 1})
        self.assertEqual(result["entries"], 3)

    def test_independent_edit_and_decision_consistency(self):
        group = self.translation["groups"][5]
        group["fr"] = group["fr"].replace("frappent", "touchent")
        entry = dict(self.entry, after="touchent", decision="independent", reason="据落在另改。")
        log = self.candidate(entry)
        check(self.job, "v1", "v2", log)
        for bad in ("reject", "adopt", "other"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(self.job, "v1", "v2", dict(log, entries=[dict(entry, decision=bad)]))

    def test_unchanged_versions_cli_read_only_and_duplicate_json_fields(self):
        keep = dict(self.entry, decision="reject", after="frappent")
        log = self.candidate(keep)
        path = self.root / "log.json"
        write(path, log)
        cmd = [sys.executable, "-B", SCRIPT, self.job, "v1", "v2", path]
        snapshot = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        done = subprocess.run(cmd, text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(done.stdout)["decisions"], {"reject": 1})
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, snapshot)
        path.write_text('{"entries":[],' + path.read_text()[1:])
        failed = subprocess.run(cmd, text=True, capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("重复字段", failed.stderr)

    def test_binding_and_exact_evidence(self):
        group = self.translation["groups"][5]
        group["fr"] = group["fr"].replace("frappent", "tombent sur")
        log = self.candidate(self.entry)
        for key in ("source_sha256", "base_target_sha256", "candidate_target_sha256", "entries"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(self.job, "v1", "v2", {**log, key: [] if key == "entries" else "stale"})
        for field in ({"ids": ["P006.2"]}, {"ids": ["P006.1", "P006.1"]},
                      {"ids": ["P005.2", "P006.1"], "zh": "先别急着出门。雨点落在玻璃上。"},
                      {"zh": "雨点落在玻璃上"}, {"reason": "  "}, {"before": "absent"},
                      {"after": "absent"}, {"mitra": "autre chose"}, {"quote": "tombent"},
                      {"decision": "partial"}, {"decision": "independent"},
                      {"mitra": "tombent sur, tombent sur"}):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(self.job, "v1", "v2", dict(log, entries=[{**self.entry, **field}]))

    def test_reject_cannot_hide_changes_in_same_or_other_paragraph(self):
        self.translation["groups"][5]["fr"] = "Les gouttes de pluie frappent la vitre."
        self.translation["groups"][9]["fr"] = "[1] Un seul mot suffit."
        log = self.candidate(dict(self.entry, decision="reject", after="frappent"))
        with self.assertRaisesRegex(ValueError, "P006"):
            check(self.job, "v1", "v2", log)
        log["entries"] = [dict(self.entry, decision="independent",
                               before="la vitre et la pièce est très calme.", after="la vitre.")]
        with self.assertRaisesRegex(ValueError, "P010"):
            check(self.job, "v1", "v2", log)

    def test_ambiguous_and_overlapping_anchors(self):
        log = self.candidate()
        keep = dict(self.entry, decision="reject", after="frappent")
        for entries in ([dict(keep, before="la ", after="la ")],
                        [keep, dict(keep, before="frappent la vitre", after="frappent la vitre")],
                        [dict(keep, decision="partial")], [dict(keep, decision="independent")]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                check(self.job, "v1", "v2", dict(log, entries=entries))

    def test_candidate_anchor_must_be_unique_even_when_replay_matches(self):
        group = self.translation["groups"][5]
        group["fr"] = group["fr"].replace("frappent", "calme")
        log = self.candidate(dict(self.entry, after="calme", mitra="calme", quote="calme"))
        with self.assertRaises(ValueError):
            check(self.job, "v1", "v2", log)

    def test_moving_boundary_is_not_a_change(self):
        first = dict(self.entry, before="frappent", after="frappent la",
                     quote="frappent la", mitra="frappent la vitre")
        second = dict(self.entry, before=" la vitre", after=" vitre",
                      quote=" vitre", mitra="la vitre")
        log = self.candidate(first, second)
        with self.assertRaisesRegex(ValueError, "P006"):
            check(self.job, "v1", "v2", log)

    def test_undocumented_change_before_an_exact_edit(self):
        self.translation["groups"][5]["fr"] = (
            "Les gouttes tombent sur la vitre et la pièce est très calme.")
        log = self.candidate(self.entry)
        with self.assertRaisesRegex(ValueError, "P006"):
            check(self.job, "v1", "v2", log)

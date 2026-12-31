from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from comparison_fr import polish_changes, polish_diff


class EditUnits(unittest.TestCase):
    def setUp(self):
        self.a = dict(source_sha256="s", basis_sha256="b",
                      rows=[dict(id="P024", zh="灯。再看。", fr="La lampe du cœur. Voyez, encore.")])
        self.b = deepcopy(self.a)
        self.b["rows"][0]["fr"] = "La lampe de l’esprit. Voyez. Encore."
        self.sheet = polish_diff(self.a, self.b)
        self.row = self.sheet[0]

    def fill(self):
        for part in self.row["changes"]:
            part.update(gain="停顿清晰", scope="留意所指", verdict="保留修改")
        self.row["changes"][0].update(verdict="待核", gain="意象待核")

    def check(self):
        return polish_changes(self.a, self.b, self.sheet)

    def test_separate_decisions_and_omission(self):
        self.fill()
        self.assertGreaterEqual(len(self.row["changes"]), 2)
        result = self.check()
        self.assertEqual(result["pending"], ["P024"])
        self.assertEqual(result["pending_parts"], {"P024": [1]})
        self.row["changes"].pop(0)
        with self.assertRaisesRegex(ValueError, "漏"):
            self.check()

    def test_group_related_and_reject_duplicate(self):
        self.fill()
        parts = self.row["changes"]
        parts[0]["parts"] = list(range(1, len(parts) + 1))
        parts[0].update(before=self.row["before"], after=self.row["after"], verdict="保留修改")
        with self.assertRaisesRegex(ValueError, "重复"):
            self.check()
        del parts[1:]
        self.assertFalse(self.check()["pending"])

    def test_wrong_location_and_version(self):
        self.fill()
        first = self.row["changes"][0]
        old = first["before"]
        first["before"] = "Voyez"
        with self.assertRaisesRegex(ValueError, "引文"):
            self.check()
        first["before"] = old
        self.b["rows"][0]["fr"] += " Oui."
        with self.assertRaisesRegex(ValueError, "版本"):
            self.check()

    def test_legacy_without_multi_evidence(self):
        self.sheet[:] = [dict(id="P024", zh="灯", before="lampe", after="lampe",
                              scope="义同", gain="自然", verdict="保留修改")]
        result = self.check()
        self.assertEqual(result["paragraph_only"], ["P024"])
        self.assertEqual(result["pending"], ["P024"])

    def test_insertion_deletion_and_blank_lines(self):
        for left, right in (("a b", "a b !"), ("a b !", "a b"), ("a b", "a\nb")):
            self.a["rows"][0]["fr"], self.b["rows"][0]["fr"] = left, right
            note = polish_diff(self.a, self.b)[0]
            note.update(scope="无", gain="停顿", verdict="保留修改")
            self.assertEqual(polish_changes(self.a, self.b, [note])["pending"], [])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp)/s for s in ("a", "b", "c")]
            for path, data in zip(paths, [self.a, self.b]):
                path.write_text(json.dumps(data))
            cmd = [sys.executable, "-B", str(SCRIPTS/"workflow.py")]
            raw = subprocess.check_output([*cmd, "polish-diff", *paths[:2]])
            self.assertEqual(json.loads(raw), self.sheet)
            self.fill()
            paths[2].write_text(json.dumps(self.sheet))
            result = json.loads(subprocess.check_output([*cmd, "polish-check", *paths]))
            self.assertEqual(result["pending_parts"]["P024"], [1])

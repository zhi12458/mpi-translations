import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mpi_update as flow


def fixture(key, lang, seq, body):
    url = ("https://github.com/zhi12458/mpi-translations/releases/download/fr-test/mpi-fr-setup.zip"
           if lang == "fr" else "https://gist.githubusercontent.com/zhi12458/abcdef/raw/def/mpi_setup.py"
           if lang == "en" else "https://gist.githubusercontent.com/zhi12458/abcdef/raw/def/mpi_ja_setup.py")
    release = dict(language=lang, sequence=seq, channel="stable", url=url,
                   sha256=hashlib.sha256(body).hexdigest())
    return flow.canonical(dict(release=release, signature=key.sign(flow.canonical(release)).hex()))


class TestUpdate(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.dest = self.home / ".agents/skills/mpi-translate-fr/SKILL.md"
        self.dest.parent.mkdir(parents=True)
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(flow, "PUBLIC", self.key.public_key().public_bytes_raw().hex()))
        self.fetch = self.enterContext(patch.object(flow, "fetch"))
        self.install(1)

    def install(self, n):
        v = self.home / f".mpi-fr/v-{n}"
        (v / flow.PY).parent.mkdir(parents=True)
        (v / flow.PY).touch()
        (v / "flow.json").write_text(json.dumps(dict(sequence=n)))
        (v / "entry.md").write_text(f"flow-{n}")
        (v / "id").write_text(str(n))
        self.dest.write_text(f"flow-{n}")

    def start(self, task):
        return flow.resolve("fr", self.home / task, home=self.home)

    def test_update_resume_and_no_downgrade(self):
        self.fetch.return_value = fixture(self.key, "fr", 1, b"x")
        self.assertEqual(self.start("first")["status"], "current")
        self.fetch.return_value = fixture(self.key, "fr", 2, b"x")
        with patch.object(flow, "apply", side_effect=lambda *_: self.install(2)):
            self.assertEqual(self.start("second")["status"], "updated")
        self.fetch.reset_mock()
        self.assertEqual(self.start("first")["sequence"], 1)
        self.assertEqual(self.start("second")["sequence"], 2)
        self.fetch.assert_not_called()
        self.fetch.return_value = fixture(self.key, "fr", 1, b"x")
        self.assertEqual(self.start("third")["sequence"], 2)

    def test_damaged_package_wrong_language_signature_and_offline(self):
        valid = fixture(self.key, "fr", 2, b"good")
        bad = valid.replace(b'"sequence":2', b'"sequence":3')
        cases = [[bad], [valid, b"corrupt"], [fixture(self.key, "ja", 2, b"x")], [OSError()]]
        with patch.object(flow.subprocess, "run") as run:
            for i, values in enumerate(cases):
                self.fetch.side_effect = values
                result = self.start(str(i))
                self.assertEqual(result["sequence"], 1)
                self.assertTrue(result["status"].startswith("fallback"))
            run.assert_not_called()

    def test_concurrent_check(self):
        def overlap(url, limit):
            self.assertEqual(self.start("parallel")["status"], "fallback: busy")
            return fixture(self.key, "fr", 1, b"x")
        self.fetch.side_effect = overlap
        self.assertEqual(self.start("regular")["status"], "current")

    def test_failed_switch_restores_entry(self):
        self.fetch.return_value = fixture(self.key, "fr", 2, b"x")
        def fail(*args):
            self.install(2)
            raise RuntimeError()
        with patch.object(flow, "apply", side_effect=fail):
            self.assertEqual(self.start("failed")["sequence"], 1)
        self.assertEqual(self.dest.read_text(), "flow-1")

    def test_legacy_custom_and_missing_pins(self):
        (self.home / "legacy/work").mkdir(parents=True)
        self.assertEqual(self.start("legacy")["status"], "legacy")
        self.dest.write_text("custom")
        with self.assertRaises(ValueError):
            self.start("custom")
        self.assertEqual(self.dest.read_text(), "custom")
        self.fetch.assert_not_called()
        self.dest.write_text("flow-1")
        self.fetch.return_value = fixture(self.key, "fr", 1, b"x")
        self.start("pinned")
        (self.home / ".mpi-fr/v-1/id").write_text("different")
        with self.assertRaises(ValueError):
            self.start("pinned")


def exercise(home, lang, body):
    """Run a real upgrade in the installation tests with an offline test signing key."""
    key = Ed25519PrivateKey.generate()
    base = home / (".mpi-" + lang)
    seq = flow.sequence(flow.active(base, home / f".agents/skills/mpi-translate-{lang}/SKILL.md"))
    body = body.replace(f"FLOW = {seq}".encode(), f"FLOW = {seq+1}".encode(), 1)
    old = home / "old-task"
    new = home / "new-task"
    with patch.object(flow, "PUBLIC", key.public_key().public_bytes_raw().hex()), patch.object(
            flow, "fetch", side_effect=[fixture(key, lang, seq, body), fixture(key, lang, seq+1, body), body]) as fetch:
        prior = flow.resolve(lang, old, home=home)
        result = flow.resolve(lang, new, home=home)
        assert result["status"] == "updated", result
        assert result["entry"] != prior["entry"] and result["sequence"] == seq+1
        assert flow.resolve(lang, old, home=home)["entry"] == prior["entry"]
        assert flow.resolve(lang, new, home=home)["entry"] == result["entry"]
        assert fetch.call_count == 3
        assert (home / f".agents/skills/mpi-translate-{lang}/SKILL.md").read_bytes() == Path(result["entry"]).read_bytes()
    print(lang, "verified signed upgrade and offline task resumption")

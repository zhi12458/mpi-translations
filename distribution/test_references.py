import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "distribution/app"))
import mpi_refs as refs


class References(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rev = "1" * 40
        self.remote = {}
        network = patch.object(refs, "read_url", side_effect=self.fetch)
        self.reader = network.start()
        self.addCleanup(network.stop)

    def fetch(self, url):
        if url.endswith("/git/ref/heads/main"):
            return json.dumps({"object": {"sha": self.rev}}).encode()
        if url.startswith(refs.RAW):
            return self.remote[unquote(url.split(self.rev + "/")[1])]
        return json.dumps([
            dict(path=name, type="file", sha=hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest())
            for name, data in self.remote.items()
        ]).encode()

    def setup_language(self, lang):
        self.lang = lang
        self.base = ROOT / refs.paths(lang)
        self.remote = {refs.paths(lang) + "/" + name: (self.base / name).read_bytes()
                       for name in refs.FILES[lang]}
        self.script = str(ROOT / "codex-skills" / ("mpi-translate-" + lang) / "scripts")

    def pin(self, task):
        with patch.object(sys, "path", [self.script, *sys.path]):
            return refs.pin(self.lang, self.root / self.lang / task, self.base,
                            self.root / "cache" / self.lang)

    def test_new_resume_offline_and_corruption(self):
        for lang in ("ja", "fr", "en"):
            with self.subTest(lang=lang):
                self.setup_language(lang)
                self.reader.side_effect = OSError
                self.assertEqual(self.pin("first-offline")["commit"], "bundled")
                self.reader.side_effect = self.fetch
                self.rev = "1" * 40
                first = self.pin("original")
                self.rev = "2" * 40
                key = list(self.remote)[-1]
                self.remote[key] += b"\n"
                second = self.pin("new")
                self.assertEqual(second["status"], "updated")
                self.assertNotEqual(first["sha256"], second["sha256"])
                self.reader.reset_mock()
                self.assertEqual(self.pin("original")["sha256"], first["sha256"])
                self.reader.assert_not_called()
                self.reader.side_effect = OSError
                self.assertEqual(self.pin("offline")["sha256"], second["sha256"])
                (Path(first["directory"]) / refs.FILES[lang][-1]).write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    self.pin("original")

    def test_incompatible_handbook_preserves_prior_pair(self):
        for lang in ("ja", "fr"):
            self.setup_language(lang)
            self.reader.side_effect = self.fetch
            self.rev = "3" * 40
            stable = self.pin("old")
            self.rev = "4" * 40
            self.remote[next(iter(self.remote))] += b"unexpected"
            with self.assertRaisesRegex(ValueError, "评分"):
                self.pin("bad")
            self.reader.side_effect = OSError
            self.assertEqual(self.pin("offline")["commit"], stable["commit"])

    def test_declared_compatible_handbook_updates_only_new_tasks(self):
        for lang in ("ja", "fr"):
            self.setup_language(lang)
            self.rev = "6" * 40
            old = self.pin("first")
            key = next(iter(self.remote))
            original = refs.digest(self.remote[key])
            self.remote[key] += b"\n"
            self.rev = "7" * 40
            self.remote["distribution/handbooks.json"] = json.dumps({
                lang: {"manual": refs.digest(self.remote[key]), "rubric": original}
            }).encode()
            updated = self.pin("second")
            self.assertEqual(updated["rubric"], original)
            self.assertNotEqual(updated["sha256"], old["sha256"])
            self.assertEqual(self.pin("first")["sha256"], old["sha256"])

    def test_quota_uses_verified_public_index(self):
        self.setup_language("ja")
        def limited(url):
            if url.endswith("/reference-index.json"):
                return (ROOT / "distribution/reference-index.json").read_bytes()
            raise refs.HTTPError(url, 403, "limit", {}, None)
        self.reader.side_effect = limited
        self.assertIn("备用清单已核对", self.pin("limited")["status"])

    def test_mismatched_download_does_not_replace_cache(self):
        self.setup_language("ja")
        before = self.pin("old")
        self.rev = "5" * 40
        self.remote[list(self.remote)[1]] += b"\n"
        self.reader.side_effect = lambda url: b"broken" if url.startswith(refs.RAW) else self.fetch(url)
        result = self.pin("new")
        self.assertEqual(before["commit"], result["commit"])
        self.assertIn("远端未确认", result["status"])

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document

import mpi_formats as bridge
import mpi_sample


class FormatBridge(unittest.TestCase):
    def test_all_formats(self):
        for language in ("en", "ja", "fr"):
            with self.subTest(lang=language), TemporaryDirectory() as tmp:
                mpi_sample.check(language, Path(tmp))

    def test_kept_id_order_and_frozen_source(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "原件.docx"
            doc = Document()
            for text in ("MPI", "甲", "乙"):
                doc.add_paragraph(text)
            doc.save(source)
            key = bridge.mpi_handout.extract(source)[0]["id"]
            work = root / "準備"
            blocks = bridge.prepare("fr", source, work, {key: "unchanged"})
            self.assertEqual([b["zh"] for b in blocks], ["甲", "乙"])
            for b in blocks:
                b["fr"] = "Test"
            target = root / "target.json"
            bridge.save(target, list(reversed(blocks)))
            with self.assertRaises(ValueError):
                bridge.render(work, target, root / "wrong")
            valid = root / "correct.json"
            bridge.save(valid, blocks)
            bridge.render(work, valid, root / "good")
            with self.assertRaises(FileExistsError):
                bridge.render(work, valid, root / "good")
            (work / "original.docx").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                bridge.render(work, valid, root / "changed")

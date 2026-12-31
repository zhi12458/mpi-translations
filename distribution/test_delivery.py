import base64
import hashlib
import io
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from docx import Document

sys.path.insert(0, str(Path(__file__).parent / "app"))
import install
import mpi

import bootstrap


class Delivery(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a = self.root / "範例 甲"
        self.b = self.root / "範例 乙"
        self.a.mkdir()
        self.b.mkdir()
        self.p = patch.object(mpi, "HERE", self.root / "versions" / "sample")
        self.p.start()
        self.addCleanup(self.p.stop)

    def doc(self, body):
        d = Document()
        d.add_paragraph(body)
        f = self.a / "測試.docx"
        d.save(f)
        return f

    def test_route(self):
        for text, expected in [
            ("生活中的正念。", "article"),
            ("【學習要求】\n觀察。\n【思考題】\n如何？", "handout"),
            ("思考题\n你会怎么做？", "handout"),
            ("第一課", "inspect"),
        ]:
            self.assertEqual(mpi.classify(self.doc(text)), expected)

    def test_scope(self):
        with self.assertRaises(ValueError):
            mpi.start(self.b, self.doc("正文。"))
        self.assertFalse(mpi.permitted(self.a))
        mpi.save(mpi.permit_path(self.a), {"scope": mpi.scope(self.a)})
        self.assertTrue(mpi.permitted(self.a))
        self.assertFalse(mpi.permitted(self.b))
        self.a.rename(self.root / "舊")
        self.a.mkdir()
        self.assertFalse(mpi.permitted(self.a))

    def test_denied(self):
        with self.assertRaises(PermissionError):
            mpi.send(self.a, None, None, None)

    @patch.object(mpi, "pin", return_value={})
    def test_freeze(self, pin):
        doc = self.doc("內容。")
        a = Path(mpi.start(self.a, doc)["task"])
        self.assertNotEqual(str(a), mpi.start(self.a, doc)["task"])
        (a / "source" / doc.name).write_text("changed")
        with self.assertRaises(ValueError):
            mpi.checked_task(self.a, a)

    def test_cancel_bad_format(self):
        for value in [b"", b"incorrect"]:
            with (
                patch(
                    "subprocess.run",
                    return_value=SimpleNamespace(returncode=0, stdout=value),
                ),
                self.assertRaises(SystemExit),
            ):
                install.ask()

    def test_dialog(self):
        dummy = ("sk-" + "0" * 30).encode()
        for win in (False, True):
            with (
                patch.object(install, "WIN", win),
                patch(
                    "subprocess.run",
                    return_value=SimpleNamespace(returncode=0, stdout=dummy),
                ) as sp,
            ):
                self.assertEqual(install.ask(), dummy.decode())
                self.assertNotIn(dummy.decode(), str(sp.call_args))

    def test_retry(self):
        import keyring

        for previous in (None, "old"):
            with (
                patch.object(install, "check_provider", side_effect=RuntimeError()),
                patch.object(install, "READY", self.root / "status"),
                patch.object(install, "entry_destination"),
                patch.dict(
                    sys.modules,
                    credential_store=SimpleNamespace(policy=lambda: ("test", "tester")),
                    install_runtime=SimpleNamespace(
                        provision=Mock(side_effect=RuntimeError())
                    ),
                ),
                patch.object(keyring, "get_password", return_value=previous),
                patch.object(keyring, "set_password") as setp,
                patch.object(keyring, "delete_password") as delete,
                patch.object(install, "ask", return_value="dummy"),
            ):
                with self.assertRaises(RuntimeError):
                    install.connect(True)
                if previous:
                    setp.assert_called_with("test", "tester", previous)
                else:
                    delete.assert_called_once()

    def test_archive(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("note.txt", b"test")
        raw = data.getvalue()
        params = base64.b64encode(raw), hashlib.sha256(raw).hexdigest(), self.root
        f = bootstrap.extract(*params)
        self.assertEqual(f, bootstrap.extract(*params))
        (f / "note.txt").write_text("original")
        with self.assertRaises(SystemExit):
            bootstrap.extract(*params)
        with self.assertRaises(SystemExit):
            bootstrap.extract(params[0], "0" * 64, self.root)
        self.assertEqual((f / "note.txt").read_text(), "original")

    def test_platform(self):
        for system, cpu, expected in [
            ("win32", "AMD64", "windows-x64.exe"),
            ("darwin", "arm64", "darwin-arm64"),
            ("darwin", "x86_64", "darwin-x64"),
        ]:
            with (
                patch.object(install, "WIN", system == "win32"),
                patch.object(sys, "platform", system),
                patch("platform.machine", return_value=cpu),
            ):
                self.assertEqual(install.target(), expected)

    def test_broken_file(self):
        with self.assertRaises(zipfile.BadZipFile):
            self.broken()

    def broken(self):
        f = self.a / "損壞.pptx"
        f.write_bytes(b"")
        mpi.classify(f)


if __name__ == "__main__":
    unittest.main()

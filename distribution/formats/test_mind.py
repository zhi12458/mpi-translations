import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import mpi_mind as mind


class Mind(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.src = self.out / "test.xmind"

    def package(self, data, fmt="json"):
        with ZipFile(self.src, "w") as z:
            z.writestr("content." + fmt, data)
            z.writestr("resources/abc.png", b"fake image")
            z.writestr("manifest.json", b"{}")
        return mind.extract(self.src)

    def test_json_fields_and_resources(self):
        root = dict(id="root", title="正念", attributedTitle=[
            dict(text="正", style={"bold": True}), dict(text="念")],
            children={"attached": [dict(id="a", title="相同"), dict(id="b", title="相同")],
                      "detached": [dict(id="f", title="自由", labels=["標籤"])]},
            boundaries=[dict(id="bound", title="界線", range="(0,1)")],
            notes={"plain": {"content": "備註"}, "html": {"content": "<html><body><p style='bold'>備註 &amp; 註</p></body></html>"}},
            href="xmind:#a")
        sheet = dict(id="s", title="圖", rootTopic=root,
                     relationships=[dict(id="link", end1Id="a", end2Id="b", title="關係")])
        data = json.dumps([sheet, dict(id="s2", rootTopic=dict(id="r2", title="第二"))])
        rows = self.package(data)
        self.assertCountEqual([r["text"] for r in rows], [
            "圖", "正", "念", "相同", "相同", "標籤", "界線", "自由", "備註", "備註 & 註", "關係", "第二"])
        tx = {r["id"]: f"FR {i} <script>" for i, r in enumerate(rows)}
        target, html, inventory = mind.render(self.src, tx, self.out, "fr")
        self.assertEqual(len(tx), len(rows))
        self.assertEqual([r["text"] for r in mind.extract(target)], list(tx.values()))
        self.assertNotIn("<script>", html.read_text(encoding="utf-8"))
        report = json.loads(inventory.read_bytes())
        self.assertEqual(report["native_visual"], "NOT_COMPLETED")
        with ZipFile(target) as z:
            self.assertEqual(z.read("resources/abc.png"), b"fake image")
            sheet = json.loads(z.read("content.json"))[0]
            self.assertEqual(sheet["relationships"][0]["end2Id"], "b")
            node = sheet["rootTopic"]
            self.assertIn("<html><body><p style='bold'>", node["notes"]["html"]["content"])
            self.assertEqual(node["title"], "".join(list(tx.values())[1:3]))
            self.assertTrue(node["attributedTitle"][0]["style"]["bold"])

    def test_xml(self):
        rows = self.package('''<xmap-content xmlns="urn:x" xmlns:h="urn:h">
          <sheet id="s"><title>地圖</title><topic id="one"><title>根</title>
          <labels><label>標題</label></labels>
          <notes><plain>註</plain><h:p><h:span>註</h:span>二</h:p></notes>
          <children><topics type="attached"><topic id="two"><title>子</title></topic>
          </topics></children></topic>
          <relationships><relationship id="rel" end1="one" end2="two">
          <title>連結</title></relationship></relationships></sheet></xmap-content>''', "xml")
        self.assertEqual([x["text"] for x in rows], ["地圖", "根", "標題", "註", "註", "二", "子", "連結"])
        tx = {x["id"]: "日本語 & < >" for x in rows}
        target = mind.render(self.src, tx, self.out, "ja")[0]
        self.assertEqual({x["id"]: x["text"] for x in mind.extract(target)}, tx)

    def test_incomplete_and_unsafe(self):
        self.package('[{"id":"s", "title":"map"}]')
        with self.assertRaises(ValueError):
            mind.render(self.src, {}, self.out, "en")
        with self.assertRaises(ValueError):
            self.package('<!DOCTYPE map><map><title>test</title></map>', "xml")

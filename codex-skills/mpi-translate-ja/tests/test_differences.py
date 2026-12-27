"""Synthetic data only. Validate the portable report without reading any translation materials."""

import importlib.util
import json
import unittest
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "scripts" / "differences.py"
spec = importlib.util.spec_from_file_location("differences", MODULE)
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


def row(pid="P001", **values):
    return dict(
        dict(
            id=pid,
            zh="A\n甲",
            ja="A\n日文旧词",
            gpt="回译甲",
            deepseek="回译乙",
            kind="待裁决",
            reason="原因",
            action="核对",
            version="旧版",
            rechecked="首次",
        ),
        **values,
    )


class Survey(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.ids, self.links, self.tags, self.texts, self.cards = [], [], [], [], []
        self.feed(body)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append(tag)
        if "id" in a:
            self.ids.append(a["id"])
        if "href" in a:
            self.links.append(a["href"])
        if tag == "article":
            self.cards.append(a)

    def handle_data(self, data):
        self.texts.append(data)


class ReportTests(unittest.TestCase):
    def test_single_version_static_data_and_embedded_controls(self):
        r = row()
        html = d.render([[r]])
        dom = Survey(html)
        self.assertEqual(len(dom.cards), 1)
        self.assertEqual(dom.cards[0]["data-missing"], "0")
        for value in r.values():
            self.assertIn(value, dom.texts)
        self.assertNotIn("ins", dom.tags)
        for k in ("kind", "query", "edition", "status", "print"):
            self.assertIn(k, dom.ids)
        self.assertIn("@media print", html)
        self.assertIn("white-space:pre-wrap", html)
        self.assertIn("window.print()", html)
        self.assertIn(r"replace(/\s+/g", html)

    def test_three_versions_latest_first_and_link_integrity(self):
        v1 = [row(), row("P002", zh="第二段")]
        v2 = [dict(r, version="修订") for r in v1]
        v2[0].update(ja="A\n日文新词", rechecked="复查", kind="修正")
        v3 = [dict(r, version="终版", rechecked="沿用修订版") for r in v2]
        html = d.render([v1, v2, v3])
        dom = Survey(html)
        self.assertEqual(
            [c["id"] for c in dom.cards], ["v3-p1", "v3-p2", "v2-p1", "v2-p2", "v1-p1", "v1-p2"]
        )
        self.assertEqual([c["data-changed"] for c in dom.cards], list("001000"))
        self.assertEqual(len(dom.ids), len(set(dom.ids)))
        self.assertTrue(all(link[0] == "#" and link[1:] in dom.ids for link in dom.links))
        self.assertIn("<del>旧</del>", html)
        self.assertIn("<ins>新</ins>", html)
        self.assertIn("沿用修订版", dom.texts)

    def test_untrusted_text_remains_text_even_in_version_kind_and_diff(self):
        attack = '</script><img src=x onerror="oops"> & <script>'
        v1 = [row(pid=attack, zh=attack, ja=attack, kind=attack, reason=attack, version=attack)]
        v2 = [dict(v1[0], version="安全", ja="新文", gpt="")]
        dom = Survey(d.render([v1, v2]))
        self.assertIn(attack, dom.texts)
        self.assertEqual(dom.cards[0]["data-kind"], attack)
        self.assertEqual(dom.tags.count("script"), 1)
        self.assertNotIn("img", dom.tags)
        self.assertNotIn("iframe", dom.tags)
        self.assertNotIn("link", dom.tags)
        self.assertEqual(dom.cards[0]["data-missing"], "1")
        self.assertIn("未提供", dom.texts)
        self.assertIn("缺少GPT 回译", dom.texts)

    def test_wrong_scope_or_missing_fields_fail(self):
        for data in (
            [],
            [[]],
            [[row(), row()]],
            [[row(), row("P002", version="混入")]],
            [[row(ja=42)]],
            [[{"id": "P001"}]],
            [[row()], [row()]],
            [[row()], [row(version="2", zh="新原文")]],
            [[row()], [row(version="2"), row("P002", version="2")]],
            [[row()], [row("P002", version="2")]],
        ):
            with self.assertRaises(ValueError):
                d.render(data)

    def test_utf8_command_and_long_paragraphs(self):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / "原始.json", Path(tmp) / "修订.json"]
            dest = Path(tmp) / "审议" / "差异.html"
            value = "長" * 3500
            for i, path in enumerate(paths):
                path.write_text(
                    json.dumps([row(ja=value + str(i), version=f"第{i + 1}版")]), encoding="utf-8"
                )
            with patch("sys.argv", ["differences.py", *map(str, paths), "--out", str(dest)]):
                d.main()
            html = dest.read_text(encoding="utf-8")
            self.assertIn(value + "0", html)
            self.assertIn(value + "1", html)
            self.assertEqual(len(Survey(html).cards), 2)


if __name__ == "__main__":
    unittest.main()

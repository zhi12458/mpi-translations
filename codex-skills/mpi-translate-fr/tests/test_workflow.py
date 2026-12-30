"""End-to-end checks against the synthetic fixture, including destructive edits in a temp folder."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.oxml import OxmlElement

from demo import SAMPLE, assess, setup, simulate
from review_fr import audit, bind, materials, packet, record, version_data, with_back
from source_fr import align, analysis_units, digest, freeze, frozen, index, read, write

SK = Path(__file__).resolve().parents[1]
REPO = SK.parents[1]


def replace(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")


class LocalFrenchWorkflow(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = setup(self.root)
        self.notes = read(self.job / "analysis.json")
        self.translation = read(self.root / "translation.json")
        self.original = self.root / "窗边听雨.txt"
        self.back = [r[3] for r in SAMPLE]

    def test_entry_link_and_project_priorities(self):
        link = REPO / ".agents/skills/mpi-translate-fr"
        if (REPO / "AGENTS.md").exists():
            # With core.symlinks=false Git checks out the target as a text file.
            for lang in ("fr", "ja"):
                entry = link.with_name("mpi-translate-" + lang)
                expected = REPO / "codex-skills" / entry.name
                if entry.is_symlink():
                    self.assertEqual(entry.resolve(), expected)
                else:
                    self.assertEqual((entry.parent / entry.read_text().strip()).resolve(), expected)
                self.assertTrue((expected / "SKILL.md").is_file())
            instructions = (REPO / "AGENTS.md").read_text()
            routes = [line for line in instructions.splitlines() if line.startswith("| ")]
            french = next(line for line in routes if "Chinese-to-French" in line)
            self.assertIn("mpi-translate-fr/SKILL.md", french)
            self.assertIn("slides", french)
            self.assertIn("mind maps", french)
            self.assertIn("mpi-translate-ja/SKILL.md", next(s for s in routes if "Chinese-to-Japanese" in s))
            self.assertIn("mpi-strategy-t1-codex", next(s for s in routes if "Chinese-to-English" in s))
        else:
            self.assertTrue((SK / "scripts/check_install.py").is_file())
            self.assertTrue((SK / "agents/openai.yaml").is_file())
        for path in [SK / "SKILL.md", *(SK / "references").glob("*.md")]:
            for fn in re.findall(r"\]\(([^) ]+)\)", path.read_text()):
                self.assertTrue((path.parent / fn).is_file(), fn)

    def test_embedded_question_sentence_boundaries_and_french_pauses(self):
        src = frozen(self.job)
        text = '他问「听见了吗？」时，我停下了。'
        src["blocks"][6]["zh"] = text
        unit = next(u for u in self.notes["units"] if u["id"] == "P007.1")
        unit["zh"] = text
        self.notes["sentences"] = {"P007": [text]}
        self.translation["analysis_sha256"] = digest(self.notes)
        group = next(g for g in self.translation["groups"] if g["ids"] == ["P007.1"])
        group["fr"] = "Il a demandé si j’avais entendu.\nJe me suis arrêté."
        rows = align(src, self.notes, self.translation)
        self.assertEqual(rows[6]["sentences"], [text])
        self.assertEqual(rows[6]["fr"], group["fr"])
        from scoring import make_scope
        self.assertFalse(any(a == b == "P007" for a, _, b, _ in make_scope(rows)["joins"].values()))
        for bad in ({"P777": [text]}, {"P007": [text[:-1]]}, {"P007": text}):
            self.notes["sentences"] = bad
            with self.assertRaisesRegex(ValueError, "人工分句"):
                analysis_units(src, self.notes)

    def test_reviewed_breaks_bound_before_review_but_excluded_from_blind_packet(self):
        self.notes["sentences"] = {"P006": ["雨点落在玻璃上。", "屋里很安静。"]}
        replace(self.job / "analysis.json", self.notes)
        visible, _ = materials(self.job, "source_check")
        self.assertEqual(visible["sentences"], self.notes["sentences"])
        with self.assertRaisesRegex(ValueError, "中文分析"):
            bind(self.job, "stale", self.translation)
        self.translation["analysis_sha256"] = digest(self.notes)
        bind(self.job, "new", self.translation)
        self.assertEqual(version_data(self.job, "new")["rows"][5]["sentences"],
                         self.notes["sentences"]["P006"])
        self.assertEqual(set(materials(self.job, "back", "new")[0]), {"texte"})

    def test_source_footnote_order_duplicate_and_integrity(self):
        for fault in ("note", "duplicate", "order"):
            blocks = read(self.root / "blocks.json")
            if fault == "note":
                blocks.pop()
            if fault == "duplicate":
                blocks[2]["id"] = "P002"
            if fault == "order":
                blocks[3], blocks[7] = blocks[7], blocks[3]
            with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, {
                    "note": "P010", "duplicate": "P002", "order": "P004"}[fault]):
                freeze(self.original, blocks, self.root / fault)
        (self.job / "original.txt").write_text("更换原件")
        with self.assertRaisesRegex(ValueError, "原件"):
            frozen(self.job)

    def test_docx_input_and_complex_material(self):
        path = self.root / "test.docx"
        doc = Document()
        doc.add_heading("随笔", 0)
        body = doc.add_paragraph("窗边。")
        doc.save(path)
        self.assertEqual([b["kind"] for b in index(path)], ["title", "paragraph"])
        body.add_run()._r.append(OxmlElement("w:footnoteReference"))
        doc.save(path)
        with self.assertRaisesRegex(ValueError, "转录"):
            index(path)
        blocks = [{"id": "P001", "kind": "title", "zh": "随笔"},
                  {"id": "P002", "kind": "paragraph", "zh": "窗边。[1]"},
                  {"id": "P003", "kind": "note", "zh": "[1] 注释"}]
        freeze(path, blocks, self.root / "manual", transcription="模拟逐页转录核对")
        self.assertEqual(frozen(self.root / "manual")["blocks"], blocks)

    def test_semantics_missing_field_or_text(self):
        self.notes["units"][4].pop("negation")
        with self.assertRaisesRegex(ValueError, "P005.1"):
            analysis_units(frozen(self.job), self.notes)
        notes = read(self.job / "analysis.json")
        notes["units"][5]["zh"] = "急着出门。"
        with self.assertRaisesRegex(ValueError, "P005"):
            analysis_units(frozen(self.job), notes)

    def test_merge_split_preserve_scope(self):
        v = version_data(self.job, "v1")
        self.assertEqual(v["rows"][5]["units"], ["雨点落在玻璃上。", "屋里很安静。"])
        self.assertEqual(len(v["scope"]["units"]), 12)
        self.assertIn("Relisez", v["rows"][8]["fr"])
        self.assertEqual(len(v["rows"]), 10)

    def test_target_omission_repeat_and_heading_swap(self):
        for edit, conflict in [("missing", "P010"), ("repeat", "P005"), ("swapped", "P004")]:
            t = read(self.root / "translation.json")
            gs = t["groups"]
            if edit == "missing":
                gs.pop()
            if edit == "repeat":
                gs[4]["ids"].append("P005.1")
            if edit == "swapped":
                gs[3]["fr"], gs[7]["fr"] = gs[7]["fr"], gs[3]["fr"]
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, conflict):
                align(frozen(self.job), self.notes, t)

    def test_back_and_reader_leaks(self):
        assess(self.job)
        for role, leak in (("back", {"zh": "正文"}), ("general", {"comment": "Excellent."}),
                           ("informed", {"terms": ["原文", "佛法"]})):
            d = self.root / role
            packet(self.job, role, d, "v1")
            data = read(d / "input.json")
            self.assertEqual(set(data), {"texte"} if role == "back" else {"texte", "public"})
            self.assertEqual(data["texte"], [r[2] for r in SAMPLE])
            replace(d / "input.json", {**data, **leak})
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "可见材料"):
                record(self.job, d, {}, "v1")

    def test_early_roles_never_receive_the_target(self):
        for role in ("source", "source_check", "draft"):
            visible, _ = materials(self.job, role)
            self.assertNotIn(SAMPLE[0][2], json.dumps(visible, ensure_ascii=False))
            with self.assertRaises(ValueError):
                materials(self.job, role, "v1")
        self.assertEqual(set(materials(self.job, "bilingual", "v1")[0]), {"rows", "audience", "terms"})

    def test_duplicate_json_key_cannot_conceal_extra_text(self):
        d = simulate(self.job, "back", self.back)
        p = d / "input.json"
        p.write_text('{"texte":["中文原文"],' + p.read_text()[1:])
        with self.assertRaisesRegex(ValueError, "重复字段"):
            audit(self.job, [d], "v1")

    def test_incomplete_back_and_session_reuse(self):
        d = simulate(self.job, "bilingual", {"simulation": True}, session="same")
        e = simulate(self.job, "back", self.back, session="same")
        with self.assertRaisesRegex(ValueError, "会话"):
            audit(self.job, [d, e], "v1")
        with self.assertRaisesRegex(ValueError, "缺少角色记录"):
            audit(self.job, [e], "v1", require_all=True)
        replace(e / "response.json", self.back[:-1])
        with self.assertRaisesRegex(ValueError, "一一对应"):
            with_back(self.job, "v1", e)
        replace(e / "response.json", ["另一稿"] * len(self.back))
        with self.assertRaisesRegex(ValueError, "返回记录"):
            with_back(self.job, "v1", e)

    def test_changed_version_voids_back_and_reading_gate(self):
        report = assess(self.job)
        previous = simulate(self.job, "back", self.back)
        self.translation["groups"][4]["fr"] = "S’il pleut encore, pressez-vous de sortir."
        target = bind(self.job, "v2", self.translation)
        self.assertNotEqual(target, report["target_sha256"])
        with self.assertRaisesRegex(ValueError, "版本"):
            with_back(self.job, "v2", previous)
        write(self.job / "v2/review.json", report)
        with self.assertRaisesRegex(ValueError, "复核"):
            materials(self.job, "general", "v2")
        replace(self.job / "v1/review.json", read(self.job / "v1/initial.json"))
        with self.assertRaisesRegex(ValueError, "复核"):
            materials(self.job, "general", "v1")
        revised = read(self.job / "v1/version.json")
        revised["rows"][0]["fr"] = "Autre titre"
        replace(self.job / "v1/version.json", revised)
        with self.assertRaisesRegex(ValueError, "替换"):
            audit(self.job, [previous], "v1")

    def test_cli_export_and_verify(self):
        prior = simulate(self.job, "back", self.back)
        cmd = [sys.executable, "-B", SK / "scripts/workflow.py"]
        for action in ("export", "verify"):
            done = subprocess.run([*cmd, action, self.job, "v1", prior, self.root / "docs"],
                                  text=True, capture_output=True, check=True)
            self.assertEqual(json.loads(done.stdout)["status"], "模拟样例")

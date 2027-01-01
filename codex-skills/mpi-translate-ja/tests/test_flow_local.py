"""Synthetic two-paragraph DOCX run. Fake both model transports before any phase."""

import io
import json
import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import differences
import finish
import isolated
import note_check
import official
import omp_ja
import prepare
import reader_outcomes
import semantic_report
import semantics
import stages
import workflow
from official import encode, load, save, sha
from test_prepare import workbook


def word(path, *paragraphs):
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    doc.save(path)
    return path


EN = "First sit quietly. Then take a walk."
EXCLUDED = "Unapproved paragraph."
ZH = ["先静坐。\n再散步。", "不必赶时间。"]
JA = ["まず静かに座ります。\nそれから散歩します。", "急ぐ必要はありません。"]
IDS = ["P001", "P002"]
ANON = ["J001", "J002"]
OPTIONS = ("synthetic", "high", "开示", "普通日本读者")


class TestLocalFlow(unittest.TestCase):
    def test_terminology_comment_requires_a_real_paragraph(self):
        ids = ["P001"]
        report = dict(coverage=ids, summary="术语读音待核", issues=[dict(id="terms", reason="读音")])
        with self.assertRaisesRegex(ValueError, "Unbound issue"):
            stages.validate_review(report, "bilingual", ids)
        report["issues"][0]["id"] = ids[0]
        stages.validate_review(report, "bilingual", ids)
        self.assertIn("仅涉及词表本身的疑问写入 summary", stages.INSTRUCTIONS["bilingual"])

    short = major = pending = reader_issue = False
    expected_ja = JA

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch("socket.socket.connect", side_effect=AssertionError("offline only")))
        stack.enter_context(patch.object(official, "secret", return_value="mock-only"))
        stack.enter_context(
            patch.object(
                official.request, "build_opener", return_value=SimpleNamespace(open=self.response)
            )
        )
        stack.enter_context(patch.object(omp_ja, "runtime", return_value=("omp", "future")))
        stack.enter_context(patch.object(omp_ja, "deepseek", side_effect=self.deepseek))
        stack.enter_context(patch.object(isolated, "subprocess", SimpleNamespace(run=self.codex)))
        stack.enter_context(redirect_stdout(io.StringIO()))
        root = self.root = Path(stack.enter_context(TemporaryDirectory()))
        self.en = word(root / "partial.docx", EN, EXCLUDED)
        glossary = root / "glossary.xlsx"
        glossary.write_bytes(workbook())
        prepare.prepare(
            SimpleNamespace(
                source=word(root / "两段讲记.docx", *ZH),
                rules=word(root / "rules.docx", "模拟规则"),
                glossary=glossary,
                out=root / "inputs",
                sheet=None,
                tables=None,
                select=None,
                roles=None,
                english=self.en,
                english_sha256=sha(self.en.read_bytes()),
                english_scope="仅第一段对应",
                english_select="1",
            )
        )
        prepare.prepare_work(
            root, scope="仅离线测试", thread="synthetic", plan="mock", deepseek=10, sakana=3
        )
        stack.enter_context(
            patch.object(workflow.scoring, "MANUAL_SHA256", sha((root / "rules.docx").read_bytes()))
        )

    def test_wrong_manual_blocks_review_before_any_request(self):
        with patch.object(workflow.scoring, "MANUAL_SHA256", "another-edition"):
            with self.assertRaisesRegex(ValueError, "rubric"):
                workflow.run_round(self.root, "v1", *OPTIONS)
        self.assertFalse(list((self.root / "calls").glob("*/receipt.json")))

    def deepseek(self, exe, key, model, effort, prompt):
        self.assertEqual(key, "mock-only")
        (role,) = [r for r, text in stages.INSTRUCTIONS.items() if text in prompt]
        self.assertEqual(("deepseek", model, effort), official.ROLES[role])
        return self.reply(role, prompt), "omp-" + role, {}

    def response(self, request, timeout):
        self.assertEqual(request.full_url, official.ENDPOINTS["sakana"])
        body = json.loads(request.data)
        prompt = body["messages"][0]["content"]
        (role,) = [key for key, instruction in stages.INSTRUCTIONS.items()
                   if instruction.replace("仏教講話", "文章") in prompt]
        result = self.reply(role, prompt)
        choice = dict(delta=dict(content=encode(result).decode()), finish_reason="stop")
        event = dict(id="mock-" + role, model=body["model"], choices=[choice])
        return io.BytesIO(b"data: " + encode(event) + b"\n\ndata: [DONE]\n")

    def codex(self, cmd, *, input, stdout, **kwargs):
        answer = Path(cmd[cmd.index("-o") + 1])
        role = answer.parent.name
        answer.write_bytes(encode(self.reply(role, input.decode("utf-8"))))
        print(json.dumps(dict(type="thread.started", thread_id=getattr(self, "fixed_session", "mock-" + role))), file=stdout)
        print(json.dumps(dict(type="turn.completed")), file=stdout)

    def reply(self, role, prompt):
        if role == "polish":
            self.assertIn(encode(dict(rows=[dict(id=k, ja=t) for k,t in zip(IDS,JA)], ruby_terms=[], notes=[])).decode(), prompt)
            return json.loads(prompt.splitlines()[-1])
        data = json.loads(prompt.splitlines()[-1])
        self.assertNotIn(EXCLUDED, prompt)
        self.assertEqual(EN in prompt, role in ("split", "draft"))
        if role == "analysis":
            return dict(
                rows=[
                    dict(
                        id="P001",
                        risk="low" if self.short else "high",
                        meaning="先坐再走",
                        protect="顺序",
                        focus="" if self.short else "先静坐",
                    ),
                    dict(id="P002", risk="low", meaning="从容", protect="否定", focus=""),
                ]
            )
        if role == "explain":
            self.assertEqual(data["high_ids"], ["P001"])
            return dict(rows=[dict(id="P001", evidence="先静坐", explanation="先后两个动作")])
        if role == "challenge":
            return dict(
                rows=[dict(id="P001", decision="accept", finding="先后明确", constraint="保留次序")]
            )
        if role == "split":
            self.assertEqual(data["english"], [dict(id="E001", en=EN)])
            self.assertEqual(data["english_scope"], "仅第一段对应")
            units = (
                [dict(end=2, roles="听者先静坐再散步", relation="次序")]
                if self.short
                else [
                    dict(end=1, roles="听者静坐", relation="先行"),
                    dict(end=2, roles="听者散步", relation="承接"),
                ]
            )
            return dict(
                rows=[
                    dict(id="P001", english=["E001"], en_note="次序相同", units=units),
                    dict(
                        id="P002",
                        english=[],
                        en_note="",
                        units=[dict(end=1, roles="听者不必着急", relation="补充")],
                    ),
                ]
            )
        if role == "segment-review":
            self.assertEqual(data["changed"], [dict(id="P001", split="先静坐。｜再散步。")])
            return dict(
                rows=[
                    dict(
                        id="P001",
                        decision="approved",
                        reason="动作独立且有序",
                        omissions=0,
                        additions=0,
                        correction="",
                    )
                ]
            )
        if role == "draft":
            self.assertEqual([row["english_reference"] for row in data["rows"]], [[EN], []])
            self.assertEqual([row["zh"] for row in data["rows"]], ZH)
            return dict(rows=[dict(id=k, ja=t) for k, t in zip(IDS, JA)], ruby_terms=[], notes=[])
        if role in ("back", "gpt-back", "general", "gpt-dharma"):
            questions = data.pop("questions", None)
            self.assertEqual(data, dict(rows=[dict(id=k, ja=t) for k, t in zip(ANON, self.expected_ja)]))
            if "back" in role:
                self.assertIsNone(questions)
                return dict(
                    rows=[
                        dict(
                            id="J001",
                            back="先坐，再散步。" if role == "back" else "先静坐再走。",
                            ambiguity="",
                        ),
                        dict(id="J002", back="不必急。", ambiguity=""),
                    ]
                )
            issues = (
                [
                    dict(
                        id="J001",
                        ja="静かに座ります",
                        understood="安静地坐着",
                        reason="含义是否足够明确",
                        severity="minor",
                        fix="请复核",
                    )
                ]
                if role == "general" and self.reader_issue
                else []
            )
            self.assertEqual([q["id"] for q in questions], ANON)
            recall = [dict(id=k, answer=t) for k, t in zip(ANON, JA)]
            return dict(coverage=ANON, summary="读出静坐与散步的次序", issues=issues, recall=recall)
        if role == "bilingual":
            issues = (
                [
                    dict(
                        id="P001",
                        severity="major",
                        kind="误译",
                        reason="测试尚未处理的重大意见",
                        zh="静坐",
                        ja="座ります",
                        fix="坐禅します",
                    )
                ]
                if self.major
                else []
            )
            return dict(coverage=IDS, issues=issues, titles="无标题", summary="核对动作先后")
        if role == "gpt-score":
            return dict(
                scope_sha256=data["scope_sha256"],
                target_sha256=data["target_sha256"],
                coverage=IDS,
                strengths=["P001 动作次序准确"],
                accuracy_assessable=True,
                materials_complete=True,
                issues=[],
            )
        if role == "gpt-compare":
            rows = [
                dict(id=k, kind="等义", reason="次序与否定相符", action="保留")
                for k in data["check_ids"]
            ]
            if self.pending:
                rows[0].update(kind="待确认", action="待核", reason="静坐是否特指修习尚未确定")
            return dict(rows=rows, decisions=[])
        self.fail(role)

    def test_shared_codex_session_rejected(self):
        self.fixed_session = "reused"
        with self.assertRaisesRegex(ValueError, "会话重复"):
            self.translate()

    def test_codex_draft_polish_and_omp_review(self):
        rows = self.translate()
        self.assertEqual([x["ja"] for x in rows], JA)
        for role in ("draft", "polish"):
            receipt = load(self.root / "codex" / role / "receipt.json")
            self.assertEqual(receipt["identity"], "mock-" + role)
            self.assertEqual(receipt["requested_model"], OPTIONS[0])
        self.assertFalse((self.root / "omp").exists())
        for path in (self.root / "calls").glob("deepseek-*/receipt.json"):
            self.assertEqual(load(path)["runtime"], "omp")

    def translate(self):
        root = self.root
        for role in ("analysis", "explain", "challenge"):
            stages.preflight(root, role)
        semantics.segment(root, *OPTIONS[:2], self.en)
        workflow.validator(root, "draft")
        stages.preflight(root, "segment-review")
        semantics.close_review(root)
        return workflow.assemble(root, workflow.draft(root, *OPTIONS))

    def review(self):
        root, v = self.root, self.root / "versions/v1"
        rows = self.translate()
        save(v / "target.json", rows)
        workflow.run_round(root, "v1", *OPTIONS)
        workflow.compare(root, "v1", *OPTIONS[:2])
        report = differences.render([load(v / "differences.json")])
        self.assertIn("先静坐再走。", report)
        self.assertIn("先坐，再散步。", report)
        first = finish.finalize_score(root, "v1")
        self.assertFalse(first["eligible"])
        digest = first["target_sha256"]
        save(
            v / "decisions.json",
            dict(
                target_sha256=digest,
                adjudications=[],
                closed=[],
                unchanged_evidence="两段的次序和否定均保持，无需改动。",
            ),
        )
        return finish.finalize_score(root, "v1")

    def read_edition(self, version, score):
        v = self.root / "versions" / version
        self.assertTrue(score["eligible"], score["blockers"])
        save(self.root / "work/recall.json", [
            dict(id="P001", question="どのような順序で行いますか。"),
            dict(id="P002", question="時間についてどう述べていますか。"),
        ])
        workflow.run_round(self.root, version, *OPTIONS, reader=True)
        judgments = reader_outcomes.template(reader_outcomes.evidence(self.root, version))
        for row, reason in zip(judgments["rows"], ("先坐再走", "不必着急")):
            row["action"] = "retain"
            dim = row["dimensions"][0]
            dim.update(name="理解", expected=reason)
            for reader in reader_outcomes.READERS:
                dim[reader].update(status="resolved", reason=reason)
        save(v / "reader-judgments.json", judgments)
        save(
            v / "reader-decisions.json",
            {"target_sha256": score["target_sha256"], "sakana": [], "gpt-dharma": []},
        )

    def check_delivery(self, version, deepseek):
        result = finish.export(self.root, version, reviewed=True)
        self.assertEqual(result["source_ids"], IDS)
        self.assertEqual(len(result["documents"]), 2)
        for name, evidence in result["documents"].items():
            self.assertEqual(evidence["sha256"], sha((self.root / "交付" / name).read_bytes()))
        for provider, count in (("deepseek", deepseek), ("sakana", 1)):
            self.assertEqual(len(list((self.root / "calls").glob(provider + "-*/receipt.json"))), count)

    def test_missing_question_set_stops_before_reader_calls(self):
        self.review()
        with self.assertRaisesRegex(ValueError, "recall.json"):
            workflow.run_round(self.root, "v1", *OPTIONS, reader=True)
        self.assertFalse(list((self.root / "calls").glob("sakana-*")))
        self.assertFalse((self.root / "versions/v1/gpt-dharma").exists())

    def test_unresolved_comprehension_blocks_reviewed_without_research_goals(self):
        self.read_edition("v1", self.review())
        path = self.root / "versions/v1/reader-judgments.json"
        judgments = load(path)
        judgments["rows"][0]["dimensions"][0]["sakana"]["status"] = "partial"
        save(path, judgments)
        with self.assertRaisesRegex(ValueError, "comprehension"):
            finish.export(self.root, "v1", reviewed=True)
        self.assertEqual(finish.export(self.root, "v1")["status"], "work")

    def test_missing_polish_stops_before_review_calls(self):
        rows = self.translate()
        save(self.root / "versions/v1/target.json", rows)
        (self.root / "codex/polish/receipt.json").unlink()
        before = list((self.root / "calls").iterdir())
        with self.assertRaisesRegex(ValueError, "polish"):
            workflow.run_round(self.root, "v1", *OPTIONS)
        self.assertCountEqual(before, list((self.root / "calls").iterdir()))

    def test_reused_reader_session_stops_delivery(self):
        self.read_edition("v1", self.review())
        path = self.root / "versions/v1/gpt-dharma/receipt.json"
        save(path, dict(load(path), identity="mock-draft"))
        with self.assertRaisesRegex(ValueError, "会话"):
            finish.export(self.root, "v1", reviewed=True)
        self.assertFalse((self.root / "交付").exists())

    def test_two_paragraphs_partial_reference(self):
        self.read_edition("v1", self.review())
        self.check_delivery("v1", 6)
        report = semantic_report.export(self.root, self.root / "交付/两段讲记语义拆分.docx")
        self.assertEqual((report["paragraphs"], report["reviewed_splits"]), (2, 1))

    def test_revised_edition_needs_fresh_review(self):
        initial = self.review()
        root, v = self.root, self.root / "versions/v2"
        rows = load(root / "versions/v1/target.json")
        rows[0]["ja"] = "まず静かに座ります。\nその後、散歩します。"
        save(v / "target.json", rows)
        self.expected_ja = [rows[0]["ja"], JA[1]]
        workflow.run_round(root, "v2", *OPTIONS, old_version="v1")
        workflow.compare(root, "v2", *OPTIONS[:2], old_version="v1")
        revised = finish.finalize_score(root, "v2", previous="v1")
        self.assertNotEqual(initial["target_sha256"], revised["target_sha256"])
        self.assertEqual(revised["previous_sha256"], initial["target_sha256"])
        self.read_edition("v2", revised)
        self.check_delivery("v2", 8)

    def test_note_required_before_review_and_bound_to_score_and_export(self):
        root, v = self.root, self.root / "versions/v2"
        self.review()
        rows = load(root / "versions/v1/target.json")
        rows[1]["ja"] += "\n（訳注）ここでは、座った後に散歩します。"
        self.expected_ja = [r["ja"] for r in rows]
        save(v / "target.json", rows)
        before = set((root / "calls").iterdir())
        for reader in (False, True):
            with self.assertRaisesRegex(ValueError, "translation-notes"):
                workflow.run_round(root, "v2", *OPTIONS, old_version="v1", reader=reader)
        with self.assertRaisesRegex(ValueError, "translation-notes"):
            finish.finalize_score(root, "v2", previous="v1")
        self.assertEqual(before, set((root / "calls").iterdir()))
        self.assertEqual(list(v.iterdir()), [v / "target.json"])

        notes = v / "translation-notes.json"
        record, _ = note_check.template(root, "v2")
        record["notes"][0].update(
            sources=[dict(id="P001", quote=ZH[0])],
            reason="上文给出动作先后。",
            limit="仅指本例，不推广为通则。",
        )
        save(notes, record)
        workflow.run_round(root, "v2", *OPTIONS, old_version="v1")
        workflow.compare(root, "v2", *OPTIONS[:2], old_version="v1")
        revised = finish.finalize_score(root, "v2", previous="v1")
        self.read_edition("v2", revised)
        original = notes.read_bytes()
        record["notes"][0]["limit"] = "另一种边界。"
        save(notes, record)
        with self.assertRaisesRegex(ValueError, "Scoring evidence"):
            finish.export(root, "v2", reviewed=True)
        notes.unlink()
        with self.assertRaisesRegex(ValueError, "translation-notes"):
            workflow.checked_score(root, "v2", rows, require_eligible=False)
        notes.write_bytes(original)
        self.check_delivery("v2", 8)

    def assert_blocked(self):
        score = self.review()
        self.assertFalse(score["eligible"], score["blockers"])
        with self.assertRaises(ValueError):
            workflow.run_round(self.root, "v1", *OPTIONS, reader=True)
        with self.assertRaises(ValueError):
            finish.export(self.root, "v1", reviewed=True)
        self.assertFalse(list((self.root / "calls").glob("sakana-*")))
        self.assertFalse((self.root / "交付").exists())

    def test_major_bilingual_finding_without_adjudication(self):
        self.major = True
        self.assert_blocked()

    def test_pending_paragraph_prevents_release(self):
        self.pending = True
        self.assert_blocked()

    def test_reader_feedback_requires_decision_before_export(self):
        self.reader_issue = True
        self.read_edition("v1", self.review())
        with self.assertRaisesRegex(ValueError, "reader issue"):
            finish.export(self.root, "v1", reviewed=True)
        self.assertEqual(finish.export(self.root, "v1")["status"], "work")

    def test_deleted_decision_invalidates_reading_and_export(self):
        score = self.review()
        decision = self.root / "versions/v1/decisions.json"
        before = decision.read_bytes()
        decision.unlink()
        with self.assertRaisesRegex(ValueError, "Scoring evidence"):
            workflow.run_round(self.root, "v1", *OPTIONS, reader=True)
        self.assertFalse(list((self.root / "calls").glob("sakana-*")))
        decision.write_bytes(before)
        self.read_edition("v1", score)
        decision.unlink()
        with self.assertRaisesRegex(ValueError, "Scoring evidence"):
            finish.export(self.root, "v1", reviewed=True)

    def test_replaced_backtranslation_cannot_pass_rescoring(self):
        self.read_edition("v1", self.review())
        path = self.root / "versions/v1/differences.json"
        records = load(path)
        records[0]["gpt"] = "替换为另一版本的回译。"
        save(path, records)
        with self.assertRaisesRegex(ValueError, "Scoring evidence"):
            finish.export(self.root, "v1", reviewed=True)
        with self.assertRaisesRegex(ValueError, "Stale differences"):
            finish.finalize_score(self.root, "v1")

    def test_low_risk_no_split_needs_only_analysis(self):
        self.short = True
        self.assertEqual([r["ja"] for r in self.translate()], JA)
        self.assertEqual(
            [load(p)["role"] for p in (self.root / "calls").glob("*/receipt.json")], ["analysis"]
        )

    def test_title_before_standalone_term(self):
        terms = [
            dict(ja="普賢行願品", reading="ふげんぎょうがんぼん"),
            dict(ja="普賢行願", reading="ふげんぎょうがん"),
        ]
        texts = ["『普賢行願品』を読みます。", "普賢行願を修めます。"]
        output = dict(
            rows=[dict(id=k, ja=t) for k, t in zip(IDS, texts)], ruby_terms=["普賢行願", "普賢行願品"]
        )
        with patch.object(workflow, "glossary", return_value=terms):
            rows = workflow.assemble(self.root, output)
            self.assertEqual([r["ruby"][0]["base"] for r in rows], ["普賢行願品", "普賢行願"])
            self.assertEqual([len(r["ruby"]) for r in rows], [1, 1])

    def test_missing_reading_only_blocks_requested_ruby(self):
        term = dict(zh="散步", ja="散歩", reading="")
        output = dict(rows=[dict(id=k, ja=t) for k, t in zip(IDS, JA)], ruby_terms=[])
        with patch.object(workflow, "glossary", return_value=[term]):
            self.assertEqual(workflow.assemble(self.root, output)[0]["ruby"], [])
            with self.assertRaises(ValueError):
                workflow.assemble(self.root, output, bases=["散歩"])


if __name__ == "__main__":
    unittest.main()

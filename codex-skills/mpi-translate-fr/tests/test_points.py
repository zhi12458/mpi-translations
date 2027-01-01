import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import SAMPLE, setup
from panel_fr import reconcile
from points_fr import pending_points, points
from review_fr import bind, materials, packet, record, version_data
from source_fr import digest, freeze, read, write


class SourcePoints(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(id="P001", zh="会介绍山道。", fr="Les sentiers de montagne."),
            dict(id="P002", zh="这些路通往松林。识路，带路。",
                 fr="Ces sentiers mènent à la pinède. Reconnaître le chemin, puis guider les autres.")]
        self.basis = dict(paired_review=True, terms=[dict(zh="松林", fr="la pinède", ref="C1")],
            review_points=dict(name=dict(id="P002", kind="term", zh="松林", ref="C1"),
                route=dict(id="P002", kind="reference", zh="这些路", prior="P001", anchor="山道"),
                acts=dict(id="P002", kind="parallel", parts=["识路", "带路"])))
        self.tasks = points(self.rows, self.basis)
        self.a = dict(name=dict(action="保留", reason="定名"),
            route=dict(action="保留", reason="有指示", quote="Ces sentiers",
                       prior_quote="Les sentiers de montagne", excluded="公路"),
            acts=dict(action="保留", reason="动词有别", parts=[
                dict(zh="识路", quote="Reconnaître", reading="自己能辨认"),
                dict(zh="带路", quote="guider", reading="为他人指路")]))

    def check(self):
        return pending_points(self.rows, self.tasks, self.a)

    def test_points_without_edit(self):
        self.assertEqual(self.check(), [])
        self.a.pop("acts")
        with self.assertRaisesRegex(ValueError, "编号"):
            self.check()

    def test_wrong_prior(self):
        self.a["route"]["prior_quote"] = "Ces sentiers"
        with self.assertRaisesRegex(ValueError, "回指"):
            self.check()
        self.basis["review_points"]["route"]["prior"] = "P002"
        with self.assertRaisesRegex(ValueError, "上文"):
            points(self.rows, self.basis)

    def test_distinct_anchors(self):
        self.a["acts"]["parts"][1]["quote"] = "Reconnaître le chemin"
        with self.assertRaisesRegex(ValueError, "重复"):
            self.check()
        self.a["acts"] = dict(action="修订", reason="缺一项")
        self.assertEqual(self.check(), ["point.acts"])

    def test_reference_boundary(self):
        del self.a["route"]["excluded"]
        with self.assertRaisesRegex(ValueError, "排除"):
            self.check()

    def test_repeated_name_and_location(self):
        self.basis["terms"] = {"glossary": {"松林": dict(fr="la pinède", cell="C1", loc=["P002"])}}
        self.rows[1]["fr"] = "Les sentiers vont vers LA PINÈDE."
        self.assertTrue(points(self.rows, self.basis)["name"]["found"])
        self.rows[1]["fr"] = "Les sentiers vont vers la pinèdes."
        self.tasks = points(self.rows, self.basis)
        with self.assertRaisesRegex(ValueError, "完整定名"):
            self.check()
        self.a = {k:dict(action="待核", reason="核查") for k in self.tasks}
        self.assertIn("point.name", self.check())
        self.basis["terms"]["glossary"]["松林"]["loc"] = ["P001"]
        with self.assertRaisesRegex(ValueError, "位置"):
            points(self.rows, self.basis)

    def test_unmatched_and_ambiguous(self):
        self.basis["terms"][0]["ref"] = ["C1","C2"]
        self.assertTrue(points(self.rows, self.basis)["name"]["found"])
        self.basis["terms"].append(dict(zh="松林",fr="les pins",ref="C1"))
        with self.assertRaisesRegex(ValueError, "唯一"):
            points(self.rows, self.basis)
        self.basis["review_points"]["name"]["ref"] = "wrong"
        with self.assertRaisesRegex(ValueError, "唯一"):
            points(self.rows, self.basis)

    def test_bad_source_and_mode(self):
        self.basis["paired_review"] = False
        with self.assertRaisesRegex(ValueError, "双审"):
            points(self.rows, self.basis)
        self.basis["paired_review"] = True
        self.basis["review_points"]["acts"]["parts"].reverse()
        with self.assertRaisesRegex(ValueError, "并列"):
            points(self.rows, self.basis)


class PointWorkflow(unittest.TestCase):
    def trial(self, profile):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        sample = setup(p)
        job = p/"fresh"
        original = p / "窗边听雨.txt"
        approval = None
        if profile == "c":
            approval = dict(profile="c", original_sha256=digest(original.read_bytes()),
                            job=str(job.resolve()), user_reply="本篇只用纯 C", time="test",
                            reason="用户指定", impact="没有 DeepSeek 复核", explicit_consent=True)
            for bad in (None, dict(approval, explicit_consent=False), dict(approval, job="elsewhere"),
                        dict(approval, original_sha256="changed"), dict(approval, user_reply=""),
                        dict(approval, user_reply="繼續。"), dict(approval, user_reply="请继续！"),
                        dict(approval, user_reply="不同意"), dict(approval, user_reply="Continue.")):
                with self.assertRaisesRegex(ValueError, "明确同意"):
                    freeze(original, read(p/"blocks.json"), job, profile=profile, approval=bad)
                self.assertFalse(job.exists())
        source = freeze(original,read(p/"blocks.json"),job,profile=profile,approval=approval)
        notes = dict(read(sample/"analysis.json"),source_sha256=source)
        write(job/"analysis.json",notes)
        b = dict(read(sample/"basis.json"), paired_review=True, edit_review=True,
                 review_points=dict(pair=dict(id="P006",kind="parallel",parts=["雨点","屋里"])))
        write(job/"basis.json", b)
        draft = dict(read(p/"translation.json"),analysis_sha256=digest(notes))
        bind(job,"draft",draft)
        revised = deepcopy(draft)
        revised["groups"][5]["fr"] = revised["groups"][5]["fr"].replace("frappent","touchent")
        bind(job,"trial",revised)
        ids = version_data(job,"trial")["scope"]["paragraphs"]
        names = ["bilingual","recheck","second"]
        if profile != "c":
            names += ["ds_bilingual","back","ds_back"]
        for name in names:
            role = name if name != "second" else "recheck"
            path = job/"trial"/name
            packet(job,role,path,"trial")
            self.assertNotIn("review_points", read(path/"input.json"))
            output = [z[3] for z in SAMPLE] if name.endswith("back") else dict(coverage=ids,issues=[])
            write(path/"response.json",output)
            ds = name.startswith("ds_")
            record(job,path,dict(provider="deepseek" if ds else "openai",mode="simulation",session=name,
                model="deepseek-v4-pro" if ds else "gpt-6.3-astra",effort="max" if ds else "medium",
                settings=dict(runtime="omp" if ds else "codex")),"trial")
        first = reconcile(job,"trial")
        self.assertEqual(first["pending"],["point.pair"])
        d = dict(binding_sha256=first["binding_sha256"],items={},back_checks=dict.fromkeys(ids,"模拟"))
        with self.assertRaisesRegex(ValueError,"编号"):
            reconcile(job,"trial",d)
        d["point_checks"] = {"pair":dict(action="待核",reason="尚未核对")}
        with self.assertRaisesRegex(ValueError,"改动说明"):
            reconcile(job,"trial",d)
        d["edits"] = [dict(id="P006",zh="雨点",before="frappent",after="touchent",
                           scope="动作",gain="改句",verdict="待核")]
        self.assertEqual(reconcile(job,"trial",d)["pending"], ["edit.P006","point.pair"])
        d["edits"][0]["verdict"]="保留修改"
        d["point_checks"]["pair"].update(action="保留",parts=[
            dict(zh="雨点",quote="Les gouttes",reading="雨滴"),
            dict(zh="屋里",quote="la pièce",reading="室内")])
        res = reconcile(job,"trial",d)
        self.assertFalse(res["pending"])
        self.assertFalse(res["panel_clear"])
        self.assertNotIn("point_tasks",materials(job,"back","trial")[0])
        if profile!="c":
            del d["back_checks"]
            with self.assertRaisesRegex(ValueError,"两份回译"):
                reconcile(job,"trial",d)

    def test_original_c(self):
        self.trial("c")

    def test_default_profile(self):
        self.trial("c-omp-deepseek")

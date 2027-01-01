"""Public compatibility fixtures only. No model calls and no document approvals."""

import functools
import hashlib
import json
import operator
import subprocess
import sys
import zipfile
from pathlib import Path

from docx import Document
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

install = Path(sys.argv[1]).resolve()
work = Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=False)
tool = install / "runtime/repos/mpi-translations/toolkit"
sm = install / "codex-skills/mpi-supporting-material-reader-gate/scripts"
fixture = tool / "examples/minimal-article"
zh, en = [
    [s.lstrip("# ") for s in (fixture / (name + ".dj")).read_text().splitlines() if s]
    for name in ("source", "target")
]


def run(*args):
    return subprocess.check_output(
        [sys.executable, "-B", *map(str, args)], encoding="utf-8"
    )


def cli(*args):
    return json.loads(run(install / "mpi.py", work, *args))


def task_for(src, kind):
    info = cli("start", src)
    assert info["route_hint"] == kind, info
    return Path(info["task"])


def pairdoc(name, lines):
    d = Document()
    for i, txt in enumerate(lines):
        if i == 0:
            d.add_heading(txt, 0)
        else:
            d.add_paragraph(txt)
    d.save(name)


def slide(name, languages):
    p = Presentation()
    p.slide_height = Inches(5.625)
    p.slide_width = Inches(10 * len(languages))
    s = p.slides.add_slide(p.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = RGBColor.from_string("F5F4ED")
    for n, lang in enumerate(languages):
        for top, height, point, txt, col in [
            (
                0.60,
                0.42,
                13,
                "MPI   /   01                         "
                + ("中文" if lang == zh else "ENGLISH"),
                "8B572C",
            ),
            (1.65, 0.84, 36, lang[0], "16544C"),
            (2.90, 1.80, 26, lang[1], "213E39"),
        ]:
            box = s.shapes.add_textbox(
                Inches(10 * n + 0.7), Inches(top), Inches(8.6), Inches(height)
            )
            frame = box.text_frame
            frame.word_wrap = True
            frame.auto_size = None
            r = frame.paragraphs[0].add_run()
            r.text = txt
            r.font.name = "PingFang TC" if lang == zh else "Arial"
            r.font.size = Pt(point)
            r.font.color.rgb = RGBColor.from_string(col)
    p.save(name)
    q = Presentation(name)
    assert [
        v.text
        for v in q.slides[0].shapes
        if v.has_text_frame and not v.text.startswith("MPI")
    ] == functools.reduce(operator.iadd, languages, [])


def xmap(name, lang):
    sheet = [
        {
            "id": "sheet-mpi",
            "class": "sheet",
            "title": "01",
            "rootTopic": {
                "id": "root-mpi",
                "class": "topic",
                "title": lang[0],
                "structureClass": "org.xmind.ui.logic.right",
                "children": {
                    "attached": [
                        {"id": "topic-mpi", "class": "topic", "title": lang[1]}
                    ]
                },
            },
        }
    ]
    data = {
        "content.json": sheet,
        "metadata.json": {
            "activeSheetId": "sheet-mpi",
            "creator": {"name": "MPI QA", "version": "1"},
        },
        "manifest.json": {"file-entries": {"content.json": {}, "metadata.json": {}}},
    }
    with zipfile.ZipFile(name, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for k, v in data.items():
            z.writestr(k, json.dumps(v, ensure_ascii=False))
    with zipfile.ZipFile(name) as z:
        t = json.loads(z.read("content.json"))[0]["rootTopic"]
        assert (
            t["id"] == "root-mpi" and t["children"]["attached"][0]["id"] == "topic-mpi"
        )
        assert [t["title"], t["children"]["attached"][0]["title"]] == lang


checks = {}
for kind, f in [
    ("article", "正念文章.docx"),
    ("handout", "正念學習.docx"),
    ("slides", "正念簡報.pptx"),
    ("map", "正念導圖.xmind"),
]:
    src = work / f
    if kind == "article":
        pairdoc(src, zh)
    if kind == "handout":
        pairdoc(
            src,
            [zh[0], "学习要求", "阅读《正念练习》。", "思考题", "正念如何帮助我们？"],
        )
    if kind == "slides":
        slide(src, [zh])
    if kind == "map":
        xmap(src, zh)
    task = task_for(src, kind)
    b = task / "build"
    out = task / "output"
    first = out / ("英文版" + src.suffix)
    second = out / ("中英對照版" + src.suffix)
    if kind == "article":
        run(
            tool / "scripts/gen-bilingual.py",
            fixture / "source.dj",
            fixture / "target.dj",
            "--output",
            b / "bilingual.dj",
        )
        for name, dj, file in [
            ("target", fixture / "target.dj", first),
            ("bilingual", b / "bilingual.dj", second),
        ]:
            run(tool / "scripts/dj2docx.py", dj, file, "--kind", name)
            run(
                tool / "scripts/check-docx.py",
                dj,
                file,
                "--output",
                b / (name + "-qa.json"),
            )
    if kind == "handout":
        data = {
            "title": en[0],
            "lesson_number": None,
            "sections": [
                {
                    "role": "study_requirements",
                    "items": ["Read *Mindfulness Practice*."],
                },
                {
                    "role": "reflection_questions",
                    "items": [
                        {"text": "How does mindfulness help us?", "subquestions": []}
                    ],
                },
            ],
        }
        content = b / "content.json"
        content.write_text(json.dumps(data))
        run(sm / "build_supporting_material_docx.py", content, first)
        (b / "validation.json").write_text(
            run(sm / "validate_supporting_material_docx.py", first, content)
        )
        cn = [p.text for p in Document(src).paragraphs]
        english = [p.text for p in Document(first).paragraphs if p.text.strip()]
        assert len(cn) == len(english)
        pairdoc(second, [txt for pair in zip(cn, english) for txt in pair])
        (out / "審閱清單.txt").write_text("格式測試樣本，尚未審閱。", encoding="utf-8")
    if kind == "slides":
        slide(first, [en])
        slide(second, [zh, en])
    if kind == "map":
        xmap(first, en)
    checks[kind] = cli("outputs", task, kind, "--format-only")
    assert (
        hashlib.sha256(src.read_bytes()).digest()
        == hashlib.sha256((task / "source" / src.name).read_bytes()).digest()
    )
    files = checks[kind]["format_check_only"]
    assert len(files) == {"article": 2, "handout": 3, "slides": 2, "map": 1}[kind]
    print(kind, list(files))
(work / "format-results.json").write_text(
    json.dumps(checks, ensure_ascii=False, indent=2)
)

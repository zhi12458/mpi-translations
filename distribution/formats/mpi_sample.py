"""Local synthetic format exercises, no network, provider or manuscript access."""
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

from docx import Document
from pptx import Presentation
import mpi_formats as bridge


def check(lang, root):
    examples = [("慈悲", {"en": "Compassion", "fr": "Compassion", "ja": "慈悲"}[lang]),
                ("如何練習？", {"en": "How can we practise?", "fr": "Comment pratiquer ?", "ja": "どのように実践しますか？"}[lang])]
    slides = Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[0])
    slide.shapes.title.text = examples[0][0]
    slide.placeholders[1].text = examples[1][0]
    slides.save(root / "test.pptx")
    with ZipFile(root / "test.xmind", "x") as z:
        z.writestr("content.json", '[{"id":"s","rootTopic":{"id":"r","title":"慈悲","children":{"attached":[{"id":"q","title":"如何練習？"}]}}}]')
    kinds = ["pptx", "xmind"]
    if lang != "en":
        handout = Document()
        handout.add_heading(examples[0][0], 1)
        handout.add_table(rows=1, cols=1).cell(0, 0).text = examples[1][0]
        handout.save(root / "test.docx")
        kinds.append("docx")
    for kind in kinds:
        work = root / kind
        blocks = bridge.prepare(lang, root / ("test." + kind), work)
        if [b["zh"] for b in blocks] != [e[0] for e in examples]:
            raise ValueError(kind)
        for block, (_, text) in zip(blocks, examples):
            block[lang] = text
        target = work / "mock.json"
        bridge.save(target, {"rows": blocks} if lang == "fr" else blocks)
        files = bridge.render(work, target, work / "out")
        if len([f for f in files if f.endswith("." + kind)]) != (1 if kind == "xmind" else 2):
            raise ValueError(kind)
        print(lang, kind, "format check passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(sys.argv[1], Path(tmp))

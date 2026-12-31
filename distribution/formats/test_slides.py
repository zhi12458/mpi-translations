import io
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

import mpi_slides


class SlideTests(unittest.TestCase):
    def test_preservation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / "測試.pptx"
            p = Presentation()
            title = p.slides.add_slide(p.slide_layouts[0])
            title.shapes.title.text = "標題"
            title.placeholders[1].text = "佛法 Dharma"
            slide = p.slides.add_slide(p.slide_layouts[6])
            table = slide.shapes.add_table(1, 1, 0, 0, Inches(2), Inches(1)).table
            table.cell(0, 0).text = "慈悲"
            group = slide.shapes.add_group_shape()
            box = group.shapes.add_textbox(0, Inches(1), Inches(4), Inches(1))
            para = box.text_frame.paragraphs[0]
            para.add_run().text = "善"
            para.add_run().text = "行"
            link = para.add_run()
            link.text = "資料"
            link.hyperlink.address = "https://example.org/"
            image = io.BytesIO()
            Image.new("RGB", (40, 30), "green").save(image, format="PNG")
            image.seek(0)
            slide.shapes.add_picture(image, 0, Inches(2))
            slide.notes_slide.notes_text_frame.text = "不修改的備註"
            p.save(source)
            before = source.read_bytes()
            rows = mpi_slides.extract(source)
            values = ["標題", "佛法 Dharma", "慈悲", "善行", "資料"]
            self.assertEqual([s["text"] for s in rows], values)
            with self.assertRaises(ValueError):
                mpi_slides.render(source, {}, root, "fr")
            for lang in ("fr", "ja", "en"):
                out = root / lang
                out.mkdir()
                expected = ["Titre", values[1], "Compassion", "Bonne action", "Lien"]
                if lang == "ja":
                    expected = ["題名", values[1], "慈悲", "善行", "リンク"]
                mapping = {row["id"]: txt for row, txt in zip(rows, expected)}
                a, b = mpi_slides.render(source, mapping, out, lang)
                self.assertEqual([s["text"] for s in mpi_slides.extract(a)], expected)
                result = Presentation(b)
                self.assertEqual(result.slide_width, 2 * p.slide_width)
                objs = result.slides[1].shapes
                self.assertEqual(objs[0].table.cell(0, 0).text, values[2])
                self.assertEqual(objs[3].table.cell(0, 0).text, expected[2])
                self.assertEqual(objs[3].left, p.slide_width)
                self.assertEqual(objs[4].left, objs[1].left + p.slide_width)
                self.assertEqual(objs[4].shapes[0].text, expected[3] + expected[4])
                self.assertEqual(objs[4].shapes[0].text_frame.paragraphs[0].runs[-1].hyperlink.address,
                                 "https://example.org/")
                with ZipFile(source) as z, ZipFile(b) as r:
                    for name in z.namelist():
                        if not name.startswith("ppt/slides/slide") and name != "ppt/presentation.xml":
                            self.assertEqual(z.read(name), r.read(name))
                    for n in (1, 2):
                        xml = mpi_slides._xml(r.read(f"ppt/slides/slide{n}.xml"))
                        ids = [v.get("id") for v in xml.iter(mpi_slides.P + "cNvPr")]
                        self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(source.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

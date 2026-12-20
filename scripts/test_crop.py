from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
import pymupdf as pdf
import figureflow_crop as c


class CropTest(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p = Path(t.name)
        self.paper = self.p / "source.pdf"
        with pdf.open() as d:
            page = d.new_page(width=420,height=303)
            page.draw_rect((100,65,255,170),color=(0,0,0),fill=(.18,.46,.66))
            page.insert_text((102,150),"Source panel A",fontsize=12)
            page.add_rect_annot((104,76,180,122))
            page.set_cropbox((40,15,400,285))
            page.set_rotation(90)
            d.save(self.paper)
        self.plan = self.p / "crop-plan.json"
        self.dst = self.p / "evidence"

    def spec(self, coords=(90,50,230,230), hash=None):
        return {"schema":1,"paper_sha256":hash or c.digest(self.paper.read_bytes()),"crops":[
            {"file":"assets/fig1a.png","panel":"Fig. 1a","pdf_page":1,"pdf_box":list(coords),"dpi":216}]}

    def test_rotated_cropped_page_preview_and_exact_native_clip(self):
        full = self.p / "full.png"
        result = c.preview(self.paper,1,full,216)
        self.assertEqual(result["rotation"],90)
        self.assertEqual(result["page_points"],[270,360])
        self.assertEqual(result["pixels"],[810,1080])
        self.plan.write_bytes(c.dump(self.spec()))
        meta = c.crop(self.paper,self.plan,self.dst)
        self.assertEqual(meta["status"],"pending_manual_review")
        crop_file = self.dst/"assets/fig1a.png"
        with Image.open(full) as rendered, Image.open(crop_file) as clip:
            visual_selection = rendered.crop((270,150,690,690))
            self.assertEqual(visual_selection.tobytes(),clip.tobytes())
        record = c.json_read((self.dst/"crop-provenance.json").read_bytes())
        self.assertEqual(record["paper"]["sha256"],result["paper_sha256"])
        self.assertEqual(record["figures"][0]["sha256"],c.digest(crop_file.read_bytes()))
        self.assertEqual(record["figures"][0]["panel"],"Fig. 1a")
        self.assertTrue(c.verify(self.paper,self.plan,self.dst)["reproduced"])
        with self.assertRaisesRegex(ValueError,"须不存在"):
            c.crop(self.paper,self.plan,self.dst)
        with crop_file.open("ab") as f:
            f.write(b"tamper")
        with self.assertRaisesRegex(ValueError,"不一致"):
            c.verify(self.paper,self.plan,self.dst)

    def test_invalid_geometry_hash_and_page_stop_before_output(self):
        for coords,hash,needle in [
            ((-1,20,30,50),None,"超出显示页"),((30,30,55,30),None,"不能为空"),
            ((0,5,40,50),"0"*64,"SHA-256")]:
            with self.subTest(coords=coords,hash=hash):
                self.plan.write_bytes(c.dump(self.spec(coords,hash)))
                with self.assertRaisesRegex(ValueError,needle):
                    c.crop(self.paper,self.plan,self.dst)
                self.assertFalse(self.dst.exists())
        with self.assertRaisesRegex(ValueError,"开始"):
            c.preview(self.paper,0,self.p/"missing.png")

    def test_edge_signal_stays_pending_and_png_remains_exact(self):
        self.plan.write_bytes(c.dump(self.spec((111,72,151,137))))
        result = c.crop(self.paper,self.plan,self.dst)
        self.assertEqual(result["status"],"edge_review_required")
        r=c.json_read((self.dst/"crop-provenance.json").read_bytes())["figures"][0]
        self.assertTrue(r["edge_review"]["touching_sides"])
        self.assertTrue(r["edge_review"]["clipped_pdf_words"])
        self.assertFalse(r.get("approved"))
        self.assertEqual(r["pdf_box"],[111,72,151,137])
        self.assertTrue(c.verify(self.paper,self.plan,self.dst)["reproduced"])


if __name__ == "__main__":
    unittest.main()

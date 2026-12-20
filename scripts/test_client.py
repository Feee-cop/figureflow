import hashlib
import io
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zipfile

import pymupdf
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

import figureflow_client as c
import figureflow_pptmaster_contract as confirm


class ClientTest(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.p = Path(td.name)
        self.fixture(self.p)
        self.archive = self.p / "submission.zip"
        c.pack(self.p, self.archive)

    @staticmethod
    def fixture(p):
        (p / "assets").mkdir()
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((50, 80), "FigureFlow fixture: independent transport check")
            pdf.save(p / "paper.pdf")
        im = Image.new("RGB", (600, 300), "#eff5fb")
        d = ImageDraw.Draw(im)
        d.line([(50,240),(50,42),(548,42)], "#304674", 3)
        d.line([(57,196),(185,172),(317,138),(479,75)], "#304674", 6)
        im.save(p / "assets" / "fig1.png")
        (p / "manifest.json").write_bytes(c.dumps({"schema": 1, "title": "FigureFlow fixture",
            "page_count": 1, "figures": [{"file": "assets/fig1.png", "source": "Fixture Figure 1"}]}))

    def test_retry_receipt_and_no_repost_after_acceptance(self):
        path = self.p / "receipt.json"
        def interrupt(origin, url, data, idem):
            self.assertEqual(path.exists(), True)
            self.assertEqual(c.get_receipt(path)["idempotency_key"], idem)
            self.assertEqual(data, self.archive.read_bytes())
            raise ValueError("synthetic disconnect")
        with patch.object(c, "request", side_effect=interrupt):
            with self.assertRaisesRegex(ValueError, "disconnect"):
                c.submit("http://127.0.0.1:8896", self.archive, path)
        old = c.get_receipt(path)
        with patch.object(c, "request", return_value={"id": "ff_test", "state": "queued"}) as req:
            c.submit("http://127.0.0.1:8896", self.archive, path)
            self.assertEqual(req.call_args.args[-1], old["idempotency_key"])
            self.assertEqual(c.get_receipt(path)["job_id"], "ff_test")
            c.submit("http://127.0.0.1:8896", self.archive, path)
            self.assertEqual(req.call_args.args[-1], "/api/v1/jobs/ff_test")
        mismatch = self.p / "different.zip"
        with zipfile.ZipFile(io.BytesIO(self.archive.read_bytes())) as source, zipfile.ZipFile(mismatch, "w") as z:
            for n in source.namelist():
                z.writestr(n, source.read(n))
            z.comment = b"Different ZIP fingerprint"
        with self.assertRaisesRegex(ValueError, "指纹"):
            c.submit("http://127.0.0.1:8896", mismatch, path)

    def test_reject_insecure_address_and_unregistered_asset(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            c.endpoint("http://example.com")
        with self.assertRaisesRegex(ValueError, "地址"):
            c.endpoint("https://example.com/anything")
        with self.assertRaisesRegex(ValueError, "原始证据图"):
            sc = self.scene()
            sc["slides"][0]["elements"][-1]["file"] = "../escape.png"
            c.verify_scene(sc, c.inspect_bundle(self.archive.read_bytes()), "ff_test")

    def confirm_case(self, work, pages=1):
        # Integration fixture: exercise the actual vendor handler in an isolated temporary case.
        import sys, os
        from pathlib import Path
        sys.path.insert(0,str(Path(os.environ["FF_TEST_MASTER"]) / "scripts"))
        from confirm_ui import server
        d=work/"confirm_ui";d.mkdir(parents=True)
        raw=(self.p/"manifest.json").read_bytes()
        (work/confirm.SESSION).write_bytes(c.dumps({"paper_sha256":c.file_sha(self.p/"paper.pdf"),
                                                     "manifest_sha256":hashlib.sha256(raw).hexdigest()}))
        stage1=confirm.recommendations("Synthetic fixture only",1)
        (d/confirm.FIRST).write_bytes(c.dumps(stage1))
        app=server.create_app(str(work),idle_timeout=0); h=app.test_client()
        response=h.get("/api/recommendations")
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        opts=server._build_template_options(d,recommendation=stage1)[0]
        p1={"stage":"stage1","canvas":"ppt169","options_sha256":opts["options_sha256"],
            "template_selection":{"mode":"free_design","selection_keys":[]},**{k:stage1[k]["value"] for k in ("audience","communication_intent","audience_outcome","core_message","delivery_context")}}
        res=h.post("/api/confirm",json=p1)
        self.assertEqual(res.status_code,200,res.get_data(as_text=True))
        sel=confirm.read(d/"template_selection.json")
        (d/confirm.SECOND).write_bytes(c.dumps(confirm.second(sel,1)))
        recommendation=confirm.second(sel,1)
        card=recommendation["design_directions"]["candidates"][0]
        p2={k:card[k] for k in ("mode","mode_behavior","visual_style","visual_style_behavior","icons","color","typography")}
        p2["typography"]["sizes"]={"title":42,"subtitle":32,"annotation":18}
        p2.update({"stage":"final","canvas":"ppt169","page_count":str(pages),"image_usage":["provided"],"generation_mode":"continuous",
                   "refine_spec":False,"design_spec_depth":"brief","delivery_purpose":"balanced"})
        with patch.object(server.os,"_exit",return_value=None):
            res=h.post("/api/confirm",json=p2)
        self.assertEqual(res.status_code,200,res.get_data(as_text=True))
        confirm.finish_contract(self.p,work)

    def test_workflow_resumes_without_second_post(self):
        work = self.p / "run"
        calls = []
        scene = self.scene()
        def fake(base, path, payload=None, idem=None, **kwargs):
            calls.append((path, idem))
            if path == "/api/v1/jobs":
                self.assertIsNotNone(idem)
                self.assertIsNotNone(payload)
                return {"id":"ff_test", "state":"queued"}
            if path.endswith("/layout"):
                return scene
            if path == "/api/v1/balance":
                return {"available_cents":1950, "held_cents":200, "balance_cents":2150}
            return {"id":"ff_test", "state":"ready", "cost_cents":1050}
        addr = "http://127.0.0.1:8896"
        with patch.object(c, "request", side_effect=fake):
            with self.assertRaisesRegex(ValueError, "未授权"):
                c.workflow(addr, self.p, work)
            self.assertEqual(calls, [])
            self.assertFalse(work.exists())
            self.confirm_case(work)
            q = c.workflow(addr, self.p, work, authorized_submit=True)
            self.assertEqual(q["state"], "queued")
            self.assertEqual(calls[0][0], "/api/v1/jobs")
            self.assertFalse((work / "output.pptx").exists())
            p = c.workflow(addr, self.p, work)
            self.assertEqual(p["state"], "ready")
            self.assertEqual(p["job_id"], "ff_test")
            self.assertEqual(p["credits_at_delivery"],{"used_credits":"10.50","available_credits":"19.50"})
            self.assertTrue(Path(p["layout"]).is_file())
            self.assertEqual(c.load_json((work/"completed.json").read_bytes())["credits_at_delivery"],
                             p["credits_at_delivery"])
            self.assertEqual(len(Presentation(work / "output.pptx").slides), 1)
            self.assertEqual([v[0] for v in calls], ["/api/v1/jobs", "/api/v1/jobs/ff_test",
                             "/api/v1/balance", "/api/v1/jobs/ff_test/layout"])
            c.workflow(addr, self.p, work)
            self.assertEqual(len(calls), 4)
            (work / "layout.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "发生变化"):
                c.workflow(addr, self.p, work)
            self.assertEqual(len(calls), 4)

    def test_workflow_retries_uncertain_response_only_with_authorization(self):
        work = self.p / "run"
        addr = "http://127.0.0.1:8896"
        self.confirm_case(work)
        with patch.object(c, "request", side_effect=ValueError("synthetic disconnect")):
            with self.assertRaisesRegex(ValueError, "disconnect"):
                c.workflow(addr, self.p, work, authorized_submit=True)
        record = c.get_receipt(work / "order.json")
        with patch.object(c, "request", return_value={"id":"ff_test", "state":"failed"}) as request:
            with self.assertRaisesRegex(ValueError, "未授权"):
                c.workflow(addr, self.p, work)
            request.assert_not_called()
            result = c.workflow(addr, self.p, work, authorized_submit=True)
            self.assertEqual(request.call_args.args[-1], record["idempotency_key"])
            self.assertEqual(result["state"], "failed")
            self.assertFalse((work / "output.pptx").exists())

    def test_confirmed_pages_required_before_request(self):
        addr = "http://127.0.0.1:8896"
        work = self.p/"new"
        with patch.object(c, "request") as req:
            with self.assertRaises(ValueError):
                c.workflow(addr,self.p,work,authorized_submit=True)
            self.assertFalse(work.exists())
            self.confirm_case(work)
            manifest = self.p/"manifest.json"
            changed = c.load_json(manifest.read_bytes())
            changed["page_count"] = 2
            manifest.write_bytes(c.dumps(changed))
            with self.assertRaises(ValueError):
                c.workflow(addr,self.p,work,authorized_submit=True)
            req.assert_not_called()

    def test_browser_confirmation(self):
        work=self.p/"browser"
        self.confirm_case(work,pages=12)
        self.assertEqual(confirm.validate_confirmations(work),12)
        transmitted=c.load_json((self.p/"manifest.json").read_bytes())
        self.assertEqual(transmitted["page_count"],12)
        self.assertEqual(transmitted["design_contract"]["stage2"]["page_count"],12)
        self.assertNotIn("confirmed_at",str(transmitted))
        self.assertFalse((work/"order.json").exists())

    def test_local_layout_cannot_finish_queued_order(self):
        addr = "http://127.0.0.1:8896"
        work = self.p/"foreign-layout"
        self.confirm_case(work)
        with patch.object(c,"request",return_value={"id":"ff_test","state":"queued"}) as req:
            c.workflow(addr,self.p,work,authorized_submit=True)
            (work/"layout.json").write_bytes(c.dumps(self.scene()))
            self.assertEqual(c.workflow(addr,self.p,work)["state"],"queued")
        self.assertFalse((work/"output.pptx").exists())
        foreign = self.scene()
        foreign["slides"][0]["background"] = "000000"
        with patch.object(c,"get_job",side_effect=[{"state":"ready","cost_cents":800}, foreign]), \
             patch.object(c,"account_credits",return_value={"available_credits":"22.00"}):
            with self.assertRaises(ValueError):
                c.workflow(addr,self.p,work)
        self.assertFalse((work/"output.pptx").exists())

    @staticmethod
    def scene():
        return {"schema": 1, "job_id": "ff_test", "slides": [{"background":"F7FAFE",
            "elements": [
                {"type":"rect","color":"304674","box":[0.055,0.08,0.89,0.018]},
                {"type":"text","text":"FigureFlow transport fixture","pt":32,"color":"263650","bold":True,"box":[0.055,0.13,0.89,0.1]},
                {"type":"text","text":"Editable PowerPoint text","pt":19,"color":"425D82","bold":False,"box":[0.055,0.26,0.89,0.06]},
                {"type":"image","file":"assets/fig1.png","box":[0.055,0.35,0.89,0.57]}]}]}

    def test_editable_deck_integrity(self):
        layout = self.p / "layout.json"
        receipt = self.p / "receipt.json"
        output = self.p / "test.pptx"
        receipt.write_bytes(c.dumps({"schema":1,"endpoint":"http://127.0.0.1:8896",
            "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest(),
            "idempotency_key":"demo-figureflow","job_id":"ff_test"}))
        layout.write_bytes(c.dumps(self.scene()))
        c.assemble(self.archive, layout, receipt, output)
        self.assertIsNone(zipfile.ZipFile(output).testzip())
        d = Presentation(output)
        self.assertEqual(len(d.slides), 1)
        self.assertEqual(d.slide_width * 9, d.slide_height * 16)
        shapes = d.slides[0].shapes
        self.assertEqual([s.shape_type for s in shapes], [MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.TEXT_BOX,
            MSO_SHAPE_TYPE.TEXT_BOX, MSO_SHAPE_TYPE.PICTURE])
        self.assertEqual(shapes[1].text_frame.text, "FigureFlow transport fixture")
        self.assertLess(abs(shapes[-1].width / shapes[-1].height - 2), 0.00001)
        self.assertEqual(shapes[-1].image.blob, (self.p/"assets"/"fig1.png").read_bytes())
        edited = self.p / "edited.pptx"
        shapes[1].text_frame.paragraphs[0].runs[0].text = "Edited independently"
        d.save(edited)
        self.assertEqual(Presentation(edited).slides[0].shapes[1].text_frame.text, "Edited independently")


if __name__ == "__main__":
    unittest.main()

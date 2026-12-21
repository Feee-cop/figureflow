import os
from pathlib import Path
import hashlib
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from figureflow_mouse_delivery import live_delivery, locate_runner, MARKER, MOUSE_DRAWING_ENV
from figureflow_client import file_sha

JOB = "ffj_" + "a" * 32

class MouseDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "order"
        self.work.mkdir()
        self.install = self.root / "mouse-cluster-drawing"
        (self.install / "scripts").mkdir(parents=True)
        (self.install / "scripts/run_ppt_path_playback.ps1").write_text("# fake")
        (self.work / "layout.json").write_text("{}")
        (self.work / "submission.zip").write_bytes(b"submitted")
        with zipfile.ZipFile(self.work / "output.pptx", "w") as z:
            z.writestr("ppt/presentation.xml", "fixture")
        self.ready = {
            "job_id":JOB, "slides": 2, "bundle_sha256":file_sha(self.work/"submission.zip"),
            "layout_sha256":file_sha(self.work/"layout.json"),
            "pptx_sha256":file_sha(self.work/"output.pptx"), "credits_at_delivery":{"used":"1.50"}
        }
        (self.work / "order.json").write_text(json.dumps({
            "schema":1, "job_id":JOB,"sha256":self.ready["bundle_sha256"],
            "endpoint":"https://figureflow.fig-svg.top","idempotency_key":"b"*32
        }))
        (self.work / "completed.json").write_text(json.dumps(self.ready))

    def test_canonical_environment_override_and_explicit_path(self):
        with patch.dict(os.environ, {MOUSE_DRAWING_ENV: str(self.install)}, clear=True):
            self.assertEqual(locate_runner(None), (self.install / "scripts/run_ppt_path_playback.ps1").resolve())
            with self.assertRaisesRegex(ValueError, "--mouse-drawing-dir"):
                locate_runner(self.root / "missing")

    def test_default_lookup_supports_new_and_existing_installations(self):
        installed = self.root / ".codex" / "skills"
        fresh_root = installed / self.install.name
        legacy_root = installed / "_".join(("cell", "su7"))
        script = Path("scripts/run_ppt_path_playback.ps1")
        (legacy_root / script.parent).mkdir(parents=True)
        (legacy_root / script).write_text("# existing")
        with patch.object(Path, "home", return_value=self.root), patch.dict(os.environ, {}, clear=True):
            self.assertEqual(locate_runner(None), (legacy_root / script).resolve())
            (fresh_root / script.parent).mkdir(parents=True)
            (fresh_root / script).write_text("# canonical")
            self.assertEqual(locate_runner(None), (fresh_root / script).resolve())

    def test_no_file_delivered_before_live_completed_and_retry_is_once(self):
        calls=[]
        def player(runner, source, target):
            calls.append(runner)
            self.assertFalse((self.work / MARKER).exists())
            self.assertEqual(source, (self.work / "output.pptx").resolve())
            shutil.copyfile(source, target)
            return True
        result=live_delivery(self.work,self.install,player=player)
        self.assertEqual(result["state"], "mouse-draw-completed")
        self.assertFalse(Path(result["pptx"]).samefile(self.work / "output.pptx"))
        self.assertEqual(live_delivery(self.work,self.install,player=player),result)
        self.assertEqual(len(calls),1)

    def test_saved_partial_output_without_success_does_not_release(self):
        def player(runner, source, target):
            shutil.copyfile(source, target)
            return False
        with self.assertRaisesRegex(ValueError,"暂不发 PPT"):
            live_delivery(self.work,self.install,player=player)
        self.assertFalse((self.work/MARKER).exists())
        self.assertTrue((self.work/"output.pptx").exists())

    def test_layout_mismatch_never_starts_playback(self):
        (self.work/"layout.json").write_text('{"other":true}')
        with self.assertRaisesRegex(ValueError,"同一笔"):
            live_delivery(self.work,self.install,player=lambda *a:self.fail("must not start"))

if __name__ == "__main__":
    unittest.main()

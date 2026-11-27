import argparse
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import gta_vision as vision
import gta_youtube_upload as uploader

class PipelineTests(unittest.TestCase):
    def test_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"a.png",Path(tmp)/"b.png"
            Image.new("RGB",(40,40),"black").save(a)
            Image.new("RGB",(40,40),"white").save(b)
            self.assertAlmostEqual(vision.motion_score(a,a),0)
            self.assertAlmostEqual(vision.motion_score(a,b),1)
    def test_rights_required(self):
        args=vision.parser().parse_args(["--video","missing.mp4"])
        with self.assertRaisesRegex(ValueError,"permission"):
            vision.process(args)
    def test_upload_review_required(self):
        with patch.object(uploader,"oauth") as oauth:
            with self.assertRaisesRegex(ValueError,"Review"):
                uploader.run(argparse.Namespace(confirm_review=False))
            oauth.assert_not_called()
    def test_invalid_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,"YouTube"):
                vision.download("https://example.com/video",Path(tmp))
    def test_motion_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            frames=[]
            for i in range(4):
                p=Path(tmp)/f"{i}.png"
                Image.new("RGB",(40,40),(i*60,)*3).save(p)
                frames.append((i*30,p))
            self.assertEqual(len(vision.select_candidates(frames,2,0,1)),2)
if __name__=="__main__":
    unittest.main()

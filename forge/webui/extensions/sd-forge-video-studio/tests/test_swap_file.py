"""A finished video is put in place even while another program reads it (a thumbnail, an antivirus, a player).

Windows refuses to replace a file that is open elsewhere. Replace a character ended in "PermissionError: Access is denied"
after ten minutes of work, with the whole video already written (2026-12-13).
"""
from pathlib import Path
import ast
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from videostudio.engine import pipeline  # noqa: E402


class SwapFile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.video, self.sound = (str(Path(self.folder.name) / n) for n in ("a.mp4", "a-sound.mp4"))
        Path(self.video).write_bytes(b"silent")
        Path(self.sound).write_bytes(b"with sound")

    def test_it_waits_for_the_reader(self):
        reader = open(self.video, "rb")
        threading.Timer(0.8, reader.close).start()
        pipeline.swap_sound(self.sound, self.video, wait=10)
        self.assertEqual(Path(self.video).read_bytes(), b"with sound")
        self.assertFalse(Path(self.sound).exists())

    @unittest.skipUnless(sys.platform == "win32", "only Windows refuses")
    def test_a_video_that_is_done_is_never_an_error(self):
        with open(self.video, "rb"):
            began = time.monotonic()
            pipeline.swap_sound(self.sound, self.video, wait=0.6)
            self.assertLess(time.monotonic() - began, 5)
            with self.assertRaises(PermissionError):
                pipeline.swap_file(self.sound, self.video, wait=0.1)
        self.assertEqual(Path(self.video).read_bytes(), b"silent")
        self.assertEqual(Path(self.sound).read_bytes(), b"with sound")

    def test_every_engine_waits(self):
        """No engine replaces a finished video by itself, and the names it uses are there."""
        for name in ("animate", "environment", "h3_pipeline", "ltx_pipeline"):
            text = (ROOT / "videostudio" / "engine" / f"{name}.py").read_text(encoding="utf8")
            self.assertNotIn("os.replace(with_sound", text, name)
            for helper in ("swap_sound", "swap_file"):
                if f" {helper}(" in text:
                    imported = {a.name for n in ast.walk(ast.parse(text)) if isinstance(n, ast.ImportFrom) for a in n.names}
                    self.assertIn(helper, imported, name)


if __name__ == "__main__":
    unittest.main()

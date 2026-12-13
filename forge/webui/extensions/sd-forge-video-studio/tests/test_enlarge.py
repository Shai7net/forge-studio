"""Enlarging the finished video: RTX Video Super Resolution in a process of its own, Real-ESRGAN when it cannot run."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videostudio.engine import post  # noqa: E402

FRAMES = np.random.default_rng(1).integers(0, 255, (5, 48, 32, 3), np.uint8)
# stands in for rtx_enlarge.py: every pixel twice, and a word on stderr as NVIDIA's libraries do
DOUBLE = """import sys
import numpy as np
w, h, tw, th = map(int, sys.argv[1:5])
sys.stderr.write("hello")
while len(data := sys.stdin.buffer.read(w * h * 3)) == w * h * 3:
    frame = np.frombuffer(data, np.uint8).reshape(h, w, 3)
    sys.stdout.buffer.write(frame.repeat(2, 0).repeat(2, 1).tobytes())
"""


class Enlarge(unittest.TestCase):
    def run_with(self, script, spare=""):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "rtx_enlarge.py").write_text(script)
            with patch.object(post, "__file__", str(Path(folder) / "post.py")):
                return post.enlarge(FRAMES, f"rtx|{sys.executable}|{spare}", 2.0, None)

    def test_every_frame_comes_back_in_order(self):
        self.assertTrue(np.array_equal(self.run_with(DOUBLE), FRAMES.repeat(2, 1).repeat(2, 2)))

    def test_a_card_that_refuses_gets_the_other_model(self):
        with patch.object(post, "enlarge_model", return_value="real-esrgan") as other:
            self.assertEqual(self.run_with("raise SystemExit('no RTX card')", spare=__file__), "real-esrgan")
            self.assertEqual(other.call_args[0][1], __file__)
        self.assertIs(self.run_with("raise SystemExit(1)"), FRAMES)    # nothing to fall back on: the size stays

    def test_what_can_enlarge(self):
        self.assertTrue(post.can_enlarge(f"rtx|{sys.executable}|"))
        self.assertTrue(post.can_enlarge(__file__))
        for nothing in (None, "", "rtx|nowhere.exe|", "gone.pth"):
            self.assertFalse(post.can_enlarge(nothing))


if __name__ == "__main__":
    unittest.main()

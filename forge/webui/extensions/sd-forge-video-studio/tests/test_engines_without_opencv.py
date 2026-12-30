"""The MiniMax-H3 and LTX engines have no OpenCV: the shared finishing code has to load without it.

0.1.14 imported cv2 at the top of post.py, so every H3 and LTX render failed after the whole video was made.
"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CODE = """
import sys
sys.modules['cv2'] = None
sys.path.insert(0, r'{root}')
import numpy as np
from videostudio.engine import pipeline, post
frames = np.zeros((2, 16, 16, 3), np.uint8)
assert pipeline.finish({{}}, frames, None, lambda *a, **k: None) is frames
for name in {modules}:
    __import__('videostudio.engine.' + name)
"""


class WithoutOpenCV(unittest.TestCase):
    def test_finish_and_the_engines_load(self):
        code = CODE.format(root=ROOT, modules=['h3_pipeline', 'h3_lora', 'h3_edit', 'place_comp', 'ltx_pipeline'])
        result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])


if __name__ == '__main__':
    unittest.main()

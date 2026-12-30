"""FILM at the finished size (960x1728) needs about 2.1 GB of the card. After MiniMax-H3 drew, ComfyUI's dynamic memory
still held most of it, and FILM spilled into the computer's memory: over 7 s a frame instead of 0.7 (2026-12-21). It now
works in strips across the height when there is no room for a whole frame."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videostudio.engine import post  # noqa: E402

GB = 2**30


class Strips(unittest.TestCase):
    def test_a_whole_frame_when_it_fits(self):
        self.assertEqual(post.film_strips(1728, 960, 6 * GB), 1)
        self.assertEqual(post.film_strips(864, 480, 1 * GB), 1)

    def test_strips_when_it_does_not(self):
        self.assertEqual(post.film_strips(1728, 960, int(1.5 * GB)), 2)
        self.assertEqual(post.film_strips(1728, 960, int(1.0 * GB)), 4)

    def test_never_more_than_eight(self):
        self.assertEqual(post.film_strips(1728, 960, 0), 8)

    def test_the_measured_sizes_fit_their_estimate(self):
        for (h, w), used in (((864, 480), 0.64), ((1216, 672), 1.14), ((1728, 960), 2.14)):
            self.assertGreater(post.film_room(h, w), used * GB)


if __name__ == "__main__":
    unittest.main()

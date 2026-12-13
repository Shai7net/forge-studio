"""Replace the environment: the copy of a person the model draws stands a few pixels away from the filmed one. It must
not show through (two buttons, a blue hem), and what the matte took along by mistake still must go."""
import sys
import unittest
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videostudio.engine import h3_edit as e  # noqa: E402

H, W, SCALE = 256, 192, 192 / 768 * 2.5     # the scale of a 480-pixel video


def person(top):
    """A brown coat with a dark button over blue trousers, on sand."""
    x = torch.full((1, H, W, 3), 0.7)
    x[:, top:top + 200, 40:150] = torch.tensor([0.45, 0.33, 0.22])
    x[:, top + 120:top + 200, 40:150] = torch.tensor([0.08, 0.12, 0.3])
    x[:, top + 60:top + 72, 90:102] = 0.05
    weave = torch.rand(1, 200, 110, 1, generator=torch.Generator().manual_seed(1)) * 0.06
    x[:, top:top + 200, 40:150] += weave
    return x


class MovedCopy(unittest.TestCase):
    def setUp(self):
        self.film, self.drawn = person(30), person(24)          # drawn 6 pixels higher
        self.people = torch.zeros(1, H, W)
        self.people[:, 30:230, 40:150] = 1
        self.face = torch.zeros_like(self.people)
        self.moved, self.there = e.brought_over(self.film, self.drawn, self.people > 0.5, SCALE)

    def test_the_copy_is_moved_onto_the_film(self):
        inside = (slice(None), slice(60, 200), slice(60, 130))
        before = (self.drawn - self.film).abs()[inside].max()
        after = (self.moved - self.film).abs()[inside].mean()
        self.assertGreater(before, 0.3)
        self.assertLess(after, 0.01)
        self.assertEqual(self.there[0, 100, 95], 1)
        self.assertEqual(self.there[0, 10, 95], 0)

    def test_the_film_keeps_its_button_and_its_hem(self):
        share = e.film_share(self.people, self.face, self.film, self.drawn, self.moved, self.there, SCALE)
        self.assertGreater(share[0, 80:110, 85:107].min(), 0.95)     # both buttons
        self.assertGreater(share[0, 135:165, 70:120].min(), 0.95)    # both hems

    def test_what_is_not_there_in_the_drawing_goes(self):
        self.film[:, 160:225, 85:105] = torch.tensor([1.0, 0.9, 0.5])     # the old street between the legs
        moved, there = e.brought_over(self.film, self.drawn, self.people > 0.5, SCALE)
        share = e.film_share(self.people, self.face, self.film, self.drawn, moved, there, SCALE)
        self.assertLess(share[0, 175:205, 92:98].max(), 0.1)

    def test_the_old_place_is_hidden_when_a_picture_shows_the_new_one(self):
        shown = e.without_place(self.film, (self.people * 255).byte(), SCALE)
        self.assertTrue(torch.equal(shown[0, 60:200, 60:130], self.film[0, 60:200, 60:130]))
        self.assertTrue((shown[0, :, :15] == 0.5).all())

    def test_another_colour_is_not_light(self):
        def change(a, b):
            return (torch.tensor(b) / torch.tensor(a)).log()[None, :, None, None]
        self.assertGreater(e.is_light(change([0.4, 0.3, 0.2], [0.52, 0.39, 0.26])).item(), 0.8)      # brighter
        self.assertGreater(e.is_light(change([0.4, 0.3, 0.2], [0.44, 0.3, 0.19])).item(), 0.8)       # a little warmer
        self.assertLess(e.is_light(change([0.45, 0.33, 0.22], [0.08, 0.12, 0.3])).item(), 0.01)      # trousers


if __name__ == "__main__":
    unittest.main()

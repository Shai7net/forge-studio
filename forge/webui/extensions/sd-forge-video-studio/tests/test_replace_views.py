"""Replace a character with the character's views from Characters: which view each part gets (no model needed).

Run: webui\\venv\\Scripts\\python.exe -m unittest discover -s extensions\\sd-forge-video-studio\\tests -p test_replace_views.py
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from videostudio import sheets  # noqa: E402
from videostudio.engine import animate_prep as ap  # noqa: E402


def person(nose=(0, -150), shoulders=(-60, 60), face=True, hips=True, ears=(True, True)):
    """133 keypoints of one person around (500, 500): x of the person's left and right shoulders (the left one on the
    picture's right when they face the camera), the nose's offset."""
    k = np.zeros((133, 3), np.float32)
    cx, cy = 500, 500
    k[5] = (cx + shoulders[1], cy - 100, .9)   # left shoulder
    k[6] = (cx + shoulders[0], cy - 100, .9)   # right shoulder
    if hips:
        k[11] = (cx + shoulders[1] * .6, cy + 100, .9)
        k[12] = (cx + shoulders[0] * .6, cy + 100, .9)
    if face:
        k[0] = (cx + nose[0], cy + nose[1], .9)
        k[1] = (cx + nose[0] + 10, cy + nose[1] - 10, .9)
        k[2] = (cx + nose[0] - 10, cy + nose[1] - 10, .9)
    k[3, 2] = .9 if ears[0] else .1
    k[4, 2] = .9 if ears[1] else .1
    return k


class Facing(unittest.TestCase):
    def test_front_back_and_profiles(self):
        self.assertEqual(ap.facing(person()), "front")
        # from behind DWPose still "sees" a face (2026-12-11, a man at a truck): the shoulders' order decides
        self.assertEqual(ap.facing(person(shoulders=(60, -60))), "back")
        self.assertEqual(ap.facing(person(shoulders=(60, -60), face=False)), "back")
        self.assertEqual(ap.facing(person(nose=(-40, -150), shoulders=(-15, 15))), "left")
        self.assertEqual(ap.facing(person(nose=(40, -150), shoulders=(15, -15))), "right")
        # a profile without the nose: the one ear seen is on the back of the head
        self.assertEqual(ap.facing(person(face=False, shoulders=(-10, 10), ears=(True, False))), "right")
        self.assertIsNone(ap.facing(np.zeros((133, 3))))

    def test_parts_vote(self):
        kps = [person()] * 60 + [person(shoulders=(60, -60))] * 80 + [np.zeros((133, 3))] * 20
        self.assertEqual(ap.facings(kps, [(0, 77), (72, 77), (144, 9), (150, 9)]), ["front", "back", "back", "back"])


class Views(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        folder = os.path.join(self.root, "output", "characters", "THE GOOD WORD", "Elena", "views")
        os.makedirs(folder)
        for name in ("04-body-front", "05-body-side", "06-body-back", "01-face"):
            Image.new("RGB", (8, 8)).save(os.path.join(folder, name + ".png"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_from_characters(self):
        url = "file=output/characters/THE%20GOOD%20WORD/Elena/views/{}.png?v=1"
        sent = json.dumps({"name": "Elena", "views": [
            {"name": "face", "url": url.format("01-face")}, {"name": "body-front", "url": url.format("04-body-front")},
            {"name": "body-side", "url": url.format("05-body-side")}, {"name": "body-back", "url": url.format("06-body-back")},
            {"name": "back", "url": url.format("missing")}]})
        views = sheets.character_views(sent, self.root)
        self.assertEqual(sorted(views), ["back", "front", "side"])
        self.assertTrue(views["side"].endswith("05-body-side.png") and os.path.isfile(views["side"]))
        self.assertEqual(sheets.character_views("", self.root), {})
        self.assertEqual(sheets.character_views("not json", self.root), {})

    def test_view_for_mirrors_a_profile(self):
        folder = os.path.join(self.root, "views")
        side = os.path.join(folder, "side.png")
        os.makedirs(folder)
        Image.fromarray(np.tile(np.arange(8, dtype=np.uint8)[None, :, None] * 30, (8, 1, 3))).save(side)
        views = {"front": "front.png", "side": side, "back": "back.png"}
        cache = {"side_facing": "left"}  # what DWPose read on the side view
        self.assertEqual(ap.view_for("left", views, {}, None, folder, cache), side)
        mirrored = ap.view_for("right", views, {}, None, folder, cache)
        self.assertNotEqual(mirrored, side)
        a, b = np.asarray(Image.open(side)), np.asarray(Image.open(mirrored))
        self.assertTrue((a[:, ::-1] == b).all())
        self.assertEqual(ap.view_for("back", views, {}, None, folder, cache), "back.png")
        self.assertEqual(ap.view_for("front", views, {}, None, folder, cache), "front.png")
        self.assertEqual(ap.view_for("back", {"front": "front.png"}, {}, None, folder, cache), "front.png")


if __name__ == "__main__":
    unittest.main()

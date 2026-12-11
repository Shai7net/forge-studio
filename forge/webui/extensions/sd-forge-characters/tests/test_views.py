"""Characters: the HD views of a sheet, the Ideogram captions and the job's clock (no model, no Forge).

Run: webui\\venv\\Scripts\\python.exe -m unittest discover -s extensions\\sd-forge-characters\\tests
"""

import json
import os
import shutil
import sys
import tempfile
import time
import types
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# no Forge here: the upscaler list is empty, so the views are enlarged by Lanczos
if "modules.shared" not in sys.modules:
    sys.modules.setdefault("modules", types.ModuleType("modules"))
    sys.modules["modules.shared"] = types.SimpleNamespace(sd_upscalers=[])
    sys.modules["modules"].shared = sys.modules["modules.shared"]

from forgecharacters import BUILTIN_TEMPLATE, engines, library, parts, sheet  # noqa: E402

CHARACTER = {"name": "Rex", "summary": "A detective dog.", "style": "Premium stylized 3D animation",
             "appearance": "A beagle in a brown trench coat and a fedora", "avoid": "text"}


class Layout(unittest.TestCase):
    def test_builtin_layout_has_every_view_inside_the_sheet(self):
        views = parts.builtin_layout()
        self.assertEqual(len(views), 19)
        self.assertEqual([v["name"] for v in views[:3]], ["front", "side", "back"])
        self.assertEqual(views[-1]["name"], "close-up")
        for v in views:
            y1, x1, y2, x2 = v["box"]
            self.assertTrue(0 <= y1 < y2 <= 1000 and 0 <= x1 < x2 <= 1000, v)
            self.assertTrue(v["label"] and v["pose"], v)

    def test_builtin_template_is_known_by_its_picture(self):
        self.assertTrue(parts.is_builtin(BUILTIN_TEMPLATE))
        root = tempfile.mkdtemp()
        try:
            copy = os.path.join(root, "copy.png")
            shutil.copy(BUILTIN_TEMPLATE, copy)
            self.assertTrue(parts.is_builtin(copy))  # the same picture uploaded again
            self.assertEqual(len(parts.layout(copy)), 19)
        finally:
            shutil.rmtree(root)

    def test_each_skeleton_of_a_users_template_is_a_view(self):
        from PIL import ImageDraw
        im = Image.new("RGB", (900, 600), "black")
        d = ImageDraw.Draw(im)
        for x in (100, 400, 700):  # three skeletons, a thin floor line under all of them
            d.line([(x, 80), (x, 420)], fill="white", width=6)
            d.line([(x - 60, 200), (x + 60, 200)], fill="white", width=6)
        d.line([(20, 470), (880, 470)], fill="white", width=1)
        boxes = parts.find_views(im)
        figures = [b for b in boxes if b[2] - b[0] > 300]
        self.assertEqual(len(figures), 3)
        self.assertLess(figures[0][1], figures[1][1])
        self.assertLess(figures[1][1], figures[2][1])

    def test_builtin_template_cut_by_itself_matches_its_layout_roughly(self):
        with Image.open(BUILTIN_TEMPLATE) as im:
            boxes = parts.find_views(im)
        self.assertGreaterEqual(len(boxes), 12)  # the figures and the heads come apart

    def test_crop_box_widens_and_stays_inside(self):
        self.assertEqual(parts.crop_box([0, 0, 1000, 1000], (1024, 1032)), (0, 0, 1024, 1032))
        m = parts.MARGIN
        self.assertEqual(parts.crop_box([100, 200, 300, 400], (1000, 1000)), (200 - m, 100 - m, 400 + m, 300 + m))

    def test_a_neighbours_hand_in_the_margin_is_painted_over(self):
        from PIL import ImageDraw
        sheet = Image.new("RGB", (1000, 1000), (216, 213, 211))
        d = ImageDraw.Draw(sheet)
        d.rectangle([450, 100, 550, 400], fill=(200, 120, 40))   # the figure, in the middle of its box
        d.rectangle([605, 250, 640, 270], fill=(230, 170, 140))  # the next figure's hand, at the box's edge
        view = {"name": "side", "box": [50, 400, 450, 620]}
        cut = parts.cut_view(sheet, view, [view], parts.background(sheet))
        x1, y1 = parts.crop_box(view["box"], sheet.size)[:2]
        self.assertEqual(cut.getpixel((500 - x1, 200 - y1)), (200, 120, 40))  # the figure stays
        self.assertEqual(cut.getpixel((620 - x1, 260 - y1)), (216, 213, 211))  # the hand is gone


class MakeViews(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.sheet = os.path.join(self.root, "sheet-7.png")
        with Image.open(BUILTIN_TEMPLATE) as im:
            im.convert("RGB").resize((512, 516)).save(self.sheet)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_views_are_made_large_and_kept_with_the_character(self):
        job = engines.Job(parts.plan(1, parts.HD, klein_loaded=True))
        data = parts.make_views(self.sheet, BUILTIN_TEMPLATE, parts.HD, job, CHARACTER)
        folder = parts.folder_of(self.sheet)
        self.assertEqual(folder, os.path.join(self.root, "sheet-7.views"))
        self.assertEqual(len(data["views"]), 19)
        self.assertEqual(data["mode"], parts.HD)
        with Image.open(os.path.join(folder, data["views"][0]["file"])) as front:
            self.assertEqual(max(front.size), parts.LONG_SIDE)
        with Image.open(os.path.join(folder, parts.HD_SHEET)) as big:
            self.assertEqual(big.size, (1024, 1032))
        self.assertFalse(os.path.exists(folder + ".tmp"))
        # saved: the views go with it, and its own folder is where new ones would go
        cid = library.save(self.root, "Film", "Rex", self.sheet, {"character": CHARACTER}, views=folder)
        c = library.load(self.root, cid)
        self.assertEqual(parts.folder_of(c["sheet"]), os.path.join(c["folder"], "views"))
        self.assertEqual(len(parts.read(os.path.join(c["folder"], "views"))["views"]), 19)

    def test_stop_leaves_no_half_folder(self):
        job = engines.Job(parts.plan(1, parts.HD, klein_loaded=True))
        job.cancel.set()
        with self.assertRaises(engines.Stopped):
            parts.make_views(self.sheet, BUILTIN_TEMPLATE, parts.HD, job, CHARACTER)
        self.assertIsNone(parts.read(parts.folder_of(self.sheet)))


class IdeogramCaptions(unittest.TestCase):
    def test_layout_caption_puts_each_view_in_its_box(self):
        views = parts.builtin_layout()
        cap = sheet.ideogram_caption(CHARACTER, views, pictures=2)
        json.dumps(cap)
        elements = cap["compositional_deconstruction"]["elements"]
        self.assertEqual(len(elements), 19)
        self.assertEqual(elements[0]["bbox"], views[0]["box"])
        self.assertIn("image 1", elements[0]["desc"])
        self.assertIn("beagle", cap["high_level_description"])
        style = cap["style_description"]
        self.assertEqual(list(style)[:2], ["aesthetics", "lighting"])
        self.assertEqual(style["medium"], "3d_render")
        self.assertNotIn("photo", style)

    def test_photo_style_and_picture_only_character(self):
        only = dict(sheet.FROM_REFERENCE)
        only["style"] = "Photorealistic, natural light"
        cap = sheet.ideogram_caption(only, parts.builtin_layout(), pictures=1)
        self.assertEqual(cap["style_description"]["medium"], "photograph")
        self.assertIn("reference images", cap["high_level_description"])

    def test_instruction_for_a_users_template(self):
        cap = sheet.ideogram_instruction(CHARACTER, pictures=1)["instruction_caption"]
        self.assertIn("image 1", cap["high_level_instruction"])
        self.assertIn("image 2", cap["high_level_instruction"])
        json.dumps(cap)


class JobClock(unittest.TestCase):
    def test_share_follows_the_stages(self):
        job = engines.Job([("a", 10), ("b", 30), ("skip", 0)])
        self.assertEqual(job.share(), 0)
        job.stage("a", "A")
        job.part(0.5)
        self.assertAlmostEqual(job.share(), 5 / 40)
        job.stage("b", "B")
        job.part(1.0)
        self.assertAlmostEqual(job.share(), 0.99)  # never 100% before it is done
        job.started = time.time() - 20
        self.assertIsNotNone(job.left())
        self.assertEqual(engines.clock(75), "1:15")
        self.assertEqual(engines.clock(9.4), "9 s")


if __name__ == "__main__":
    unittest.main()

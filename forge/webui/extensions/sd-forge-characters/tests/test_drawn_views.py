"""Characters: the drawn views (each pose drawn on its own, full size), without a model or Forge.

Run: webui\\venv\\Scripts\\python.exe -m unittest discover -s extensions\\sd-forge-characters\\tests
"""

import json
import os
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forgecharacters import engines, parts, sheet  # noqa: E402

CHARACTER = {"name": "Elena", "summary": "An elegant woman in a red suit.", "style": "Premium stylized 3D animation",
             "appearance": "A slender woman with long black-brown hair in a red pantsuit", "avoid": "text"}


class DrawnViews(unittest.TestCase):
    def test_templates(self):
        views = parts.view_templates()
        self.assertEqual([v["name"] for v in views], ["face", "face-3q", "face-profile", "body-front", "body-side",
                                                      "body-back", "above", "below"])
        for v in views:
            with Image.open(v["path"]) as im:
                self.assertEqual(im.size, (v["width"], v["height"]), v["name"])
                a = np.asarray(im.convert("RGB"))
            lit = a.max(axis=2) > 0
            self.assertGreater(lit.mean(), 0.003, v["name"])       # a skeleton is drawn
            self.assertLess(lit.mean(), 0.2, v["name"])            # on black
            white = (a.min(axis=2) > 240).sum()                    # the face's dots are white
            if v["framing"] == "head":
                self.assertGreater(white, 300, v["name"])
        # the back has no face: no nose, no eyes (red / magenta) in the head's area, only the ears
        with Image.open(parts.view_templates(["body-back"])[0]["path"]) as im:
            a = np.asarray(im.convert("RGB")).astype(int)
        nose = (a[..., 0] > 200) & (a[..., 1] < 30) & (a[..., 2] < 30)
        self.assertEqual(int(nose[:300].sum()), 0)
        # chosen by name or by label
        self.assertEqual([v["name"] for v in parts.view_templates(["Face close-up", "below"])], ["face", "below"])

    def test_plan(self):
        klein = parts.plan(2, parts.DRAWN, klein_loaded=True, model=engines.KLEIN, views=["face", "below"])
        self.assertEqual([k for k, _ in klein], ["klein_views_load", "views0", "views1"])
        self.assertEqual(dict(klein)["views0"], parts.SECONDS["hd_sheet"] + 2 * parts.SECONDS["view_klein"])
        self.assertEqual(dict(klein)["klein_views_load"], 0)
        ideo = parts.plan(1, parts.DRAWN, klein_loaded=False, model=engines.IDEOGRAM)
        self.assertEqual(dict(ideo)["views0"], parts.SECONDS["hd_sheet"] + parts.SECONDS["ideogram_load"] +
                         8 * parts.SECONDS["view_ideogram"])
        self.assertIn(parts.DRAWN, parts.MODES)

    def test_create_keeps_the_chosen_views(self):
        """ui.create once reused `views` for the template's boxes, so every Create with Drawn views (the default)
        stopped on "TypeError: unhashable type: 'dict'" before drawing (0.1.14 to 0.1.18). There, `views` is only the
        chosen view names."""
        import ast
        with open(os.path.join(os.path.dirname(parts.__file__), "ui.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        create = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "create")
        given = [ast.unparse(n.value) for n in ast.walk(create) if isinstance(n, ast.Assign)
                 for t in n.targets if isinstance(t, ast.Name) and t.id == "views"]
        self.assertEqual(len(given), 1, given)
        self.assertIn("view_templates", given[0])
        with self.assertRaises(TypeError):                      # what the boxes did to the plan
            parts.plan(1, parts.DRAWN, klein_loaded=True, model=engines.KLEIN, views=parts.builtin_layout())

    def test_klein_prompt(self):
        face = parts.view_templates(["face-profile"])[0]
        text = json.loads(sheet.view_prompt(CHARACTER, face, face=True, photos=2))
        p = text["prompt"]
        self.assertTrue(p.startswith("Head and shoulders close-up in profile facing left"))
        self.assertIn("red pantsuit", p)
        self.assertIn("reference pictures 3 to 4 are photographs", p)
        self.assertIn("skeleton in the last reference picture (picture 5)", p)  # sheet, face, 2 photos, skeleton
        self.assertIn("head-and-shoulders portrait", p)
        self.assertIn("several figures", text["negative_prompt"])
        body = parts.view_templates(["body-back"])[0]
        p = json.loads(sheet.view_prompt(CHARACTER, body))["prompt"]
        self.assertIn("(picture 2)", p)
        self.assertIn("to the feet", p)

    def test_ideogram_caption(self):
        for v in parts.view_templates():
            cap = sheet.view_caption(CHARACTER, v, face=True)
            (el,) = cap["compositional_deconstruction"]["elements"]
            self.assertTrue(el["desc"].startswith(v["pose"]))
            self.assertIn("image 2 is a close-up of the same face", el["desc"])
            y1, x1, y2, x2 = el["bbox"]
            self.assertTrue(0 <= y1 < y2 <= 1000 and 0 <= x1 < x2 <= 1000)
            ratio = (x2 - x1) * v["width"] / ((y2 - y1) * v["height"])  # the figure's box in pixels
            self.assertLess(ratio, 1.0 if v["framing"] == "body" else 1.0001, v["name"])
            self.assertEqual(cap["style_description"]["medium"], "3d_render")


if __name__ == "__main__":
    unittest.main()

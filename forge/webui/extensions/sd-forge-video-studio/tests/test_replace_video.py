"""Replace video: what the model is told, the area of an object, and the way from the tab to the two jobs."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1]))
from videostudio import h3, replace, ui  # noqa: E402
from videostudio.engine import animate_prep, h3_edit  # noqa: E402


class Words(unittest.TestCase):
    def test_people_are_told_apart_by_their_place(self):
        self.assertEqual(replace.who(0, 1), "the person")
        self.assertEqual([replace.who(i, 2) for i in (0, 1)], ["the person on the left", "the person on the right"])
        self.assertEqual(replace.who(1, 3), "the person in the middle")
        self.assertEqual(replace.who(3, 5), "the fourth person from the left")

    def test_pictures_are_numbered_over_all_characters(self):
        text = replace.swap_prompt([dict(person=0, views=["back"]), dict(person=1, words="a girl in a denim jacket")], 2)
        self.assertIn("The person on the left in <Video 1> is replaced by the character in <Picture 1>", text)
        self.assertIn("<Picture 2> from the back", text)
        self.assertIn("The person on the right in <Video 1> is replaced by the character in <Picture 3>", text)
        self.assertIn("The character in <Picture 3>: a girl in a denim jacket.", text)
        self.assertIn("None of the people who were replaced", text)
        self.assertNotIn("None of the people", replace.swap_prompt([dict(person=0)], 2))

    def test_place_and_object(self):
        self.assertIn("replaced by the place in <Picture 1>", replace.place_prompt("", picture=True))
        self.assertIn("The new place: a beach.", replace.place_prompt("a beach", picture=True))
        self.assertNotIn("Picture", replace.place_prompt("a beach"))
        self.assertIn("In the distance: a volcano.", replace.place_prompt("a beach", far="a volcano."))
        self.assertNotIn("<Picture", replace.object_prompt("replace", "a red coat", old="the brown coat"))
        self.assertIn("the object in <Picture 1>", replace.object_prompt("add", "", picture=True))
        self.assertIn("without the lamp", replace.object_prompt("remove", "", old="the lamp"))


class DownloadButton(unittest.TestCase):
    def shown(self, missing=(), finish=(), ready=True):
        with patch.object(replace, "missing", lambda kind: list(missing)), \
                patch.object(replace, "finish_missing", lambda: list(finish)), \
                patch.object(h3, "runtime_ready", lambda: ready):
            return ui.download_shown(), ui.missing_markdown("swap")

    def test_it_is_there_whenever_the_text_beside_it_speaks_of_it(self):
        """After an update to 0.1.21 MiniMax-H3 is here and SeedVR2 is not: the text named a button that was hidden."""
        self.assertEqual(self.shown(), (False, "MiniMax-H3 files: all here."))
        for state in (dict(finish=["seedvr2_model"]), dict(finish=["big_lama"]), dict(ready=False),
                      dict(missing=["sam2"]), dict(missing=["sam2"], finish=["big_lama"])):
            shown, text = self.shown(**state)
            self.assertTrue(shown, state)
            self.assertIn("Download the missing files", text)


class Area(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(1)
        wall = rng.integers(0, 255, (160, 200, 3), np.uint8)
        # the camera slides: every frame is the same wall, 2 pixels further
        self.frames = np.stack([wall[:120, 2 * i:2 * i + 120] for i in range(8)])
        self.paint = np.zeros((120, 120), np.uint8)
        self.paint[40:70, 60:90] = 1

    def test_a_painted_place_moves_with_the_wall(self):
        area = animate_prep.object_area(self.frames, self.paint, "add", None, None, lambda *a, **k: None)
        xs = np.nonzero(area[-1].any(0))[0]
        self.assertAlmostEqual(xs.mean(), 74.5 - 14, delta=1.5)
        self.assertAlmostEqual(area[-1].sum(), 900, delta=90)

    def test_a_stroke_means_the_whole_thing(self):
        def mask(width, height):
            m = np.zeros((120, 120), bool)
            m[20:20 + height, 30:30 + width] = True
            return m

        stroke = mask(6, 40)
        half, coat, woman = (mask(20, 50), 0.61), (mask(40, 50), 0.80), (mask(40, 90), 0.93)
        self.assertEqual(animate_prep.object_choice([half, coat, woman], stroke), 1)
        self.assertEqual(animate_prep.object_choice([(half[0], 0.2), coat], stroke), 1)   # a poor part, a clear thing
        self.assertEqual(animate_prep.object_choice([coat, woman], stroke), 0)
        self.assertIsNone(animate_prep.object_choice([], stroke))

    def test_the_encoder_covers_a_side_with_the_fewest_pixels(self):
        for length in (240, 352, 480, 640, 864, 1280):
            tile = h3_edit.tile_of(length)
            self.assertEqual(tile % 16, 0)
            self.assertLessEqual(tile, 480)
            count = 1 if tile >= length else -(-(length - 64) // (tile - 64))
            self.assertGreaterEqual(count * tile - 64 * (count - 1), length)
        self.assertEqual([h3_edit.tile_of(n) for n in (480, 864, 640)], [480, 464, 352])

    def test_nothing_painted_is_said(self):
        with self.assertRaisesRegex(RuntimeError, "Nothing is marked"):
            animate_prep.object_area(self.frames, self.paint * 0, "replace", None, None, None)

    def test_a_removed_thing_is_not_shown_to_the_model(self):
        frames = np.full((2, 120, 120, 3), 90, np.uint8)
        frames[:, 40:70, 60:90] = 255
        area = np.repeat(self.paint[None], 2, 0)
        hidden = animate_prep.without(frames, area)
        self.assertLess(hidden[:, 45:65, 65:85].max(), 110)
        self.assertTrue((hidden[:, :20] == 90).all())


class Flow(unittest.TestCase):
    """The tab's inputs go to a preparation and then to MiniMax with everything it needs; Wan stays when chosen."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = self.temp.name
        self.video, self.picture = os.path.join(root, "film.mp4"), os.path.join(root, "dog.png")
        Path(self.video).write_bytes(b"film")
        Image.new("RGB", (64, 96), (200, 100, 50)).save(self.picture)
        self.jobs = []

        def run(spec, details, out, nothing, cancelled=None, on_job=None, share=None):
            self.jobs.append(spec)
            yield out("working")
            if spec["mode"] != "prepare":
                return os.path.join(root, "done.mp4")
            Path(spec["prepared_out"]).write_bytes(b"x")
            return dict(prepared=spec["prepared_out"], people=2, lost=0, frames=72,
                        characters=[dict(pictures=[s["character_image"]], views=[]) for s in spec.get("swaps", [])])

        queue = types.ModuleType("modules.call_queue")
        import threading
        queue.queue_lock = threading.Lock()
        for target in (patch.object(ui, "_run_job", run), patch.object(ui, "JOBS_DIR", os.path.join(root, "jobs")),
                       patch.object(ui, "OUTPUT_DIR", os.path.join(root, "out")),
                       patch.object(ui, "video_info", lambda p: (1080, 1920, 3.0, True)),
                       patch.object(replace, "missing", lambda kind: []), patch.object(h3, "runtime_ready", lambda: True),
                       patch.object(h3, "runtime_paths", lambda: ("comfy", "custom")),
                       patch.object(ui, "env_fetch_helpers", lambda: None), patch.object(ui.runner, "busy", lambda: False),
                       patch.dict(sys.modules, {"modules": types.ModuleType("modules"), "modules.call_queue": queue})):
            target.start()
            self.addCleanup(target.stop)
        ui._PREPARED.clear()

    def run_tab(self, mode, prompt="", engine=replace.ENGINE_H3, extra=(), environment=None, thing=None):
        replaced = [self.video, self.picture, "1", 0, 3, "480p", "16", "Box", True, 6, True, "1", ui.WHO[0], False]
        more = [value for item in (list(extra) + [(None, "-", "")] * 3)[:3] for value in item]
        environment = environment or [None, None, 0, 5, "", "", True, 1, True, "", []]
        thing = thing or [None, None, 0, 3, "", None, "", True]
        args = ([None] * ui.MAX_PICTURES + [""] * (ui.MAX_PICTURES - 1)
                + ["9:16 portrait", "", 25, 6, None, prompt, "", "480p", 5, 7, "Wan", 4, 5, 1, "euler", True, "auto", 0, 0,
                   False, "Off", "None", 1, "None", 1, [], False, ""]
                + replaced + [None] * ui.MAX_INGREDIENTS + [ui.ING_AUTO, None, None, True, None] + more
                + environment + ["", True]
                + [engine, next(iter(replace.QUALITY)), next(iter(replace.SPEED)), next(iter(replace.PEOPLE))] + thing)
        return list(ui.generate(mode, 1, *args))

    def test_a_character(self):
        self.run_tab("replace", "a beagle detective", extra=[(self.picture, "2", "a girl")])
        prepare, edit = self.jobs
        self.assertEqual((prepare["mode"], prepare["edit"], len(prepare["swaps"])), ("prepare", "swap", 2))
        self.assertEqual((edit["h3_edit"], edit["steps"], edit["width"] % 32, edit["height"] % 32), ("swap", 4, 0, 0))
        self.assertEqual([os.path.basename(l["path"]) for l in edit["h3_loras"]],
                         [os.path.basename(h3.path("h3_fusion")), os.path.basename(h3.path("h3_swap"))])
        self.assertEqual(len(edit["reference_images"]), 2)
        self.assertIn("a beagle detective", edit["prompt"])
        self.run_tab("replace", "a beagle detective", extra=[(self.picture, "2", "a girl")])
        self.assertEqual(len(self.jobs), 3)  # the same video and pictures are not prepared again

    def test_a_place(self):
        self.run_tab("environment", "a beach", environment=[self.video, None, 0, 3, "", "", True, 1, True, "a ship", []])
        self.assertEqual([j.get("edit") or j["h3_edit"] for j in self.jobs], ["place", "place"])
        self.assertEqual(self.jobs[1]["people"], "lit")
        self.assertIn("a ship", self.jobs[1]["prompt"])

    def test_an_object(self):
        mask = Image.new("RGB", (64, 96))
        thing = [self.video, dict(image=mask, mask=mask), 0, 3, "Add something new there", None, "", True]
        said = self.run_tab("object", "a hat", thing=thing)
        self.assertIn("Paint over", str(said[-1][0]))
        mask = mask.copy()
        mask.paste((255, 255, 255), (10, 10, 30, 30))
        thing[1] = dict(image=mask, mask=mask)
        self.run_tab("object", "a hat", engine=replace.ENGINE_WAN, thing=thing)  # an object is always MiniMax
        self.assertEqual((self.jobs[0]["action"], self.jobs[1]["h3_edit"]), ("add", "object"))

    def test_a_character_with_no_person_chosen_takes_the_next(self):
        extra = [("a.png", "-", " a girl "), (None, "3", "nobody"), ("b.png", "2", ""), ("c.png", None, "")]
        self.assertEqual(ui.more_characters(extra, 1), [("a.png", 2, "a girl"), ("b.png", 1, ""), ("c.png", 3, "")])
        self.assertEqual(ui.more_characters(None, 1), [])

    def test_what_to_remove_may_stand_in_the_prompt(self):
        self.assertIn("without a street lamp:", replace.object_prompt("remove", "a street lamp."))
        self.assertIn("without the lamp:", replace.object_prompt("remove", "something", old="the lamp"))
        self.assertIn("without the marked object:", replace.object_prompt("remove", ""))

    def test_old_preparations_do_not_pile_up(self):
        with tempfile.TemporaryDirectory() as jobs, patch.object(ui, "JOBS_DIR", jobs):
            made = {}
            for name, age in (("now", 0), ("before", 0), ("another-forge", 0), ("last-week", 7 * 86400)):
                file = Path(jobs) / "inputs" / name / "shot.npz"
                file.parent.mkdir(parents=True)
                file.write_bytes(b"frames")
                os.utime(file, (file.stat().st_mtime - age,) * 2)
                made[name] = file
            with patch.dict(ui._PREPARED, {"key": (str(made["before"].parent), {})}, clear=True):
                ui.forget_preparations(str(made["now"].parent))
                self.assertEqual(ui._PREPARED, {})
            self.assertEqual([n for n, f in made.items() if f.exists()], ["now", "another-forge"])

    def test_wan_is_first_until_minimax_is_set_up(self):
        for gone, ready, engine in (([], True, replace.ENGINE_H3), (["h3_ref_model"], True, replace.ENGINE_WAN),
                                    ([], False, replace.ENGINE_WAN)):
            with patch.object(replace, "missing", lambda kind, gone=gone: gone), \
                    patch.object(h3, "runtime_ready", lambda ready=ready: ready), \
                    patch.object(ui.models, "replace_missing", lambda: ["wan_animate"]):
                self.assertEqual(ui.default_engine(), engine)
        for place in ("the EU", "UK", "South Korea", "the USA"):
            self.assertIn(place, replace.LICENSE)

    def test_wan_stays_when_chosen(self):
        with patch.object(ui, "generate_replace", lambda *a, **k: iter(["wan"])):
            self.assertEqual(self.run_tab("replace", engine=replace.ENGINE_WAN), ["wan"])


if __name__ == "__main__":
    unittest.main()

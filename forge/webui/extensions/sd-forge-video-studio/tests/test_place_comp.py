"""Replace the environment with MiniMax-H3, the finish at full size (engine/place_comp.py): the filmed people's edge
without the old street, their new light steady while they walk, and the film read again at the finished size."""
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videostudio.engine import h3_edit, place_comp as pc  # noqa: E402
from videostudio import comp  # noqa: E402
from videostudio.replace import lama_file  # noqa: E402

ORANGE, WHITE, NIGHT = torch.tensor([0.8, 0.45, 0.1]), torch.tensor([0.95, 0.95, 0.95]), torch.tensor([0.05, 0.06, 0.1])


def frame(h=64, w=64):
    """A person (orange) on a white street, with a soft edge two pixels wide: the film and its matte."""
    alpha = torch.zeros(1, 1, h, w)
    alpha[..., 16:48, 20:44] = 1
    alpha[..., 16:48, 18:20] = torch.tensor([0.33, 0.66])
    alpha[..., 16:48, 44:46] = torch.tensor([0.66, 0.33])
    film = alpha * ORANGE.view(1, 3, 1, 1) + (1 - alpha) * WHITE.view(1, 3, 1, 1)
    return film, alpha


class Edge(unittest.TestCase):
    def test_fill_keeps_what_is_known_and_spreads_it(self):
        values = torch.rand(1, 3, 40, 50, generator=torch.Generator().manual_seed(3))
        known = torch.zeros(1, 1, 40, 50)
        known[..., 10:20, 10:20] = 1
        out = pc.fill(values, known)
        self.assertLess((out - values)[..., 10:20, 10:20].abs().max(), 1e-5)
        self.assertTrue(torch.isfinite(out).all())
        lo, hi = values[..., 10:20, 10:20].amin((2, 3)), values[..., 10:20, 10:20].amax((2, 3))
        self.assertTrue(((out[..., 35, 45] >= lo[0] - 1e-4) & (out[..., 35, 45] <= hi[0] + 1e-4)).all())

    def test_the_old_street_leaves_the_edge(self):
        film, alpha = frame()
        clean = pc.without_street(film, alpha)
        edge = clean[0, :, 30, 18:20]                       # 2/3 and 1/3 white before
        self.assertLess((edge - ORANGE.view(3, 1)).abs().max(), 0.02)

    def test_no_light_outline_on_a_dark_new_place(self):
        film, alpha = frame()
        place = NIGHT.view(1, 3, 1, 1).expand_as(film).clone()
        ideal = alpha * ORANGE.view(1, 3, 1, 1) + (1 - alpha) * place
        old = film * alpha + place * (1 - alpha)            # the film's own edge pixels, as before
        new = pc.comp(film, alpha, place, wrap_radius=2.0)
        rim = (slice(None), slice(None), slice(20, 44), slice(18, 20))
        self.assertGreater((old - ideal)[rim].mean(), 0.1)   # white street in the edge: a light outline
        self.assertLess((new - ideal)[rim].abs().mean(), 0.03)

    def test_inside_is_the_film_and_outside_the_place(self):
        film, alpha = frame()
        place = NIGHT.view(1, 3, 1, 1).expand_as(film).clone()
        new = pc.comp(film, alpha, place, wrap_radius=2.0)
        self.assertLess((new[..., 30, 32] - ORANGE).abs().max(), 0.01)
        self.assertLess((new[..., 5, 5] - NIGHT).abs().max(), 1e-5)


class DrawnRim(unittest.TestCase):
    """MiniMax-H3 draws a thin light outline round the people it keeps; a shadow at their feet is the place's own."""

    def setUp(self):
        if not torch.cuda.is_available():
            self.skipTest("no card")

    def test_the_light_outline_goes_and_a_shadow_stays(self):
        h, w = 96, 96
        place = torch.full((1, 3, h, w), 0.45)
        place[..., ::4, :] = 0.5                              # a pattern in the place
        people = torch.zeros(1, h, w)
        people[:, 20:70, 30:60] = 1
        drawn = place.clone()
        drawn[..., 20:70, 28:30] = 0.95                         # a light line down their left side (2 px: 0.008 of 96)
        drawn[..., 70:73, 30:60] = 0.1                          # their shadow on the ground under them
        out = pc.without_rim(drawn.cuda(), people.cuda()).cpu()
        self.assertLess((out[..., 25:65, 28:30] - place[..., 25:65, 28:30]).abs().max(), 0.06)
        self.assertLess(out[..., 70:73, 32:58].max(), 0.11)
        self.assertLess((out[..., :, 70:] - drawn[..., :, 70:]).abs().max(), 1e-6)   # the place further out: as drawn

    def test_a_light_band_beside_a_leg_goes_without_a_dark_line(self):
        """2026-12-21: about 10 px at 480p of the road drawn 35% lighter along a trouser leg; it goes, the leaves in it
        stay, and the band's far end does not become a dark line."""
        h, w = 400, 400                                          # the band reaches 0.025 x 400 = 10 px
        place = torch.full((1, 3, h, w), 0.4)
        place[..., 7::9, :] = 0.25                               # leaves on the road
        people = torch.zeros(1, h, w)
        people[:, 50:350, 100:200] = 1
        people[:, 50:350, 200] = 0.3                             # a soft edge: dark in the drawing, part of the people
        drawn = place.clone()
        drawn[..., 100:300, 200] = 0.05
        lift = torch.linspace(1.4, 1.0, 11)                      # light at the leg, fading over the band
        drawn[..., 100:300, 201:212] = place[..., 100:300, 201:212] * lift
        out = pc.without_band(drawn.cuda(), people.cuda()).cpu()
        rows = slice(120, 280)
        self.assertLess((out[..., rows, 201:206] / place[..., rows, 201:206]).mean(), 1.12)       # was 1.36
        self.assertGreater((out[..., rows, 206:216] / place[..., rows, 206:216]).min(), 0.92)     # no dark line
        leaves = out[0, 0, rows, 203][(torch.arange(120, 280) % 9) == 7]
        self.assertLess(leaves.max(), out[0, 0, rows, 203].median() - 0.05)                       # the leaves stay
        self.assertLess((out[..., :, 260:] - drawn[..., :, 260:]).abs().max(), 1e-6)             # further out: as drawn

    @staticmethod
    def strip():
        """A 480 x 480 place with leaves, people down the middle (x 200..280)."""
        place = torch.full((1, 3, 480, 480), 0.5)
        place[:, 0] = 0.6
        place[..., 3::7, :] = 0.4
        people = torch.zeros(1, 480, 480)
        people[:, :, 200:280] = 1
        return place, people

    def test_the_glow_takes_off_light_and_keeps_a_shadow(self):
        """2026-12-21: a darker ring at the feet counted as a glow of -0.4 and was lifted: a golden line round the
        shoes. Only light comes off. (The model draws its glow all round the people: here on both sides.)"""
        place, people = self.strip()
        shadow, light = place.clone(), place.clone()
        for side in (slice(194, 200), slice(280, 286)):
            shadow[..., side] *= 0.5
            light[..., side] *= 1.6
        for drawn, low, high in ((shadow, 0.24, 0.31), (light, 0.45, 0.62)):
            out = pc.unglowed(drawn.movedim(1, -1), people).movedim(-1, 1)
            got = out[0, 1, 40:440, 280:286].mean()
            self.assertGreater(got, low)
            self.assertLess(got, high)

    def test_a_sunny_lawn_on_one_side_is_not_a_glow(self):
        """2026-12-22: a lit lawn beside a coat, with a dark trunk further out, was dimmed to a dark patch with a
        sharp edge."""
        place, people = self.strip()
        place[:, :, 200:300, 280:310] *= 1.6
        out = pc.unglowed(place.movedim(1, -1), people).movedim(-1, 1)
        self.assertGreater((out[..., 200:300, 280:310] / place[..., 200:300, 280:310]).min(), 0.9)
        steps = (out / place)[..., 281:400].diff(dim=-1).abs().max()
        self.assertLess(steps, 0.03)                                                # and no line where it ends

    def test_the_place_beside_them_is_not_moved_with_the_copy(self):
        """2026-12-22: the move of the copy bent the lines of the path beside a coat and left a seam 30 px out."""
        place, people = self.strip()
        copy = torch.tensor([0.15, 0.12, 0.1])[:, None, None]
        drawn, moved = place.clone(), place.roll(9, 2)      # moved: the leaves' lines 9 px lower
        drawn[:, :, :, 206:286], moved[:, :, :, 200:280] = copy, copy       # the model's copy, 6 px to the right
        out = pc.better_of(moved.cuda(), drawn.cuda(), people.cuda()).cpu()
        beside = [slice(20, 460), slice(288, 400)]
        self.assertLess((out - place)[(..., *beside)].abs().max(), 0.01)
        self.assertLess((out - place)[:, :, 20:460, 281:285].abs().mean(), 0.12)    # the strip of copy: covered
        self.assertGreater((out - drawn)[:, :, 20:460, 281:285].abs().mean(), 0.2)

    def test_the_people_and_their_copies_are_painted_out_of_the_place(self):
        """2026-12-22, with LaMa: nothing of the model's copy, of its light outline or of the people is left in what it
        sees, and the place further out is the drawing to the last bit."""
        place, people = self.strip()
        there = torch.zeros(1, 480, 480)
        there[:, :, 206:290] = 1                                # the copy stands 10 px to the right
        drawn = place.clone()
        drawn[:, :, :, 206:290] = 0.1
        drawn[:, :, :, 290:296] = 1.0                           # and its light outline
        seen = {}

        def paint(picture, hole):
            seen["left"] = (picture - place).abs() * (1 - hole)
            return place

        out = pc.painted_over(drawn.cuda(), there.cuda(), people.cuda(), lambda p, h: paint(p.cpu(), h.cpu()).cuda()).cpu()
        self.assertEqual(seen["left"].max(), 0)
        self.assertLess((out - place)[..., 200:297].abs().max(), 0.02)
        self.assertTrue(torch.equal(out[..., 310:], drawn[..., 310:]))

    def test_the_glow_comes_off_without_a_tint(self):
        """2026-12-22: grey asphalt beside a trouser leg, red leaves further out: colour by colour it came out pink."""
        place, people = self.strip()
        texture = place.mean(1, keepdim=True)
        place = texture * torch.tensor([1.0, 0.95, 0.9])[None, :, None, None]
        for far in (slice(0, 160), slice(320, 480)):                            # red leaves: less green and blue there
            place[..., far] = texture[..., far] * torch.tensor([1.0, 0.45, 0.3])[None, :, None, None]
        out = pc.unglowed(place.movedim(1, -1), people).movedim(-1, 1)
        near = (..., slice(40, 440), slice(281, 300))
        tint = (out[near].mean((0, 2, 3)) / place[near].mean((0, 2, 3)))
        self.assertLess(tint.max() / tint.min(), 1.02)

    def test_a_gap_opens_only_when_both_models_see_it(self):
        """2026-12-22: the old street shone between an arm and a coat; SAM's outline goes over such gaps."""
        core = np.zeros((200, 200), np.float32)
        core[20:180, 40:160] = 1
        soft = core.copy()
        soft[60:120, 60:66] = 0.2                       # the gap: thin, RVM not quite sure of it
        soft[60:120, 120:140] = 0.1                     # a dark coat on a dark street: only RVM misses it
        behind = (core < 0.5).astype(np.uint8)
        behind[55:125, 57:69] = 1
        holes = comp.gaps(core, soft)
        c, s = comp.open_gaps(core, soft, holes, behind)
        out = np.maximum(s, c)
        self.assertLess(out[70:110, 61:65].max(), 0.1)
        self.assertGreater(out[60:120, 120:140].min(), 0.95)
        self.assertGreater(out[60:120, 75:115].min(), 0.95)

    def test_specks_are_no_gaps(self):
        core, soft = np.ones((100, 100), np.float32), np.ones((100, 100), np.float32)
        soft[50:54, 50:54] = 0
        self.assertFalse(comp.gaps(core, soft).any())

    def test_the_drawn_shadow_under_the_feet_stays(self):
        place = torch.full((1, 3, 200, 120), 0.6)
        there = torch.zeros(1, 200, 120)
        there[:, 40:150, 40:80] = 1                       # a person, and the model's copy in the same place
        place[..., 40:150, 40:80] = 0.9                   # in light clothes
        place[..., 152:175, 40:80] = 0.1                  # its shadow under the feet
        place[..., 40:150, 82:86] = 1.0                   # a light outline beside it
        plain = lambda p, hole: torch.full_like(p, 0.6)   # what LaMa would paint
        with mock.patch.object(pc, "PAINTED", 0.09):      # 11 px here
            out = pc.painted_over(place, there, there, plain)
        self.assertLess(float(out[..., 154:175, 45:75].max()), 0.15)
        self.assertLess(float((out[..., 60:120, 82:86] - 0.6).abs().max()), 0.02)

    def test_the_edge_of_a_drawn_shoe_under_the_feet_goes(self):
        place = torch.full((1, 3, 200, 120), 0.6)
        there = torch.zeros(1, 200, 120)
        there[:, 40:150, 40:80] = 1
        place[..., 40:157, 40:80] = 0.05                  # black, and its sole reaches 7 px below the outline
        with mock.patch.object(pc, "PAINTED", 0.09):
            out = pc.painted_over(place, there, there, lambda p, hole: torch.full_like(p, 0.6))
        self.assertGreater(float(out[..., 150:175, 45:75].min()), 0.5)

    def test_a_gap_of_one_frame_is_closed_and_a_real_one_stays(self):
        matte = np.zeros((6, 200, 120), np.uint8)
        matte[:, 20:180, 30:90] = 255                     # a person
        outlines = matte.astype(np.float32) / 255
        matte[2:5, 60:100, 40:50] = 0                     # between an arm and a coat, for three frames
        matte[3, 150:165, 60:75] = 0                      # the shine on a shoe, for one
        matte[4, 120:135, 60:75] = 0                      # one frame, right before a cut: the next shot's gap is not its
        matte[5, 120:135, 60:75] = 0
        self.assertEqual(comp.close_blinks(matte, outlines, cuts=[5]), 2)
        self.assertTrue((matte[2:5, 62:98, 42:48] == 0).all())
        self.assertGreater(int(matte[3, 150:165, 60:75].min()), 240)
        self.assertGreater(int(matte[4, 120:135, 60:75].min()), 240)
        self.assertTrue((matte[:, :20] == 0).all())

    def test_lama_keeps_the_colours_of_the_place(self):
        """2026-12-22: left in training mode, its fills came out 70 to 120 levels lighter and bluish."""
        path = lama_file()
        if not path:
            self.skipTest("LaMa's file is not here")
        g = torch.Generator().manual_seed(2)
        place = torch.tensor([0.6, 0.35, 0.15])[None, :, None, None] + (torch.rand(1, 1, 256, 256, generator=g) - 0.5) * 0.1
        hole = torch.zeros(1, 1, 256, 256)
        hole[..., 90:150, 90:150] = 1
        out = pc.filler(path)((place * (1 - hole)).cuda(), hole.cuda()).cpu()
        shift = (out - place)[..., 90:150, 90:150].mean((2, 3)).abs().max()
        self.assertLess(shift, 0.04)

    def test_without_lamas_file_the_simpler_way(self):
        self.assertIsNone(pc.filler(None))
        self.assertIsNone(pc.filler("nowhere/big-lama.safetensors"))

    def test_a_small_gap_between_two_legs_keeps_its_drawing(self):
        """All of the gap is within the band, so there is no place beyond it to compare with (2026-12-22: it became a
        flat patch in the colour of something far away)."""
        place, people = self.strip()
        people[:, 200:260, 236:244] = 0
        place[:, :, :, :190] = 0.1                                                  # the far place is dark
        out = pc.without_band(pc.without_overhang(pc.without_rim(place.cuda(), people.cuda()), people.cuda()),
                              people.cuda()).cpu()
        self.assertLess((out - place)[:, :, 202:258, 237:243].abs().max(), 0.02)

    def test_a_wider_copy_goes_and_a_shadow_stays(self):
        """The model drew the coat 6 px wider than the filmed one (2026-12-21): beside the hem, the place again; on the
        other side, the shadow it drew (darker, in the place's own colour) stays."""
        place, people = self.strip()
        drawn = place.clone()
        drawn[:, :, :, 200:280] = torch.tensor([0.75, 0.7, 0.65])[:, None, None]   # the copy under the people
        drawn[:, :, 40:440, 280:286] = torch.tensor([0.75, 0.7, 0.65])[:, None, None]
        drawn[:, :, 40:440, 194:200] = place[:, :, 40:440, 194:200] * 0.55
        out = pc.without_overhang(drawn.cuda(), people.cuda()).cpu()
        coat = (out[..., 60:420, 281:286] - place[..., 60:420, 281:286]).abs().mean()
        self.assertLess(coat, 0.06)                                                 # was 0.2
        self.assertLess((out[..., 60:420, 194:200] - drawn[..., 60:420, 194:200]).abs().max(), 0.02)

    def test_the_drawing_as_it_was_where_the_move_pushed_the_copy_out(self):
        place, people = self.strip()
        copy = torch.tensor([0.75, 0.7, 0.65])[:, None, None]
        drawn = place.clone()
        drawn[:, :, :, 200:280] = copy
        moved = drawn.clone()
        moved[:, :, :, 280:288] = copy                                              # pushed 8 px out
        out = pc.better_of(moved.cuda(), drawn.cuda(), people.cuda()).cpu()
        self.assertLess((out[..., 40:440, 281:288] - place[..., 40:440, 281:288]).abs().mean(), 0.04)
        self.assertLess((out[..., :, 300:] - moved[..., :, 300:]).abs().max(), 1e-6)

    def test_distances(self):
        people = torch.zeros(1, 21, 21, dtype=torch.bool)
        people[0, 10, 10] = True
        far = pc.distances(people, 8)
        self.assertEqual(far[0, 10, 10], 0)
        self.assertEqual(far[0, 10, 13], 3)
        self.assertEqual(far[0, 0, 0], 8)


class SteadyPlace(unittest.TestCase):
    """What LaMa paints behind the people, frame after frame, while the camera walks."""

    def place(self, n=12, h=96, w=96, step=1.0):
        """A place with broad and fine detail that moves `step` px a frame to the left, and a hole in its middle."""
        import torch.nn.functional as F
        rng = torch.Generator().manual_seed(5)
        broad = F.interpolate(torch.rand(1, 3, 14, 20, generator=rng), (h, w + 40), mode="bicubic", align_corners=False)
        wide = (0.3 + 0.3 * broad + 0.1 * h3_edit.blur(torch.rand(1, 3, h, w + 40, generator=rng), 1.0)).clamp(0, 1)
        frames = torch.cat([wide[..., round(i * step):round(i * step) + w] for i in range(n)])
        hole = torch.zeros(n, 1, h, w)
        hole[..., 30:70, 38:58] = 1
        return frames, hole

    def test_the_motion_of_the_place_is_found(self):
        frames, hole = self.place(step=2.0)
        grey = frames.mean(1, keepdim=True)
        flow = pc.moved_by(grey[:1], grey[1:2], 1 - hole[:1], 1 - hole[1:2])
        inner = flow[..., 12:-12, 12:-12]
        self.assertLess((inner[:, 0] - 2).abs().mean(), 0.25)       # also in the hole, where nothing is seen
        self.assertLess(inner[:, 1].abs().mean(), 0.25)

    def test_a_flash_in_one_painting_does_not_show(self):
        frames, hole = self.place()
        painted = frames.clone()
        flashed = (slice(6, 9), slice(None), slice(40, 60), slice(42, 54))
        painted[flashed] = 0.98                                     # a hole of sky for three frames
        steady = pc.Steady()
        out = torch.cat([steady(frames[i:i + 1], painted[i:i + 1], hole[i:i + 1]) for i in range(len(frames))])
        self.assertGreater(float((painted - frames)[flashed].mean()), 0.35)
        self.assertLess(float((out - frames)[flashed].mean().abs()), 0.08)
        seen = (1 - hole).expand_as(frames) > 0
        self.assertTrue(torch.equal(out[seen], frames[seen]))       # what the drawing shows is not touched

    def test_a_steady_painting_keeps_its_texture(self):
        frames, hole = self.place()
        steady = pc.Steady()
        out = torch.cat([steady(frames[i:i + 1], frames[i:i + 1], hole[i:i + 1]) for i in range(len(frames))])
        fine = lambda x: float((x - h3_edit.blur(x, 2.0))[-1, :, 34:66, 42:54].std())
        self.assertGreater(fine(out), 0.9 * fine(frames))
        self.assertLess(fine(out), 1.1 * fine(frames))

    def test_a_cut_starts_anew(self):
        frames, hole = self.place(n=6)
        frames[3:] = 1 - frames[3:]                                 # another shot
        people = torch.zeros(6, 96, 96)
        people[:, 40:60, 45:51] = 1
        kwargs = dict(there=torch.zeros(6, 96, 96), people=people, paint=lambda picture, hole: frames)
        with_cut = pc.painted_over(frames, steady=pc.Steady(), cuts=[3], **kwargs)
        self.assertLess(float((with_cut - frames)[3].abs().max()), 1e-5)
        without = pc.painted_over(frames, steady=pc.Steady(), **kwargs)
        self.assertGreater(float((without - frames)[3].abs().max()), 0.02)


class PictureLight(unittest.TestCase):
    """The drawn place brought to the light of its picture (tone_to, toned)."""

    @staticmethod
    def beach(sky=0.5, h=216, w=120, seed=5):
        """Blue sky over pale sand, both with some texture: h x w x 3."""
        noise = torch.rand(h, w, 1, generator=torch.Generator().manual_seed(seed)) * 0.12 - 0.06
        noise = torch.nn.functional.avg_pool2d(noise.movedim(-1, 0)[None], 5, 1, 2)[0].movedim(0, -1) * 4
        out = torch.empty(h, w, 3)
        edge = round(sky * h)
        out[:edge], out[edge:] = torch.tensor([0.35, 0.50, 0.70]), torch.tensor([0.76, 0.69, 0.61])
        return (out * (1 + noise)).clamp(0, 1)

    @staticmethod
    def drawn_dark(picture):
        """As the model draws it: darker, the sand most, and warmer."""
        sand = (picture[..., :1] > picture[..., 2:]).float()
        return picture * (1 - 0.25 * sand) * torch.tensor([1.0, 0.95, 0.88])

    def test_dark_sand_and_the_sky_come_to_the_picture(self):
        picture = self.beach()
        drawn = self.drawn_dark(self.beach(sky=0.35, seed=6))[None]      # the camera sees less of the sky
        out = pc.toned(drawn, pc.tone_to(drawn, torch.zeros(1, 216, 120), picture))[0]
        for name, part, there in (("sky", out[:60], picture[:90]), ("sand", out[100:], picture[125:])):
            off = (part.mean((0, 1)) - there.mean((0, 1))).abs().max()
            self.assertLess(off, 0.05, name)

    def test_a_drawing_like_its_picture_stays(self):
        picture = self.beach()
        out = pc.toned(picture[None], pc.tone_to(picture[None], torch.zeros(1, 216, 120), picture))
        self.assertLess((out[0] - picture).abs().max(), 0.03)

    def test_the_people_do_not_count(self):
        picture = self.beach()
        people = torch.zeros(1, 216, 120)
        people[:, 40:200, 40:80] = 1
        drawn = picture[None].clone()
        drawn[people > 0] = 0.02                                          # black coats are not a dark place
        out = pc.toned(drawn, pc.tone_to(drawn, people, picture))
        self.assertLess((out - drawn)[people == 0].abs().max(), 0.04)

    def test_no_place_to_see_changes_nothing(self):
        self.assertIsNone(pc.tone_to(self.beach()[None], torch.ones(1, 216, 120), self.beach()))
        self.assertIsNone(h3_edit.place_picture({}, torch))
        self.assertIsNone(h3_edit.place_tone(None, self.beach()[None], np.ones((1, 216, 120), np.uint8), torch))

    def test_another_picture_altogether_moves_it_only_so_far(self):
        drawn = self.beach()[None]
        out = pc.toned(drawn, pc.tone_to(drawn, torch.zeros(1, 216, 120), torch.full((216, 120, 3), 0.01)))
        self.assertTrue(torch.isfinite(out).all())
        self.assertGreater(float((out / drawn.clamp_min(0.05)).min()), math.exp(-pc.MOST_TONE - 0.15) - 0.05)


class Lamps(unittest.TestCase):
    def test_a_shin_between_two_lamps_has_no_grey_line(self):
        people, alpha = torch.full((1, 3, 480, 480), 0.4), torch.zeros(1, 1, 480, 480)
        alpha[..., 100:300, 100:340] = 1                  # a body
        alpha[..., 300:460, 200:230] = 1                  # a shin
        colour, amount = torch.zeros(1, 3, 60, 2), torch.ones(1, 1, 60, 2)
        colour[:, 0, :, 0], colour[:, 2, :, 1] = 1, 1     # red from the left, blue from the right
        out = pc.lamp_lit(people, alpha, colour, amount)
        tint = lambda x: float(out[0, :, 400, x].max() - out[0, :, 400, x].min())
        self.assertGreater(tint(215), 0.02)               # the middle of the shin has some of both
        body = out[0, :, 200, 220]
        self.assertLess(float(body.max() - body.min()), 0.02)      # the middle of the body has none
        self.assertGreater(float(out[0, 0, 200, 104] - out[0, 2, 200, 104]), 0.1)

    """The lamps of a night street on the people's sides (lamps, lamp_lit), and their darkness in it (their_light)."""

    def setUp(self):
        if not torch.cuda.is_available():
            self.skipTest("no card")
        self.people = torch.zeros(4, 216, 120)
        self.people[:, 40:200, 45:75] = 1

    def street(self):
        """Dark, an amber window on the left and a pink sign on the right: 4 x h x w x 3."""
        out = torch.full((4, 216, 120, 3), 0.06)
        out[:, 100:124, 8:20] = torch.tensor([1.0, 0.6, 0.1])
        out[:, 60:84, 100:112] = torch.tensor([1.0, 0.1, 0.7])
        return out

    def test_each_side_gets_its_own_lamps_colour(self):
        colour, amount = pc.lamps(self.street(), self.people)
        self.assertGreater(float(amount[0, 0, 13, 0]), 0.6)
        self.assertGreater(float(amount[0, 0, 9, 1]), 0.6)
        body = torch.full((4, 3, 216, 120), 0.3).cuda()
        lit = pc.lamp_lit(body, self.people[:, None].cuda(), colour, amount)[0].cpu()
        left, middle, right = lit[:, 108, 46], lit[:, 108, 60], lit[:, 72, 73]
        self.assertGreater(float(left[0] - left[2]), 0.1)                # amber: more red than blue
        self.assertGreater(float(right[2] - right[1]), 0.05)             # pink: more blue than green
        self.assertLess(float((middle - 0.3).abs().max()), 0.06)         # the chest faces neither

    def test_no_coloured_edge_by_day(self):
        for place in (PictureLight.beach()[None].repeat(4, 1, 1, 1), torch.full((4, 216, 120, 3), 0.5)):
            self.assertLess(float(pc.lamps(place, self.people)[1].max()), 0.05)

    def test_an_empty_frame_and_people_everywhere(self):
        for people in (torch.zeros(4, 216, 120), torch.ones(4, 216, 120)):
            colour, amount = pc.lamps(self.street(), people)
            self.assertTrue(torch.isfinite(colour).all() and torch.isfinite(amount).all())

    def test_darker_all_the_way_lighter_half(self):
        dark = pc.their_light(torch.full((1, 3), -0.6), torch.zeros(1, 3))
        light = pc.their_light(torch.full((1, 3), 0.6), torch.zeros(1, 3))
        self.assertLess(float((dark + 0.6).abs().max()), 1e-5)
        self.assertLess(float((light - 0.3).abs().max()), 1e-5)


class Night(unittest.TestCase):
    """People in a dark street (2026-12-30): a coat that keeps its folds, hair that keeps its strands, a dark road."""

    def setUp(self):
        if not torch.cuda.is_available():
            self.skipTest("no card")

    @staticmethod
    def body(height=480, width=480):
        alpha = torch.zeros(1, 1, height, width).cuda()
        alpha[..., 100:400, 140:340] = 1
        return alpha

    @staticmethod
    def pink():
        """A pink lamp on the right."""
        colour, amount = torch.zeros(1, 3, 60, 2).cuda(), torch.zeros(1, 1, 60, 2).cuda()
        colour[:, 0, :, 1], colour[:, 2, :, 1], amount[..., 1] = 1.0, 0.8, 1.0
        return colour, amount

    def test_people_filmed_at_night_are_not_darkened_twice(self):
        people = torch.zeros(4, 216, 120)
        people[:, 40:200, 30:90] = 1
        film = torch.full((4, 216, 120, 3), 20, dtype=torch.uint8)
        film[:, 40:80, 30:90] = 110                                       # faces at 0.43, coats at 0.08
        shift = torch.full((4, 3), -0.6)
        self.assertGreater(float(pc.still_lit(shift, film, people).max()), -0.05)
        film[:, 40:200, 30:90] = 215                                      # by day: still made much darker
        by_day = pc.still_lit(shift, film, people)
        self.assertLess(float(by_day.max()), -0.5)
        self.assertTrue(torch.equal(pc.still_lit(shift + 0.9, film, people), shift + 0.9))    # and lighter stays lighter

    def test_each_shot_has_its_own_floor_and_the_tint_stays(self):
        people = torch.ones(8, 64, 64)
        film = torch.full((8, 64, 64, 3), 215, dtype=torch.uint8)
        film[4:] = 100
        shift = torch.tensor([-0.8, -0.6, -0.4]).repeat(8, 1)
        out = pc.still_lit(shift, film, people, [4])
        self.assertLess(float(out[0].mean()), float(out[7].mean()) - 0.3)
        self.assertLess(float((out[7] - out[7].mean() - (shift[7] - shift[7].mean())).abs().max()), 1e-5)

    def test_dark_cloth_keeps_its_dark(self):
        film = torch.full((1, 3, 64, 64), 0.03)
        film[..., 32:] = 0.7
        out = pc.in_light(film, None, torch.full((1, 3), -0.6))
        self.assertGreater(float(out[0, 0, 32, 5]), 0.018)
        self.assertAlmostEqual(float(out[0, 0, 32, 60]), (0.73 * math.exp(-0.6)) - 0.03, places=2)

    def test_a_black_coat_has_a_lit_edge(self):
        alpha = self.body()
        out = pc.lamp_lit(torch.full((1, 3, 480, 480), 0.02).cuda(), alpha, *self.pink())[0].mean(0)
        self.assertGreater(float(out[250, 334]), 0.07)
        self.assertLess(float(out[250, 146]), 0.04)
        self.assertLess(float(out[250, 240]), 0.04)

    def test_white_hair_keeps_its_strands_and_is_not_violet(self):
        alpha = self.body()
        hair = torch.full((1, 3, 480, 480), 0.55).cuda()
        hair[..., ::6] = hair[..., 1::6] = 0.7
        out = pc.lamp_lit(hair, alpha, *self.pink())[0]
        edge = out[:, 250, 318:330]
        self.assertGreater(float(edge.mean(0).max() / edge.mean(0).min()), 0.7 / 0.55)
        self.assertLess(float((edge.amax(0) - edge.amin(0)).max()), 0.3)

    def test_no_light_line_round_a_black_coat(self):
        alpha = self.body()
        film = torch.full((1, 3, 480, 480), 0.8).cuda()
        film[..., 100:400, 142:338] = 0.03                                # the matte is two pixels too wide
        out = pc.without_old_light(film, alpha)[0].mean(0)
        self.assertLess(float(out[250, 140:142].max()), 0.12)
        light = torch.full((1, 3, 480, 480), 0.5).cuda()
        self.assertTrue(torch.allclose(pc.without_old_light(light, alpha), light))
        nobody = pc.without_old_light(film, torch.zeros_like(alpha))
        self.assertTrue(torch.allclose(nobody, film))

    def road(self):
        """A dark street, black with a pink reflection, and people walking in it."""
        picture = torch.full((864, 480, 3), 0.03)
        picture[500:, 380:420] = torch.tensor([0.9, 0.05, 0.6])
        people = torch.zeros(4, 864, 480)
        people[:, 150:750, 180:300] = 1
        return picture, people

    def test_the_grey_light_on_the_road_goes_and_the_reflection_stays(self):
        picture, people = self.road()
        drawn = picture[None].repeat(4, 1, 1, 1)
        drawn[:, 560:, 100:380] = 0.25
        out = pc.unveiled(drawn, people, picture)
        self.assertLess(float(out[1, 700, 150].mean()), 0.13)
        self.assertGreater(float(out[1, 700, 400, 0]), 0.75)
        self.assertLess(float((out - drawn)[:, :400].abs().max()), 0.01)  # nothing above their hips
        self.assertTrue(torch.isfinite(out).all())

    def test_a_road_like_the_pictures_and_a_place_by_day_stay(self):
        picture, people = self.road()
        self.assertLess(float((pc.unveiled(picture[None].repeat(4, 1, 1, 1), people, picture) - picture).abs().max()), 0.02)
        day = torch.full((4, 864, 480, 3), 0.5)
        self.assertTrue(torch.equal(pc.unveiled(day, people, picture), day))

    def test_a_dark_place_takes_less_of_its_light_over_their_edges(self):
        alpha, coat = self.body(), torch.full((1, 3, 480, 480), 0.02).cuda()
        place = torch.full((1, 3, 480, 480), 0.1).cuda()
        place[..., 340:380] = 0.9
        dark = pc.wrapped(coat, alpha, place, 8.0)[0, 0, 250, 337]
        light = pc.wrapped(coat, alpha, place + 0.3, 8.0)[0, 0, 250, 337]
        self.assertLess(float(dark), 0.6 * float(light))


class Copies(unittest.TestCase):
    """The model's own copies, painted out of the place where SAM 2.1 sees them too (copies_seen)."""

    def test_points_reach_the_head_and_both_feet(self):
        mask = torch.zeros(200, 100, dtype=torch.bool)
        mask[10:120, 30:70] = True
        mask[120:190, 30:46] = mask[120:190, 54:70] = True
        points = pc.spread_points(mask, 10)
        self.assertEqual(len(points), 10)
        self.assertTrue(all(mask[int(y), int(x)] for x, y in points))
        self.assertTrue(any(y < 30 for _, y in points))
        self.assertTrue(any(y > 165 and x < 50 for x, y in points) and any(y > 165 and x > 50 for x, y in points))
        self.assertEqual(pc.spread_points(torch.zeros(50, 50, dtype=torch.bool)), [])

    def test_without_sams_files_the_motion_alone(self):
        self.assertIsNone(pc.copies_seen(torch.zeros(1, 8, 8, 3), torch.zeros(1, 8, 8), None))
        self.assertIsNone(pc.copies_seen(torch.zeros(1, 8, 8, 3), torch.zeros(1, 8, 8), "Z:/not/here"))

    def test_a_shoe_below_the_filmed_one_is_painted_over(self):
        if not torch.cuda.is_available():
            self.skipTest("no card")
        drawn = torch.full((2, 128, 96, 3), 0.8)
        people = torch.zeros(2, 128, 96)
        people[:, 20:90, 40:56] = 1
        drawn[:, 20:104, 40:56] = 0.05                   # the copy's shoe ends 14 px lower
        film = (drawn * 255).byte().numpy()
        film[:, 90:] = 204
        seen = torch.zeros(2, 128, 96)
        seen[:, 20:104, 40:56] = 1
        paint = lambda place, hole: torch.full_like(place, 0.8)
        out = pc.copies_in_place(drawn, film, people, paint=paint, seen=seen)
        self.assertGreater(float(out[0, 98:104, 42:54].min()), 0.7)


@unittest.skipUnless(torch.cuda.is_available(), 'needs the card')
class Soles(unittest.TestCase):
    """2026-12-23, black shoes on a wet street: the model's soles stood 17 px under the filmed ones, and their shadow
    and ring of water with them; between those and the shoe lay a grey smear."""
    H, W = 432, 240

    def scene(self, lower=9, frames=3):
        """Two legs down to row 300; in the drawing `lower` rows longer, with a dark band (the shadow) right under."""
        people, copy = torch.zeros(frames, self.H, self.W), torch.zeros(frames, self.H, self.W)
        across = torch.linspace(0.4, 0.7, self.W).view(1, 1, self.W, 1)
        drawn = across.expand(frames, self.H, self.W, 3).clone()
        for x in (80, 130):
            people[:, 60:300, x:x + 24] = 1
            copy[:, 60:300 + lower, x:x + 24] = 1
            drawn[:, 60:300 + lower, x:x + 24] = 0.05
            drawn[:, 300 + lower:306 + lower, x:x + 24] = 0.2
        return drawn, people, copy

    def test_the_drawn_sole_and_its_shadow_come_to_the_filmed_one(self):
        drawn, people, copy = self.scene()
        out, seen = pc.soles_met(drawn, people, copy)
        for x in (92, 142):
            sole = int((seen[1, :, x] > 0.5).nonzero().max())
            self.assertLessEqual(abs(sole - 299), 1)
            self.assertLess(abs(float(out[1, 303, x].mean()) - 0.2), 0.08)     # the shadow lies right under it
        # far below, far above and well beside the feet nothing moves
        self.assertLess((out - drawn)[:, 360:].abs().max(), 0.01)
        self.assertLess((out - drawn)[:, :240].abs().max(), 0.01)
        self.assertLess((out - drawn)[:, :, :10].abs().max(), 0.01)

    def test_the_ground_is_never_folded(self):
        """The most it may be moved, on a slope: rows stay in their order, so no line of the ground shows twice."""
        drawn, people, copy = self.scene(lower=int(pc.MOST_STEP * self.H) - 1)
        rows = torch.linspace(0, 1, self.H).view(1, self.H, 1, 1).expand_as(drawn).clone()
        out, _ = pc.soles_met(rows, people, copy)
        self.assertGreater((out[:, 1:] - out[:, :-1])[:, 2:-2].min(), 0)

    def test_soles_that_meet_stay_and_feet_out_of_the_frame_too(self):
        drawn, people, copy = self.scene(lower=0)
        out, seen = pc.soles_met(drawn, people, copy)
        self.assertLess((out - drawn).abs().max(), 0.01)
        cut = torch.zeros(2, 300, self.W)
        cut[:, 60:, 80:104] = 1
        plain = drawn[:2, :300]
        out, seen = pc.soles_met(plain, cut, cut)
        self.assertTrue(torch.equal(out, plain))

    def test_something_else_far_below_is_not_a_sole(self):
        drawn, people, copy = self.scene(lower=40)
        out, seen = pc.soles_met(drawn, people, copy)
        self.assertTrue(torch.equal(out, drawn))


class Splashes(unittest.TestCase):
    """The pale ring the model draws in the water round every step (2026-12-23)."""
    H, W = 432, 240

    def look(self, patch=None, colour=(0.28, 0.3, 0.32), legs=0.03):
        """A dark wet street, two legs down to row 330, and one light patch (rows, columns): what counts as a splash."""
        place = torch.full((1, 3, self.H, self.W), 0.06)
        copies = torch.zeros(1, 1, self.H, self.W)
        copies[..., 60:330, 100:124] = 1
        place = place * (1 - copies) + legs * copies
        if patch is not None:
            place[..., slice(*patch[0]), slice(*patch[1])] = torch.tensor(colour).view(1, 3, 1, 1)
        ground = lambda x, hole: x * (1 - hole) + 0.06 * hole
        hole = pc.grown(copies, 5)
        return pc.splashes(place, copies, hole, ground)[0, 0]

    def test_a_pale_patch_beside_the_shoe(self):
        found = self.look(((318, 336), (134, 160)))
        self.assertEqual(float(found[327, 147]), 1)
        self.assertEqual(float(found[327, 200:].max()), 0)
        self.assertEqual(float(self.look().max()), 0)                       # a plain street has none

    def test_what_goes_on_beyond_the_feet_is_the_street(self):
        self.assertEqual(float(self.look(((0, 432), (134, 154))).max()), 0)   # a strip of sun, a lit window's reflection

    def test_sun_beside_shade_stays(self):
        self.assertEqual(float(self.look(((318, 336), (134, 160)), colour=(0.105, 0.1, 0.095)).max()), 0)

    def test_neon_and_drops_stay(self):
        self.assertEqual(float(self.look(((318, 336), (134, 160)), colour=(0.8, 0.1, 0.6)).max()), 0)
        self.assertEqual(float(self.look(((324, 327), (140, 144))).max()), 0)

    def test_the_reflection_of_white_trousers_stays(self):
        self.assertEqual(float(self.look(((338, 356), (102, 122)), legs=0.8).max()), 0)


class Light(unittest.TestCase):
    def test_no_change_of_light_keeps_the_film(self):
        film, _ = frame()
        same = pc.in_light(film, torch.zeros(1, 3, 16, 16))
        self.assertLess((same - film).abs().max(), 1e-5)

    def test_light_measured_on_wavering_copies_stays_steady(self):
        """The model's copies brighten and darken (here 1.25x up and down every two seconds, at 24 fps); the people's
        new light must follow only the lasting change (1.5x brighter), not the wavering."""
        n, h, w = 96, 48, 32
        film = torch.full((n, h, w, 3), 0.3)
        wave = torch.tensor([1.5 * 1.25 ** math.sin(2 * math.pi * t / 48) for t in range(n)])
        drawn = (film * wave.view(n, 1, 1, 1)).clamp(0, 1)
        inside = torch.zeros(n, h, w)
        inside[:, 8:40, 8:24] = 1
        quick = h3_edit.new_light(film, drawn, inside, 8, steady=8)
        steady = h3_edit.new_light(film, drawn, inside, 8, steady=pc.STEADY_SECONDS * 24)
        mid = (slice(12, 84), slice(None), slice(4, 6), slice(3, 5))
        swing = lambda light: float(light[mid].mean((1, 2, 3)).std())
        self.assertGreater(swing(quick), 2 * swing(steady))
        self.assertLess(abs(float(steady[mid].mean()) - math.log(1.5)), 0.08)


class Size(unittest.TestCase):
    def test_finished_size_is_post_enlarges(self):
        self.assertEqual(pc.finished_size(480, 864, 2.0), (960, 1728))
        self.assertEqual(pc.finished_size(352, 640, 1.0), (352, 640))

    def test_grain_tells_noise_from_none(self):
        plain = torch.full((2, 3, 160, 160), 0.5)
        noisy = plain + 0.03 * torch.randn(plain.shape, generator=torch.Generator().manual_seed(0))
        everywhere = torch.ones(2, 1, 160, 160)
        self.assertLess(pc.grain(plain, everywhere), 1e-4)
        self.assertGreater(pc.grain(noisy, everywhere), 0.005)
        added = pc.grain_noise((2, 1, 160, 160), 0.01, torch.Generator().manual_seed(1), "cpu")
        self.assertAlmostEqual(pc.grain(plain + added, everywhere), 0.01, delta=0.003)


class ReadAgain(unittest.TestCase):
    def test_the_film_is_read_at_the_finished_size_and_its_last_frame_held(self):
        from videostudio.engine.pipeline import ffmpeg_exe
        with tempfile.TemporaryDirectory() as folder:
            clip = os.path.join(folder, "clip.mp4")
            made = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                                   "testsrc=size=96x160:rate=24:duration=0.5", "-pix_fmt", "yuv420p", clip],
                                  capture_output=True)
            if made.returncode:
                self.skipTest("no ffmpeg here")
            film = pc.Film(clip, 48, 80, 24)
            try:
                first = film.take(10)
                rest = film.take(5)
            finally:
                film.close()
        self.assertEqual(first.shape, (10, 80, 48, 3))
        self.assertTrue((rest[-1] == rest[-2]).all())       # 12 frames in the clip: the 13th to 15th are the 12th


if __name__ == "__main__":
    unittest.main()

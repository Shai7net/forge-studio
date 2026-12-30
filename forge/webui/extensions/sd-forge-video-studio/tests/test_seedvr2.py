"""Replace the environment: SeedVR2 draws MiniMax-H3's soft place again at the finished size (engine/seedvr2.py). Only
its fine detail is kept, over the drawing's own light; if it is missing or fails, the Enlarge choice does the job."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videostudio import h3, models, replace  # noqa: E402
from videostudio.engine import h3_edit, post, seedvr2  # noqa: E402


class Files(unittest.TestCase):
    def test_the_files_are_pinned_and_lie_apart_from_minimax(self):
        for key in replace.SHARPEN:
            entry = models.FILES[key]
            self.assertEqual(len(entry['sha256']), 64)
            self.assertTrue(entry['path'].startswith('seedvr2/'))
            self.assertIn('/resolve/a31b4bb015e3c4c5e0f518cfbe071c808e3929ce/', entry['url'])
        # optional: MiniMax-H3 is ready without them, and its "all here" check does not ask for them
        for kind in ('swap', 'place', 'object'):
            self.assertFalse(set(replace.SHARPEN) & set(replace.files(kind)))
        self.assertFalse(set(replace.SHARPEN) & set(h3.ASSETS))

    def test_tiles_cover_the_side_with_little_to_spare(self):
        self.assertEqual([seedvr2.tile_of(x) for x in (960, 1024, 1728, 2560)], [960, 1024, 896, 896])
        for side in range(1024, 4000, 16):
            tile = seedvr2.tile_of(side)
            count = -(-(side - 64) // (tile - 64))
            self.assertLessEqual(tile, 1024)
            self.assertGreaterEqual(count * (tile - 64) + 64, side)
            self.assertLess(count * (tile - 64) + 64 - side, 8 * count)

    def test_the_stretch_fits_the_card(self):
        small, eight, big = 6 * 2**30, 8 * 2**30, 24 * 2**30
        self.assertEqual(seedvr2.stretches(960 * 1728, eight), [49, 33, 17])
        self.assertEqual(seedvr2.stretches(1088 * 1920, eight), [33, 17])
        self.assertEqual(seedvr2.stretches(960 * 1728, small), [33, 17])
        self.assertEqual(seedvr2.stretches(2160 * 3840, eight), [17])
        self.assertEqual(seedvr2.stretches(1088 * 1920, big), [49, 33, 17])

    def test_lama_of_the_cleaner_extension_is_not_downloaded_again(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(models, 'WEBUI_DIR', folder), \
                mock.patch.object(models, 'present', lambda key: False):
            self.assertIsNone(replace.lama_file())
            self.assertEqual(replace.finish_missing(), [*replace.SHARPEN, 'big_lama'])
            there = Path(folder) / 'extensions/sd-webui-cleaner/models/big-lama.safetensors'
            there.parent.mkdir(parents=True)
            there.write_bytes(b'x' * 10)
            self.assertIsNone(replace.lama_file())                      # a download that broke off
            with mock.patch.dict(models.FILES['big_lama'], size=10):
                self.assertEqual(Path(replace.lama_file()), there)
                self.assertEqual(replace.finish_missing(), list(replace.SHARPEN))

    def test_no_files_no_sharpening(self):
        with mock.patch.object(models, 'present', lambda key: key != 'seedvr2_model'):
            self.assertIsNone(replace.sharpen_files())
        with mock.patch.object(models, 'present', lambda key: True):
            got = replace.sharpen_files()
        self.assertEqual(set(got), {'model', 'vae'})
        self.assertTrue(got['model'].endswith('seedvr2_3b_int8_convrot.safetensors'))


@unittest.skipUnless(torch.cuda.is_available(), 'needs the card')
class DetailOnly(unittest.TestCase):
    def test_light_from_the_drawing_and_fine_detail_from_seedvr2(self):
        g = torch.Generator().manual_seed(3)
        y = torch.linspace(0, 1, 128)[None, :, None, None]
        plate = (0.3 + 0.4 * y).expand(2, 128, 96, 3).clone()          # the drawing: a soft slope of light
        fine = (torch.rand(2, 128, 96, 1, generator=g) - 0.5) * 0.2     # what SeedVR2 adds: grain of leaves
        drawn = (plate + 0.08 + fine).clamp(0, 1)                         # ... a little brighter all over
        out = seedvr2.detail_only(drawn, plate).float() / 255
        inside = (slice(None), slice(16, -16), slice(16, -16))
        self.assertLess((out - plate)[inside].mean().abs().item(), 0.01)  # the brightness is the drawing's
        kept = h3_edit.blur((out - plate).movedim(-1, 1), 0.7).movedim(1, -1)[inside]
        wanted = h3_edit.blur(fine.expand_as(plate).movedim(-1, 1), 0.7).movedim(1, -1)[inside]
        self.assertGreater(torch.corrcoef(torch.stack([kept.flatten(), wanted.flatten()]))[0, 1].item(), 0.8)


class Fallback(unittest.TestCase):
    def setUp(self):
        self.frames = np.zeros((3, 864, 480, 3), np.uint8)
        self.notes = []
        self.job = dict(seed=5, upscale=dict(model='x', scale=2.0), seedvr2=dict(model='m', vae='v'))

    def report(self, stage, progress, note=''):
        self.notes.append(stage)

    def test_seedvr2_draws_it_at_the_size_of_the_matte(self):
        seen = {}

        def drawn(frames, width, height, files, report=None, seed=0):
            seen.update(width=width, height=height, files=files, seed=seed)
            report(0.5, 'SeedVR2: part 1 of 2')
            return 'sharp'

        with mock.patch.object(seedvr2, 'files_ready', lambda files: True), \
                mock.patch.object(seedvr2, 'enlarge', drawn), \
                mock.patch.object(post, 'can_enlarge', lambda model: True), \
                mock.patch.object(post, 'enlarge', mock.Mock(return_value='bigger')) as bigger:
            self.assertEqual(h3_edit.place_enlarger(self.job, self.report, torch)(self.frames), 'sharp')
        self.assertEqual((seen['width'], seen['height'], seen['seed']), (960, 1728, 5))
        self.assertEqual(seen['files'], self.job['seedvr2'])
        self.assertEqual(self.notes, ['sharpen'])
        bigger.assert_not_called()

    def test_no_enlarger_here_seedvr2_keeps_the_size(self):
        seen = {}
        with mock.patch.object(seedvr2, 'files_ready', lambda files: True), \
                mock.patch.object(seedvr2, 'enlarge', lambda f, w, h, *a, **k: seen.update(w=w, h=h) or 'sharp'), \
                mock.patch.object(post, 'can_enlarge', lambda model: False):
            h3_edit.place_enlarger(self.job, self.report, torch)(self.frames)
        self.assertEqual((seen['w'], seen['h']), (480, 864))

    def test_a_failure_leaves_it_to_the_enlarge_choice(self):
        def broken(*args, **kwargs):
            raise torch.OutOfMemoryError('CUDA out of memory')

        with mock.patch.object(seedvr2, 'files_ready', lambda files: True), \
                mock.patch.object(seedvr2, 'enlarge', broken), \
                mock.patch.object(post, 'can_enlarge', lambda model: True), \
                mock.patch.object(post, 'enlarge', mock.Mock(return_value='bigger')) as bigger, \
                mock.patch('builtins.print'):
            self.assertEqual(h3_edit.place_enlarger(self.job, self.report, torch)(self.frames), 'bigger')
        self.assertEqual(bigger.call_args[0][2], 2.0)

    def test_without_its_files_the_enlarge_choice_as_before(self):
        with mock.patch.object(seedvr2, 'enlarge', mock.Mock()) as sharp, \
                mock.patch.object(post, 'can_enlarge', lambda model: True), \
                mock.patch.object(post, 'enlarge', mock.Mock(return_value='bigger')):
            for job in (dict(self.job, seedvr2=None), dict(self.job, seedvr2=dict(model='nowhere', vae='nowhere'))):
                self.assertEqual(h3_edit.place_enlarger(job, self.report, torch)(self.frames), 'bigger')
        sharp.assert_not_called()


if __name__ == '__main__':
    unittest.main()

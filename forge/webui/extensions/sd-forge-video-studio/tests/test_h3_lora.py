"""LoRAs beside the packed MiniMax-H3 weights: naming, scaling, and the time curve carried between the two models."""
import json
from pathlib import Path
import sys
import unittest

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videostudio.engine import h3_edit, h3_lora


class H3Loras(unittest.TestCase):
    def test_family_comes_from_the_table_then_the_names(self):
        table = next(k for k, v in h3_lora.TABLES.items() if v == 'ref2va')
        self.assertEqual(h3_lora.lora_family({'pruned_table_sha256': table}, 'fl2v.safetensors'), 'ref2va')
        self.assertEqual(h3_lora.lora_family({}, 'minimax_h3_fl2v_turbo.safetensors'), 'fl2va')
        self.assertEqual(h3_lora.lora_family(None, 'detail.safetensors'), '')

    def test_other_key_names_are_understood(self):
        state = h3_lora.normalize({'transformer.blocks.3.mlp.fc2.lora_down.weight': 1,
                                   'blocks.3.mlp.fc2.lora_B.default.weight': 2})
        self.assertEqual(set(state), {'diffusion_model.blocks.3.mlp.fc2.lora_A.weight',
                                      'diffusion_model.blocks.3.mlp.fc2.lora_B.weight'})
        packed, plain, skipped = h3_lora.split(state)
        self.assertEqual((list(packed), plain, skipped), ([(3, 'mlp.fc2')], {}, []))

    def test_a_full_size_time_projection_is_left_out(self):
        stem = 'diffusion_model.blocks.0.adaln_proj.'
        state = {stem + 'lora_A.weight': torch.zeros(4, 2688), stem + 'lora_B.weight': torch.zeros(9, 4)}
        self.assertEqual(h3_lora.split(state), ({}, {}, ['blocks.0.adaln_proj.lora_A.weight']))

    def test_stack_is_the_sum_of_its_loras_on_top_of_the_layer(self):
        torch.manual_seed(0)
        stack, expected = h3_lora.Stack(), 0
        x = torch.randn(1, 5, 12)
        for rank, alpha, strength in ((2, 1.0, 0.5), (3, None, 2.0)):
            down, up = torch.randn(rank, 12), torch.randn(7, rank)
            parts = {'lora_A.weight': down, 'lora_B.weight': up}
            if alpha is not None:
                parts['alpha'] = torch.tensor(alpha)
            stack.add(parts, strength, torch)
            expected = expected + x @ down.T @ up.T * strength * (1.0 if alpha is None else alpha / rank)
        stack.close(torch).to('cpu')
        out = torch.ones(1, 5, 7)
        self.assertTrue(torch.allclose(stack.add_to(out, x, torch), 1 + expected, atol=0.02 * float(expected.abs().max())))
        stack.release()
        self.assertIsNone(stack.on_card)

    def test_time_part_gives_the_same_on_the_other_models_curve(self):
        maps = json.loads(h3_lora.MAPS.read_text(encoding='utf-8'))['ref2va_to_fl2va']
        slope, constant = torch.tensor(maps['slope']), torch.tensor(maps['constant'])
        target = torch.rand(6, 8)
        source = target @ slope + constant
        stem = 'diffusion_model.blocks.0.adaln_proj.1'
        down, up = torch.randn(4, 8), torch.randn(9, 4)
        state = {stem + '.lora_A.weight': down, stem + '.lora_B.weight': up}
        moved = h3_lora.rebase_time(state, 'ref2va', 'fl2va', torch)
        self.assertIs(h3_lora.rebase_time(state, 'fl2va', 'fl2va', torch), state)
        was = source @ down.T @ up.T
        now = target @ moved[stem + '.lora_A.weight'].T @ up.T + moved[stem + '.diff_b']
        self.assertTrue(torch.allclose(was, now, atol=1e-4))


class H3Edit(unittest.TestCase):
    def test_the_clip_fits_the_models_grid(self):
        self.assertEqual([h3_edit.grid(n) for n in (1, 5, 6, 22, 73, 100, 124)], [5, 5, 22, 22, 73, 107, 124])

    def test_windows_cover_the_film_and_share_whole_latent_frames(self):
        self.assertEqual(h3_edit.windows(73), [(0, 73)])
        self.assertEqual(h3_edit.windows(124), [(0, 124)])
        self.assertEqual(h3_edit.windows(125), [(0, 124), (102, 39)])
        for count in range(1, 800):
            plan = h3_edit.windows(count)
            self.assertGreaterEqual(sum(plan[-1]), count)
            for start, size in plan:
                self.assertEqual((start % 17, size % 17), (0, 5))
                self.assertLessEqual(size, h3_edit.LONGEST)
            for before, after in zip(plan, plan[1:]):
                self.assertEqual(sum(before) - after[0], h3_edit.HISTORY)

    def test_the_mask_covers_every_frame_and_pixel_of_a_latent_cell(self):
        mask = torch.zeros(22, 32, 48)
        mask[3, 17, 40] = 1                               # frame 3 is in the second latent frame (1 + 4 frames)
        cells = h3_edit.latent_mask(mask)
        self.assertEqual(tuple(cells.shape), (7, 2, 3))
        self.assertEqual(cells.nonzero().tolist(), [[1, 1, 2]])

    def test_widening_is_a_square_brush(self):
        mask = torch.zeros(1, 9, 9)
        mask[0, 4, 4] = 1
        self.assertEqual(int(h3_edit.widen(mask, 2).sum()), 25)
        self.assertIs(h3_edit.widen(mask, 0), mask)


if __name__ == '__main__':
    unittest.main()

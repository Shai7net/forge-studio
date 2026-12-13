"""Forge's FLUX 3 checkpoint leaves the memory for a video only when the two do not fit together."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from videostudio import runner  # noqa: E402


class FluxModel:
    pass


class MakeRoom(unittest.TestCase):
    def setUp(self):
        self.freed = []
        self.glue = types.SimpleNamespace(ENGINE=object(), Flux3SdModel=FluxModel, _free_engine=lambda: self.freed.append(1))
        self.data = types.SimpleNamespace(sd_model=FluxModel(), loaded_sd_models=[1])
        modules = types.ModuleType("modules")
        modules.sd_models = types.SimpleNamespace(model_data=self.data)
        thread = types.ModuleType("modules_forge")
        thread.main_thread = types.SimpleNamespace(run_and_wait_result=lambda f: f())
        for p in (patch.dict(sys.modules, {"flux3.glue": self.glue, "modules": modules, "modules_forge": thread}),):
            p.start()
            self.addCleanup(p.stop)

    def test_let_go_when_short(self):
        with patch.object(runner, "memory_left", return_value=28):
            self.assertTrue(runner.make_room(36))
        self.assertEqual(self.freed, [1])
        self.assertIsNone(self.data.sd_model)      # Forge loads it again for the next picture

    def test_stays_when_there_is_room(self):
        with patch.object(runner, "memory_left", return_value=60):
            self.assertFalse(runner.make_room(36))
        self.assertEqual(self.freed, [])
        self.assertIsNotNone(self.data.sd_model)

    def test_another_checkpoint_is_not_touched(self):
        self.data.sd_model = other = object()
        with patch.object(runner, "memory_left", return_value=10):
            runner.make_room(36)
        self.assertIs(self.data.sd_model, other)

    def test_nothing_loaded(self):
        self.glue.ENGINE = None
        with patch.object(runner, "memory_left", return_value=10):
            self.assertFalse(runner.make_room(36))

    def test_memory_is_measured(self):
        self.assertGreater(runner.memory_left(), 0.1)


if __name__ == "__main__":
    unittest.main()

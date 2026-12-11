import json
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

EXT = Path(__file__).resolve().parents[1]
if str(EXT) not in sys.path:
    sys.path.insert(0, str(EXT))

from forge_ideogram46.contracts import Generation
from forge_ideogram46 import director, glue, models, service


class ContractTests(unittest.TestCase):
    def request(self, **changes):
        values = dict(mode="generate", prompt="test", source_prompt="test", width=1024, height=1024)
        values.update(changes)
        return Generation(**values)

    def test_official_defaults(self):
        request = self.request().validated()
        self.assertEqual(request.steps, 12)
        self.assertEqual(request.prompt_strength, 1.0)
        self.assertEqual(request.reference_strength, 1.0)
        self.assertTrue(request.snapback)

    def test_edit_needs_reference(self):
        with self.assertRaisesRegex(ValueError, "reference"):
            self.request(mode="edit").validated()

    def test_reference_limit(self):
        with self.assertRaisesRegex(ValueError, "five"):
            self.request(mode="edit").validated([object()] * 6)

    def test_size_and_aspect_limits(self):
        with self.assertRaisesRegex(ValueError, "multiples"):
            self.request(width=1025).validated()
        with self.assertRaisesRegex(ValueError, "6:1"):
            self.request(width=256, height=1792).validated()


class DirectorTests(unittest.TestCase):
    """The prompt box is the only prompt: plain words, or the JSON caption 🌐 writes there."""

    def test_plain_words_go_as_they_are(self):
        self.assertEqual(director.render("  A poster reading SALE  "), ("A poster reading SALE", None))

    def test_caption_is_minified_in_the_verifiers_order(self):
        caption = {"aspect_ratio": "16:9", "compositional_deconstruction": {"background": "B", "elements": []},
                   "high_level_description": "תמונה"}
        prompt, parsed = director.render(json.dumps(caption, ensure_ascii=False, indent=1))
        self.assertEqual(prompt, '{"high_level_description":"תמונה","compositional_deconstruction":'
                                 '{"background":"B","elements":[]}}')
        self.assertEqual(director.boxes(parsed), 0)

    def test_edit_instruction_keeps_its_wrapper(self):
        caption = {"target_canvas": {"aspect_ratio": "1:1"},
                   "instruction_caption": {"style_that_stay_the_same": [], "high_level_instruction": "Same, red"}}
        prompt, _ = director.render(json.dumps(caption))
        self.assertEqual(list(json.loads(prompt)), ["instruction_caption"])
        self.assertEqual(list(json.loads(prompt)["instruction_caption"]),
                         ["high_level_instruction", "style_that_stay_the_same"])

    def test_broken_json_is_reported(self):
        with self.assertRaisesRegex(ValueError, "not valid JSON"):
            director.render('{"high_level_description": "A cat",')

    def test_lora_tags_come_out_of_the_prompt(self):
        text, tags = director.split_loras("A cat, <lora:ink style:0.7>, on a roof <lora:Sharp>")
        self.assertEqual(text, "A cat, on a roof")
        self.assertEqual(tags, [("ink style", 0.7), ("Sharp", 1.0)])
        text, tags = director.split_loras('{"high_level_description": "A cat"} <lora:x:1.2>')
        self.assertEqual(json.loads(text)["high_level_description"], "A cat")
        self.assertEqual(tags, [("x", 1.2)])

    def test_a_style_joins_the_caption(self):
        caption = director.add_treatment({"high_level_description": "A cat."}, "Studio Ghibli, soft colors")
        self.assertEqual(caption["high_level_description"], "A cat. Studio Ghibli, soft colors.")
        edit = director.add_treatment({"instruction_caption": {"high_level_instruction": "Same cat"}}, "noir")
        self.assertEqual(edit["instruction_caption"]["high_level_instruction"], "Same cat. noir.")


class LoraTests(unittest.TestCase):
    def test_tags_are_found_like_forges_gallery(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ink.safetensors"
            path.write_bytes(b"0")
            fake = types.SimpleNamespace(available_network_aliases={"ink": types.SimpleNamespace(filename=str(path))},
                                         list_available_networks=lambda: None)
            with patch.dict(sys.modules, {"networks": fake}):
                found = glue.resolve_loras([("ink", 0.8)])
                self.assertEqual(found, [{"path": str(path), "weight": 0.8}])
                self.assertEqual(service.resolve_loras(found)[0]["weight"], 0.8)
                with self.assertRaisesRegex(ValueError, "not found"):
                    glue.resolve_loras([("missing", 1.0)])
            with self.assertRaisesRegex(ValueError, "between -4 and 4"):
                service.resolve_loras([{"path": str(path), "weight": 9}])


class ModelTests(unittest.TestCase):
    def test_official_file_specs(self):
        self.assertEqual(models.FILES["ideogram_4.6_int8_convrot.safetensors"][0], 9588217306)
        self.assertEqual(models.FILES["qwen3vl_8b_int8_convrot.safetensors"][1],
                         "8bfd0f6e12abf2d2d697ecc888e5e90b0d6741d6708f05799f53afa560452e8f")


class UiTests(unittest.TestCase):
    def test_both_lower_panels_build_with_forges_gradio(self):
        fake_callbacks = types.SimpleNamespace(on_app_started=lambda x: None,
                                               on_ui_settings=lambda x: None,
                                               on_script_unloaded=lambda x: None)
        fake_scripts = types.SimpleNamespace(Script=object, AlwaysVisible=True)
        fake_shared = types.SimpleNamespace()
        fake_modules = types.ModuleType("modules")
        fake_modules.script_callbacks = fake_callbacks
        fake_modules.scripts = fake_scripts
        fake_modules.shared = fake_shared
        path = EXT / "scripts" / "ideogram46_forge.py"
        spec = importlib.util.spec_from_file_location("test_ideogram46_script", path)
        script = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"IDEOGRAM46_DISABLE": "1"}), patch.dict(sys.modules, {
                "modules": fake_modules, "modules.script_callbacks": fake_callbacks,
                "modules.scripts": fake_scripts, "modules.shared": fake_shared}):
            spec.loader.exec_module(script)
            import gradio as gr
            with gr.Blocks(analytics_enabled=False) as tabs:
                txt = script.Ideogram46Script()
                txt_inputs = txt.ui(False)
                img = script.Ideogram46Script()
                img_inputs = img.ui(True)
            config = tabs.get_config_file()
            ids = {c.get("props", {}).get("elem_id") for c in config["components"]}
            self.assertIn("txt2img_ideogram46_panel", ids)
            self.assertIn("img2img_ideogram46_panel", ids)
            self.assertEqual(len(txt_inputs) - len(img_inputs), 1)
            tabs.close()


class CheckpointRoutingTests(unittest.TestCase):
    def test_virtual_checkpoint_registers_and_native_processing_is_preserved(self):
        class FakeInfo:
            def __init__(self, filename):
                self.filename = filename
                self.ids = []
                self.shorthash = None

            def register(self):
                fake_models.checkpoint_aliases.update({alias: self for alias in self.ids})
                fake_models.checkpoints_list[self.title] = self

        fake_models = types.SimpleNamespace(CheckpointInfo=FakeInfo, checkpoint_aliases={}, checkpoints_list={})
        fake_shared = types.SimpleNamespace(opts=types.SimpleNamespace(sd_model_checkpoint="native"))
        fake_modules = types.ModuleType("modules")
        fake_modules.sd_models = fake_models
        fake_modules.shared = fake_shared
        native_calls = []

        def native_process(p):
            native_calls.append(p)
            return "native result"

        with patch.dict(sys.modules, {"modules": fake_modules, "modules.sd_models": fake_models,
                                      "modules.shared": fake_shared}), patch.object(glue, "_info", None), \
                patch.dict(glue._orig, {"process_images": native_process}):
            virtual = glue.register_model()
            self.assertTrue(glue.is_ideogram_info(virtual))
            self.assertEqual(glue.info_from_value("Ideogram 4.6 Dev (INT8)"), virtual)
            self.assertEqual(glue.checkpoint_payload()["models"][0]["defaults"]["steps"], 12)
            fake_shared.opts.sd_model_checkpoint = virtual.title
            self.assertIsNone(glue.selected_info(types.SimpleNamespace(
                override_settings={"sd_model_checkpoint": "native"})))
            fake_shared.opts.sd_model_checkpoint = "native"
            self.assertIs(glue.selected_info(types.SimpleNamespace(
                override_settings={"sd_model_checkpoint": virtual.title})), virtual)
            p = types.SimpleNamespace()
            self.assertEqual(glue.process_images(p), "native result")
            self.assertEqual(native_calls, [p])


if __name__ == "__main__":
    unittest.main()

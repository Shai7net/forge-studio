"""Ideogram 4.6 inside Forge's checkpoint selector, prompt box, LoRA gallery and a small lower panel."""

import os
from pathlib import Path
import sys

import gradio as gr

EXT_DIR = Path(__file__).resolve().parent.parent
if str(EXT_DIR) not in sys.path:
    sys.path.insert(0, str(EXT_DIR))

from forge_ideogram46 import glue, models  # noqa: E402
from forge_ideogram46.runner import runner  # noqa: E402
from modules import script_callbacks, scripts, shared  # noqa: E402

if os.environ.get("IDEOGRAM46_DISABLE") != "1":
    glue.install()


class Ideogram46Script(scripts.Script):
    """The lower panel, shown only while Ideogram 4.6 is the selected checkpoint (javascript/ideogram46.js).

    Everything else is Forge's own: the prompt box (plain words, or the JSON caption 🌐 writes there), the LoRA
    gallery and <lora:...> tags, styles, size, seed and batch. The panel holds only what Forge has no place for:
    reference pictures and the edit options."""

    def title(self):
        return "Ideogram 4.6"

    def show(self, is_img2img):
        return scripts.AlwaysVisible

    def ui(self, is_img2img):
        tab = "img2img" if is_img2img else "txt2img"
        with gr.Group(elem_id=f"{tab}_ideogram46_panel"):
            with gr.Accordion("Ideogram 4.6", open=True, elem_id=f"{tab}_ideogram46_controls"):
                gr.Markdown(
                    "Write in the prompt box above, in any language, and press 🌐: it writes Ideogram's own "
                    "structured JSON caption for you" + (" (for img2img: the edit instruction)" if is_img2img else "")
                    + ". Plain English works too. LoRAs come from the 🧩 LoRA gallery like any other model. "
                    "Euler, 12 steps, CFG 1 and the FLUX.2 VAE are set for you.",
                    elem_classes=["ideogram46-hint"])
                if is_img2img:
                    gr.Markdown("The main picture is **image 1**. Add up to four more and name them in the prompt "
                                "(\"the jacket from image 2\").", elem_classes=["ideogram46-hint"])
                    labels = ["Image 2", "Image 3", "Image 4", "Image 5"]
                else:
                    gr.Markdown("Reference pictures are optional: up to five, named in the prompt as image 1 to 5.",
                                elem_classes=["ideogram46-hint"])
                    labels = [f"Image {i}" for i in range(1, 6)]
                with gr.Row(elem_classes=["ideogram46-references"]):
                    refs = [gr.Image(type="pil", label=label, height=150,
                                     elem_id=f"{tab}_ideogram46_reference_{i + 1}")
                            for i, label in enumerate(labels)]
                with gr.Accordion("Edit options", open=False, elem_id=f"{tab}_ideogram46_edit_options"):
                    with gr.Row():
                        prompt_strength = gr.Slider(0, 3, value=1, step=0.05, label="Prompt strength")
                        reference_strength = gr.Slider(0, 3, value=1, step=0.05, label="Reference strength")
                    mask = gr.Image(type="pil", image_mode="L", height=180,
                                    label="Edit mask (optional): white is where it may change",
                                    elem_id=f"{tab}_ideogram46_mask")
                    with gr.Row():
                        snapback = gr.Checkbox(True, label="Snapback: keep unchanged pixels exactly")
                        shade = gr.Checkbox(True, label="Shade match")
                    with gr.Row():
                        threshold = gr.Slider(0, 255, value=15, step=0.5, label="Change threshold")
                        blur = gr.Slider(0, 64, value=8, step=0.5, label="Detection blur")
                        feather = gr.Slider(0, 512, value=60, step=1, label="Edge feather")
                # until Ideogram is here: sd-forge-models shows what is missing and fetches it (files and engine)
                gr.HTML('<div class="fm-card" data-group="ideogram"></div>', elem_id=f"{tab}_ideogram46_setup")
        return [prompt_strength, reference_strength, *refs, mask, snapback, threshold, blur, feather, shade]

    def setup(self, p, prompt_strength, reference_strength, *args):
        ref_count = 4 if hasattr(p, "init_images") else 5
        refs = args[:ref_count]
        mask, snapback, threshold, blur, feather, shade = args[ref_count:ref_count + 6]
        p.ideogram46_settings = {
            "prompt_strength": float(prompt_strength),
            "reference_strength": float(reference_strength), "snapback": bool(snapback),
            "change_threshold": float(threshold), "blur": float(blur), "feather": float(feather),
            "shade_match": bool(shade),
        }
        p.ideogram46_references = [image for image in refs if image is not None]
        p.ideogram46_mask = mask


def on_app_started(demo, app):
    glue.route_callers()

    @app.get("/ideogram46/checkpoints")
    def ideogram46_checkpoints():
        return glue.checkpoint_payload()

    @app.get("/ideogram46/status")
    def ideogram46_status():
        return {**models.status(), "job": runner.status()}


def on_ui_settings():
    shared.opts.add_option("ideogram46_auto_defaults", shared.OptionInfo(
        True, "Set Ideogram 4.6 Euler / 12 steps / CFG 1 / 1024 defaults automatically and restore native values after",
        section=("ideogram46", "Ideogram 4.6")))


if os.environ.get("IDEOGRAM46_DISABLE") != "1":
    script_callbacks.on_app_started(on_app_started)
    script_callbacks.on_ui_settings(on_ui_settings)
    script_callbacks.on_script_unloaded(runner.cancel)

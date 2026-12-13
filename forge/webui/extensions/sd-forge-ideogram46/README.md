# Ideogram 4.6 for Forge

This additive extension exposes **Ideogram 4.6 Dev (INT8)** in Forge's normal
**Stable Diffusion checkpoint** selector and routes it through an isolated ComfyUI
worker. Ordinary SD/SDXL/FLUX/FIBO checkpoints stay on their existing loaders.

## Use

1. Select `Ideogram 4.6 Dev (INT8)` in the checkpoint dropdown.
2. Write in the normal prompt box, in any language, and press **🌐**. The prompt writer
   (hebrew-translator) writes Ideogram's own structured JSON caption into the box,
   following the rules of Ideogram's open-source magic prompt:
   - txt2img: `high_level_description`, `style_description` (photo or art style, light,
     palette) and `compositional_deconstruction` (the background and one element per
     subject or piece of text, placed by a box for the picture's width and height).
     Words to draw stay in their own language.
   - img2img: the `instruction_caption` of an edit: what changes, naming "image 1",
     "image 2"..., what stays the same, and style changes.

   The small slider under 🌐 sets how much it adds: 0.1 is a literal translation
   (the best for edits), 0.5 a rich caption, 1 the writer's own ideas. Plain English or
   a caption typed by hand work too; the JSON is sent minified, its keys in the order
   Ideogram's caption verifier expects.
3. LoRAs: pick them in the 🧩 LoRA gallery (or type `<lora:name:weight>`), like for any
   other model. With Ideogram selected the gallery leaves out SD 1.5 / SDXL LoRAs. Keep
   Ideogram LoRAs in `models/Lora/Ideogram46` (any folder under `models/Lora` works).
4. Styles work too: on a JSON caption their words join the high-level description.
5. The panel under the settings holds only reference pictures and edit options:
   img2img's main picture is image 1, plus up to four more; txt2img takes up to five.
   **Edit options**: prompt and reference strength, an optional
   white edit mask, and Snapback (restores unchanged pixels exactly; threshold, blur,
   feather, shade match).
   The picture is always the size set in Width / Height, as with other models: a square photo
   as image 1 with 1024x576 set gives a 16:9 picture. Snapback works when the picture has image 1's
   shape (it compares the two at the picture's size) and is skipped when the shape differs.
6. Generate normally. Euler, the V4_6_TURBO_12 schedule, 12 steps, CFG 1 and the
   FLUX.2 VAE are applied.

Until 2026-12-11 the panel also had Deno's Director fields (summary, background, layout
board, translation engines) and a LoRA/setup tab. The prompt box and 🌐 replaced the
Director, Forge's LoRA gallery the LoRA list; setup shows only until Ideogram is installed.

## Model setup

The official model is gated by the Ideogram 4.6 license. Accept it at
<https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy>, then open **⬇ Models**
(beside the checkpoint; the panel has a card that opens it until the model is installed).
It takes the Hugging Face token, downloads the files, resumes interrupted downloads,
verifies the official SHA256 values and sets up the runtime. Without Forge:
`python forge_ideogram46/setup_runtime.py install`, then `download` (needs `HF_TOKEN`). INT8 model + text encoder require about
18 GiB, plus 2 GiB free working space. The existing FLUX.2 VAE is reused.

The worker reuses the isolated Python/Comfy runtime under `webui/fibo2`; it never
installs packages into Forge's own virtual environment. Setup and job logs live under
`webui/ideogram46/logs`.

## API

The existing Forge txt2img/img2img API works by selecting the virtual checkpoint in
`override_settings.sd_model_checkpoint`. The prompt may be plain text or an official
caption as JSON (minified or pretty); `<lora:name:weight>` tags work as in the Web UI.
The integration also exposes read-only:

- `GET /ideogram46/checkpoints`
- `GET /ideogram46/status`

Example:

```bash
curl -X POST http://127.0.0.1:7860/sdapi/v1/txt2img \
  -H "Content-Type: application/json" \
  -d '{"prompt":"A poster reading IDEOGRAM 4.6","steps":12,"cfg_scale":1,"override_settings":{"sd_model_checkpoint":"Ideogram 4.6 Dev (INT8)"}}'
```

To have the prompt writer make the caption first:

```bash
curl -X POST http://127.0.0.1:7860/translator/write -H "Content-Type: application/json" \
  -d '{"text":"פוסטר למסעדת פלאפל","field":"txt2img_prompt","strength":0.5,"aspect":"2:3"}'
```

The caption rules come from [ideogram-oss/ideogram4.6](https://github.com/ideogram-oss/ideogram4.6)
(`docs/prompting.md`, `magic_prompt_system_prompts/`, Apache-2.0).

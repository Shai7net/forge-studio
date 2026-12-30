# Everything in Forge Studio

The full list: what it can do, which models it runs, and every extension inside. It describes version 0.1.22.
For installing and the step-by-step explanations see the [README](../README.md).

**Contents:** [Examples](#examples) · [What it can do](#what-it-can-do) · [Models](#models) ·
[Extensions](#extensions) · [Optional tools](#optional-tools) · [What you need](#what-you-need)

## Examples

Everything here was made in Forge Studio on one laptop with an RTX 3070 (8 GB of video memory), with no retouching.
The videos include the built-in smoothing and enlargement.

**One character, from words to a video**

| 1. The character sheet | 2. The same character in a scene | 3. The scene as a video |
|---|---|---|
| ![Character sheet](examples/character-sheet.jpg) | ![The fox in a forest](examples/character-scene.jpg) | ![The fox walks](examples/wan-image-to-video.webp) |
| *"A young red fox explorer who walks on two legs, big friendly amber eyes, a yellow raincoat..."* Characters tab, FLUX 3 Klein, about a minute of drawing | FLUX 3 Klein, with the sheet as the reference picture, about a minute | Video Studio, Image to Video with Wan 2.2: 5 s at 1664×960, about 6 minutes |

**Pictures**

| | |
|---|---|
| ![Greenhouse](examples/flux3.jpg)<br>**FLUX 3 Image Klein**: 1152×768 in 30 s | ![Poster](examples/ideogram.jpg)<br>**Ideogram 4.6**: lettering that comes out right, 832×1216 in under 2 minutes |
| ![Summer to winter](examples/fibo-edit.jpg)<br>**FIBO 2.0 Edit Turbo**: *"Change the season to winter... Keep the table, the cup, the notebook and the room exactly as they are."* About a minute | ![Kingfisher](examples/sd15.jpg)<br>**CyberRealistic (SD 1.5)**: 768×512 in under 20 s |

**Video from words alone, with its own sound**

![Campfire](examples/ltx-text-to-video.webp)

**LTX 2.3** (the Q4 file): 5 s at 1408×832, 48 fps, in 5.5 minutes.
[Watch it with the sound](https://github.com/Shai7net/forge-studio/releases/download/v0.1.15/example-ltx.mp4)

More: [the film](https://github.com/Shai7net/forge-studio-pinokio/blob/main/media/forge-studio-film.mp4) (23 s, every
shot and the music made in Forge Studio) and the [screenshots](../README.md#screenshots).

## What it can do

### Pictures
- **Words to a picture** with FLUX 3, Ideogram 4.6, FIBO 2.0, SDXL and SD 1.5, chosen from one checkpoint list. The
  sampler, steps and CFG follow the model.
- **Edit a picture by writing what to change** (FLUX 3, FIBO 2.0, Ideogram 4.6), with reference pictures and an
  optional exact mask.
- **Text inside the picture**: posters, signs and covers, in many languages (Ideogram 4.6).
- **Inpaint and outpaint**, soft inpainting included.
- **Expand**: the same picture in another shape (9:16, 16:9, 21:9 and six more) with the scene continued.
- **ControlNet**: keep a pose, depth, edges, lines, a scribble or a silhouette. **IP-Adapter**: take a face or a style
  from a picture.
- **3D OpenPose editor**: pose a 3D figure and send it to ControlNet.
- **LoRA gallery** with pictures, and 96 ready styles (photo, cinema, painting, illustration, 3D, design, material,
  lighting, colour).
- **Effects** (HakuImg): colour, curves, blur, sketch, pixel art, glow, lens and tilt shift.
- **Erase an object**, remove a background, select an object with a click.
- **360° panoramas** and seamless tiling.
- **Enlarge and restore**: Hires. fix, Real-ESRGAN, NVIDIA RTX Video Super Resolution, GFPGAN and CodeFormer for faces.

### Video
- **Words to a video**, **a picture to a video**, **first and last frame**, and up to six pictures joined into one
  longer video.
- **Picture + sound to a video**: the picture moves or speaks to your recording, of any length (LTX 2.3).
- **Ingredients to Video**: up to four pictures (people, animals, objects) together in one video.
- **Replace a character**: the person in a video becomes the character in your picture, with the same movement. Up to
  four people at once.
- **Replace the environment**: the filmed people stay, and the place around them is drawn again from a sentence or a
  picture, sharp at the finished size, with its light on the people.
- **Replace, add or remove an object**: paint over it on one frame, and say or show what should be there (MiniMax-H3).
- **Sound for a video**: AI sound effects from what is seen, speech in 23 languages, and lips moved to the words
  (with the [optional tools](#optional-tools); LTX 2.3 makes its own sound without them).
- **Smoother and larger**: in-between frames (FILM) and enlargement, in the same press.
- **Extras for video**: restore and enlarge a whole video, with a before/after line you drag.

### Characters, dialogue and film making
- **Characters**: a consistent character sheet from words or a reference picture, HD views of every pose, projects, and
  one press to send the character to any other tool. Or make a 3D model of it.
- **Storyboard**: a film or a series as folders of episodes, scenes and shots. Pictures and words go out together, and
  the results come back into the shot.
- **Dialogue**: talking shots from written words, a recording or your own face acting, one person or several in the
  same shot.
- **Forge Studio Editor**: a timeline with layers, keyframes, speed ramps, chroma key, captions, templates, 224
  transitions and 28 effects. Inside the edit you can generate a shot, continue it, join two shots with AI, cut a person
  out, and add narration, music and sound effects.
- **Image workspace** inside the editor: layers, 16 blend modes, selections, brushes, and generation with the model you
  chose.

### Animation
- **Deforum** with three additions: keyframes driven by music, a drawn timeline with a 3D camera path (Map Key), and
  live control while it renders (DeforumationQT).
- **AnimateDiff** with motion to the beat, dance transfer from a video, and a mask for every frame.
- **Infinite Zoom** and **Prompt Travel**.

### Worlds and video art
- **Simulation 360**: 360° worlds to move through, with gates between them, 3D objects, rain and snow, a camera
  route you draw or fly, talking characters, and video recording.
- **Time Strata**: the moments of a movement as layers in space, with a camera that travels through them.

### Working with it
- **🌐 Prompt writer**: write in any language and get a prompt in the form your model reads best. It learns from 👍 / 👎
  and runs on your own PC.
- **Recent strip**: the latest pictures and videos under every result. Drag one onto any picture or video box.
- **Tab Presets**: save and load a whole tab, ControlNet and AnimateDiff included.
- **UI Skins**: change the colour, picture or words of any button or tab, and share the skin as one file.
- **Any interface language**: English and Hebrew are ready. Others are made with your own AI and the translation kit.
- **An API**: Forge's own (`/docs`), plus addresses for the editor and the prompt writer.
- **Private**: everything is made on your PC, with no credits or subscription. The internet is used for the
  installation, the model downloads and the update check.

## Models

None of the weights are in this repository. The installer, **⬇ Models** (beside the checkpoint at the top of the page,
with everything marked *installer* here) or a button in the tab downloads each one from its publisher. **Sizes are for the whole group of files**, and some groups share a file. Read a model's license before
commercial use.

### Pictures

| Model | Good at | Download | License |
|---|---|---|---|
| **FLUX 3 Image Klein** (int8) | Photographs, editing with a reference, characters | 10.5 GB, installer. Accept the license on Hugging Face first | FLUX Kommunity License (non-commercial; see its terms for outputs) |
| **FIBO 2.0** Edit Turbo + Dev (int8) | Editing by instruction, up to four references | 21 GB, installer | CC BY-NC 4.0 (non-commercial) |
| **Ideogram 4.6 Dev** (INT8) | Text in pictures, posters, layout | 18 GB, ⬇ Models. Accept the license on Hugging Face first | Ideogram 4.6 Non-Commercial (see its terms for small businesses) |
| **Juggernaut XL v9** (SDXL) | Detailed pictures, Deforum | 7.1 GB, installer | CreativeML OpenRAIL++-M |
| **CyberRealistic** (SD 1.5) | Fast photographs; the family AnimateDiff, Deforum and Infinite Zoom use | 2.4 GB, installer | CreativeML OpenRAIL-M |
| Your own SD 1.5 and SDXL checkpoints and LoRAs | | Put them in `forge\webui\models` | Their own |

### Video

| Model | Good at | Download | License |
|---|---|---|---|
| **Wan 2.2 14B** (4 steps, Q3; Q4 for larger cards) | Faithful motion from a picture, first and last frame, longer videos | 20.4 GB, installer | Apache-2.0 |
| **Wan 2.2 Animate 14B** with SAM 2.1 and DWPose | Replace a character | 11.5 GB, installer | Apache-2.0 |
| **LTX 2.3 22B** distilled (Q3 for 8 GB; Q2 and Q4 too) | Fast video with its own sound, video to your recording | 21 GB, button in Video Studio | LTX-2 Community License |
| **MiniMax-H3 FL2V** (W4A8) | Video from words, a picture, or the first and last frame | 21.6 GB, button in Video Studio | MiniMax H3 Community License. **It does not cover the EU, the UK, South Korea and the USA**, for using the model or for showing what it makes |
| **MiniMax-H3 Ref2VA** (W4A8) with Turbo Fusion | Replace a character, the environment or an object in a filmed video | 22.6 GB, or 13.5 GB beside MiniMax-H3 FL2V; button in Replace video | The same license, with the same limits |
| **Phantom-Wan 14B FusionX** (Q3) | Another way to make Ingredients to Video | 7.2 GB, button in the tab | Apache-2.0 on its download page |
| **AnimateDiff**: AnimateLCM, v3; optional v2, SDXL beta and SparseCtrl | Animation with SD 1.5 | 2.5 GB, and 3.2 GB for the optional ones, installer | Apache-2.0 |

### Control, enlarging and helpers

| Model | What for | Download |
|---|---|---|
| **ControlNet 1.1 for SD 1.5** (fp16): canny, depth, openpose, tile, lineart, softedge, scribble, inpaint, with **QR Monster v2** and **IP-Adapter Plus** | Keep a structure, a silhouette, a face or a style | 8.7 GB, installer |
| More ControlNet 1.1: mlsd, normal, segmentation, shuffle, ip2p, lineart anime | The rest of the family | 4.1 GB, installer |
| **ControlNet Union ProMax for SDXL** (xinsir) | Many controls in one file | 2.4 GB, installer |
| **LCM LoRAs** for SD 1.5 and SDXL, **360Diffusion LoRA** | Drawing in 4-8 steps; panoramas | 1 GB with the safety checker, always installed |
| **Real-ESRGAN** x2, x4 and x4 anime | Enlarging pictures and video | 0.15 GB, installer |
| **Gemma 4 E4B** (Google) | The 🌐 prompt writer | 4.9 GB, installer |
| **Segment Anything** ViT-B | Selecting with a click | 0.36 GB, installer |
| **SeedVR2 3B** (ByteDance) | Drawing a new place again, sharp (Replace the environment) | 4 GB, on demand |
| BiRefNet, LaMa, RVM, YOLO 11, FILM, Depth Anything, MiDaS | Cut-outs, erasing, mattes, checks, in-between frames, depth | Each is fetched by the tool that uses it |

## Extensions

**41 extensions**: 18 that come in this repository and 23 by other authors, at fixed versions tested together. The
installer asks which parts you want.

### Forge Studio's own

| Extension | What it adds |
|---|---|
| `sd-forge-video-studio` | **Video Studio**: Wan 2.2, LTX 2.3 and MiniMax-H3 video, Ingredients, Replace video (a character, the environment, an object), sound |
| `sd-forge-studio` | **Forge Studio Editor**: the timeline and the image workspace |
| `sd-forge-characters` | **Characters** and the **Storyboard** |
| `sd-forge-dialogue` | **Dialogue**: talking shots |
| `sd-forge-simulation-360` | **Simulation 360**: worlds to move through |
| `sd-forge-time-strata` | **Time Strata**: a video as a sculpture of time |
| `sd-forge-deforum` | **Deforum** by the Deforum team, extended with Audio Keyframes, Map Key and live control |
| `sd-forge-flux3` | **FLUX 3 Image Klein** as a normal checkpoint, with an int8 engine for 8 GB |
| `sd-forge-fibo2` | **FIBO 2.0** as a normal checkpoint, and the references panel |
| `sd-forge-ideogram46` | **Ideogram 4.6** as a normal checkpoint |
| `sd-forge-models` | **⬇ Models**: download a model from inside the interface, with its size, sources and licenses |
| `sd-forge-workspace` | The txt2img / img2img layout, LoRA gallery, Recent strip, viewer and Expand |
| `hebrew-translator` | The 🌐 **prompt writer**, from any language |
| `forge-tab-presets` | Save, load and reset a whole tab; the 96 styles; Hires. fix in img2img |
| `forge-ui-skins` | Your own look for buttons, tabs and cards |
| `forge-hebrew-ui` | Interface languages and the translation kit |
| `forge-navigation-bookmarks` | Tabs in folders, in your order |
| `forge-gallery-generate` | A Generate button under the result |
| `forge-rtx-video-super-resolution` | NVIDIA RTX Video Super Resolution as an upscaler |

### By other authors

Thank you to all of them. *Changed* means Forge Studio applies a small patch on top of the author's code. The exact
versions and patches are in [THIRD_PARTY.md](../THIRD_PARTY.md).

| Extension | What it adds | Installed |
|---|---|---|
| [AnimateDiff for Forge](https://github.com/continue-revolution/sd-forge-animatediff) (changed) | Animation with SD 1.5 and SDXL | Always |
| [Cleaner](https://github.com/novitalabs/sd-webui-cleaner) (changed) | Erases objects with LaMa | Always |
| [Panorama Viewer](https://github.com/GeorgLegato/sd-webui-panorama-viewer) (changed) | Looks around 360° pictures | Always |
| [Asymmetric Tiling](https://github.com/tjm35/asymmetric-tiling-sd-webui) (changed) | Seamless pictures, sideways or up and down | Always |
| [Style Selector XL](https://github.com/ahgsql/StyleSelectorXL) | Ready styles for SDXL | Always |
| [AR Plus Plus](https://github.com/altoiddealer/--sd-webui-ar-plusplus) (changed), [Aspect Ratio selector](https://github.com/alemelis/sd-webui-ar) (changed), [Aspect Ratio Helper](https://github.com/thomasasfk/sd-webui-aspect-ratio-helper) | Picture shapes with one click | Always |
| [EVA-CLIP](https://github.com/huchenlei/sd-webui-controlnet-evaclip) (changed) | A helper for ControlNet's PuLID faces | Always |
| [Preset Utils](https://github.com/Gerschel/sd_web_ui_preset_utils) | Simple presets for settings | Always |
| [Infinite Zoom](https://github.com/v8hid/infinite-zoom-automatic1111-webui) (changed) | Endless zoom videos | By default |
| [HakuImg](https://github.com/KohakuBlueleaf/a1111-sd-webui-haku-img) (changed) | Picture effects and layers | By default |
| [3D Openpose Editor](https://github.com/nonnonstop/sd-webui-3d-open-pose-editor) (changed) | Poses a 3D figure | By default |
| [Live Portrait](https://github.com/dimitribarbot/sd-webui-live-portrait) (changed) | A face that copies another face's expressions | By default |
| [Replacer](https://github.com/light-and-ray/sd-webui-replacer) | Replaces things in pictures and videos by name | If you choose it |
| [Segment Anything](https://github.com/continue-revolution/sd-webui-segment-anything) (changed) | Masks with a click | If you choose it |
| [ReActor, SFW edition](https://github.com/Gourieff/sd-webui-reactor-sfw) (changed) | Face swap, with its NSFW filter | If you choose it |
| [Dynamic Prompts](https://github.com/adieyal/sd-dynamic-prompts) (changed) | Random variations and wildcards | If you choose it |
| [Prompt Travel](https://github.com/Kahsolt/stable-diffusion-webui-prompt-travel) (changed) | Moves smoothly from one prompt to another | If you choose it |
| [Images Browser](https://github.com/AlUlkesh/stable-diffusion-webui-images-browser) | Browses and searches your pictures | If you choose it |
| [NextView](https://github.com/NextDiffusion/next-view) | A video to frames, and back | If you choose it |
| [Wonder3D](https://github.com/xxlong0/Wonder3D) | 3D views from one picture | If you choose it |
| [System Info](https://github.com/vladmandic/sd-extension-system-info) | Your PC and Forge's versions | If you choose it |

### Built into Forge

ControlNet with its preprocessors (Canny, depth, OpenPose and DWPose, lineart, softedge, MLSD, normal, segmentation,
shuffle, tile, recolor, reference and more), IP-Adapter, PhotoMaker, Fooocus inpaint, Soft Inpainting, FreeU, HyperTile,
Kohya HRFix, MultiDiffusion, Self-Attention Guidance, StyleAlign, Latent Modifier, Dynamic Thresholding, Never OOM, the
SVD and Z123 tabs (with their own checkpoints), and the SwinIR, ScuNET and LDSR upscalers.

## Optional tools

Separate programs that some features use. Each tab says when one is missing and what it would add;
[the README](../README.md#optional-tools) says where to put them.

| Tool | What it adds |
|---|---|
| [FaceFusion](https://github.com/facefusion/facefusion) (in the installer, off by default) | Sharp lips in Dialogue, face swap in Video Studio |
| [MMAudio](https://github.com/hkchengrex/MMAudio) | Sound effects made from the picture |
| [ACE-Step 1.5](https://github.com/ace-step/ACE-Step) | Music |
| [Whisper](https://github.com/openai/whisper) | Captions |
| [Hunyuan3D-2](https://github.com/Tencent/Hunyuan3D-2) | 3D models of characters and objects |

## What you need

Windows 10 or 11, or Linux (new). An NVIDIA card with 8 GB of video memory or more, RTX 50 cards included. 16 GB of
system memory, with 32 GB or more recommended for video. About 15 GB of disk, plus the models you choose.

**[Install it](../README.md#install)**: one click in Pinokio, or `install.bat`.

Please use pictures, voices and videos of real people only with their permission.

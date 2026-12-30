# Video Studio (סטודיו וידאו)

Wan 2.2, LTX-2.3, and MiniMax-H3 video generation inside Forge, built for 8 GB graphics cards (written and measured on an RTX 3070 Laptop,
8 GB, with 48 GB of system memory).

Five sub-tabs, one **Generate video** button, and a visible **Video model** selector:

| Sub-tab | What you give | What the video engine does |
|---|---|---|
| **Text to Video** | a prompt | Only the video prompt. Behind the scenes the 🌐 writer turns it into the prompt of the opening picture (target `first_frame`), FLUX 3 Klein draws that picture (8 steps, even when another image checkpoint is selected), and Wan or LTX animates it; LTX adds synchronized sound. **Advanced: the opening picture** chooses who draws it (FLUX 3 Klein, the selected checkpoint with its own steps/CFG/sampler, or for LTX no picture at all), and takes a picture prompt of your own. Without FLUX 3 Klein installed, Wan uses the selected checkpoint and LTX the words alone |
| **Image to Video** | one picture and a prompt | a clip that starts on the picture |
| | **➕ Last frame**: a second picture | a clip that starts on the first picture and ends on the last, doing what the prompt says in between |
| | **➕ Another picture**: up to six | one part per pair of pictures (1→2, 2→3, …), all made in one run and joined into one video; each part can have its own description, and Length is per part |
| **Ingredients to Video** | up to four pictures (people, a pet, an object, a place) and a prompt | a video with them in it, keeping their looks, doing what the prompt says (like Flow's Ingredients) |
| **Replace video** | a video, and: | Wan 2.2 or MiniMax-H3 (the default once it is set up); everything that is not replaced stays as filmed |
| ... **Replace a character** | a picture of a character (up to four) | the person in the video becomes the character: motion, expressions, camera and background stay |
| ... **Replace the environment** | words or a picture of a place | the people stay, the place around them is drawn anew and lights them |
| ... **Replace or add an object** | a few strokes of paint on a frame, and words or a picture | the thing under the paint is replaced or removed, or a new one is added there |
| **Image + Audio to Video** | a picture, an audio recording and a scene prompt | LTX animates the picture to the recording and preserves the source audio in the output |

## The page (laid out 2026-11-26/27 from Shai's mock)

- **Left:** **Quality** (a list) opens the sub-tab bar, then the kinds of video (Text to Video, Image to Video, ...);
  under them a card with **Shape** as tiles with the shape drawn on each (portrait, landscape, square, 4:5, 3:4),
  **Length** and two switches (smooth motion, AI sound); then the open sub-tab, the prompt and Styles. Everything
  technical is folded into **Advanced settings** and **Models**; Text to Video's note and **Advanced: the opening
  picture** sit at the bottom of the column (on that sub-tab only).
- **Right:** **Model**: a row of picture buttons (MiniMax-H3, LTX 2.3 Q3/Q2/Q4, Wan 2.2 Q3/Q4; pictures in
  `assets/models/`, ⬇ on a model not downloaded yet). Under it **one window**: while a video is made it shows the
  picture made so far with a spinning 🐸, the share done in % and the time left (no bar); the moment the video
  arrives the same window plays it. Under the window one big button: **Generate video**, which turns into **Stop**
  while anything is being made (a video, Refine, sound). Then the outcome line, Forge Studio's timeline drawer and
  the small buttons (Continue, Show the last video, Open the output folder, Send to Forge Studio Editor).
- Shape and Quality decide the size of Text to Video and Ingredients for every model. (Before this, MiniMax-H3
  filled Width/Height with 608x352 on Text to Video, which overrode a 9:16 Shape; now a 9:16 H3 clip is 352x608.)
  The H3 qualities are named by area: *fast (about 350p)* and *sharper (about 480p)*.
- The model is a radio now: other pages read it with `videoStudioModel()` (the 🌐 writer and Characters do).

## Replace video

One tab for everything that changes a filmed video, with three sub-tabs and one card of choices above them:

* **Made with**: *Wan 2.2*, or *MiniMax-H3*, the default once its files are here. An object is always MiniMax-H3's. Its
  license is stated beside the choice.
* **Quality of the new video**: 480p, or 350p for a quick draft. The result is enlarged after.
* **Speed**: 4 steps or 8, both with the Turbo Fusion LoRA.
* **Download the missing files** gets what MiniMax-H3 needs for this tab: the reference model
  (`Ref2VA W4A8`, 12.5 GB), the Turbo Fusion LoRA (`lightx2v/Minimax-H3-Turbo-Fusion`, 0.8 GB) and, for characters,
  the character swap LoRA (0.16 GB). Its text encoder and VAE are shared with Text to Video.

How it works with MiniMax-H3 (`engine/h3_edit.py`). The video is first read in Video Studio's own environment
(`engine/animate.py prepare_edit`): who is where (DWPose), and the outline of the person, of everyone, or of the painted
thing (SAM 2.1; RVM for soft hair). Then H3's reference model gets the filmed video twice: at half size as `<Video 1>`,
which it watches, and as the latent it draws over, where a mask says what may change. The pictures are `<Picture 1>`,
`<Picture 2>`, ... Outside the mask the result is the film itself, pixel for pixel. Up to 30 s in windows of 5 s; each
window starts on the last 22 frames of the one before.

* **A character**: all of them are drawn in one run. The outline that may change is wide, since the new one can have another
  shape, hair or clothes. A side or back view (from Characters) is sent only when the video shows that side: shown one
  it did not need, the model turned the head the wrong way. A second picture with no person chosen takes the next person
  from the left. The prompt is optional; the outfit is taken from the picture.
* **The environment**: everything but the people is drawn. Then the place is held still and the people alone are drawn for
  three more steps, only to see how its light falls on them. The finish is a compositor's (`engine/place_comp.py`), at
  the size of the finished video, not at 480p:
  * with a picture of the place, the drawing is first brought to the picture's light and colours (`tone_to`): in four
    steps the model draws a place darker and warmer than its picture, and noon on a beach came out as brown sand, 25%
    darker. Colours of the two are paired (hue and height in the frame count most), and one change is made for the whole
    video, so nothing flickers; it moves the light by at most x1.57 and never makes the place flatter;
  * the drawn place is cleaned and enlarged on its own. The model's copies of the people can stand up to ten pixels away,
    with a thin light outline round them, and be drawn a little bigger (a second sole under a shoe): they are found by
    their motion and by SAM 2.1 (`copies_seen`, the preparation's own files). LaMa (Suvorov et al., Apache-2.0; `big-lama.safetensors`, the Cleaner
    extension's own file when it is there) paints the people and those copies out, so the place goes on behind the
    filmed people's soft edge; the rest of the drawing stays as it is. LaMa paints every frame on its own and may see sky
    where the last frame had leaves, so its broad light is held to a slow painting carried along with the camera
    (`Steady`): no light spots flash beside a face or a leg. Right under the feet the drawing stays, for it has their
    shadow there, and on a wet street their reflection (`under_feet`); only the edge of a drawn shoe is painted over there (`like_the_shoe`).
    Where the model's soles stand lower than the filmed ones, the ground there is first moved up to meet them, so that shadow,
    ring and reflection touch the shoe (`soles_met`). A pale patch the model draws in the water round a step is painted
    over; neon, a strip of sun and the reflection of the legs stay (`splashes`). Without its file the copies are moved under the
    filmed people instead (`brought_over`) and what still shows beside them is filled with the place's own texture. The
    broad glow round the people is taken out too (light only: the shadows at their feet stay). In a dark place with a
    picture, the grey light the model lays on the road round their legs goes down to what the picture has there
    (`unveiled`); neon reflections keep theirs;
  * **Draw the new place again, sharp** (on by default): SeedVR2 3B (ByteDance, Apache-2.0, `engine/seedvr2.py`, run
    with ComfyUI's own SeedVR2 nodes in one step) draws the cleaned place again at the finished size, so leaves, bark
    and gravel are drawn there instead of only enlarged from 480p. Only its fine detail is kept (under 4 px at the
    finished size): light and colour stay the drawing's, which the people's light is measured against. Its two files
    (4.0 GB, `models/VideoStudio/seedvr2`) come with **Download the missing files** and are optional: without them, or if
    it fails, the **Enlarge** choice makes the place bigger as before. Its VAE needs comfy_kitchen's fp16 conv3d (turned
    on only around the VAE): PyTorch 2.9 for Windows runs Conv3d without cuDNN, and five frames did not encode in five
    minutes;
  * the *filmed* people come from the video itself at the finished size, with an edge matted at that size (RVM, in the
    preparation: hair stays hair) and the old street taken out of its soft pixels. A gap the outline goes over, between
    an arm and a coat or between two legs, is opened when BiRefNet sees it too (`comp.open_gaps`); one that is
    there for a single frame is closed again (`comp.close_blinks`: the shine on a black shoe was taken for the street);
  * they take the new place's light: half from the light around them, half from the light on their drawn copies, smoothed
    over a second, so they no longer brighten and darken while they walk. Into a darker place they go all the way: the
    model tends to leave people filmed by day in daylight. But never darker than people at night are filmed: a face or a
    light coat stays readable, people filmed at night are not darkened again (`still_lit`), and black cloth keeps its
    folds (`in_light`);
  * in a dark place with lamps (neon signs, lit windows: small and much brighter than the rest of the frame) their sides
    take the colour of the lamps on that side, at that height, and white clothes are dimmed (`lamps`, `lamp_lit`); a
    narrow part, a bare shin, takes some of both. Black cloth gets a soft edge of that light, and hair takes it strand by
    strand, paler the whiter it is. By day, in a park or on a beach, nothing is added;
  * a light wrap over their edges, and the film's own grain added to the place.

  *Exactly as filmed* skips the people's light, *Drawn again* keeps the model's own copies (and the earlier finish at 480p).
  With **a picture of the new place** the model watches the people alone, on grey: as long as it saw the old place it drew
  that one again and ignored the picture.
* **An object**: paint over it on the frame. One stroke is enough: SAM 2.1 finds what lies under it at three sizes (the left
  half of a coat, the coat, the woman in it), and **Take: Automatic** takes the middle one. **Show what is found** shows them
  numbered, in about 15 seconds, and **Take** chooses another, or *Only what I painted*. **Add** uses the painted place
  itself, moving with what is under it. **Remove** shows the model a copy of the video where the thing is already blurred
  away. Faces nobody painted over stay the filmed ones.

Measured on an RTX 3070 Laptop, 8 GB (2026-12-12), from the button to the finished file, 5.2 s of video at 480x864,
enlarged to 960x1728 at 48 fps: an object 4.6 minutes, two characters in one run 6.3, an environment 16.5
(2026-12-22: 2 to prepare, 7.6 of it SeedVR2 drawing the place again, 1.3 FILM at 960x1728), or about 9 with **Draw the
new place again, sharp** off. Peak VRAM
7.7 GB. The engine also needs about 30 GB of memory (RAM and page file); Forge's FLUX 3 checkpoint leaves the memory for
it when both do not fit (`runner.make_room`), and is loaded again by the next picture.

Limits: hands that hold each other can keep a few pixels of the old sleeve; the shadow or reflection of a removed thing
can stay; a long environment can drift a little in color from one 5-second window to the next.

**License.** MiniMax-H3 comes under the MiniMax H3 Community License, which does not cover the EU, the UK, South Korea and
the USA, and asks commercial products to show "MiniMax H3". Wan 2.2 (Apache-2.0) does the same jobs without it, objects
apart.

## MiniMax-H3 FL2V on 8 GB

Three choices under **Video model**: **Turbo Fusion · 8 steps** (the default), **Turbo · 4 steps** (the fastest), and
**FL2V · W4A8** (20 steps, the linked workflow as it is). Same picture and seed, 480x864, 124 frames: 197, 127 and 259
seconds. The turbo LoRAs (by lightx2v) are fetched with the model. The selector fixes the
linked workflow's settings automatically: Euler + Simple, CFG 1,
video/audio sigma shifts 12/3, Comfy Kitchen attention, Spectrum history in system
RAM, 24 fps, and a valid 17n+5 frame count. **608×352** is the source workflow's
default; **480×864** is the tested portrait profile. A five-second request becomes
124 frames (5.167 seconds), as required by H3.

MiniMax-H3 works in Text to Video, Image to Video, first+last-frame FL2V, and
multi-picture chains. It uses Qwen3-VL 4B INT8 plus the v3 MLP ClipProj, the W4A8
FL2VA diffusion model, and the INT8 video VAE. The four pinned files total 21.59 GB;
downloads use aria2c when available, resume partial files, and verify exact size and
SHA-256. Wan/LTX assets and settings are not replaced. LoRAs made for H3 go in
`models/VideoStudio/h3/loras` or `models/Lora/h3` and are chosen in the LoRA slots or by `<lora:name:weight>`.

Under **Models**, choose it and press **Download and set up this model**: one click downloads
the four files (with aria2c, 8 connections, resuming) and, beside them, sets the engine up; when FIBO 2.0's
engine is not there yet it is built first (its ComfyUI at the shared revision and its Python 3.11 environment,
with a Python 3.11 from the py launcher or fetched by uv), then MiniMax-H3's nodes. Press **Refresh** to follow
it. (**Set up MiniMax-H3 engine** alone does the engine part, FIBO's included.) The worker reuses the compatible pinned FIBO ComfyUI/Python runtime and keeps
ClipProj and Spectrum in `video-studio/h3/runtime`; it does not install into Forge or
edit the shared ComfyUI tree. No ComfyUI server needs to run.

Measured end-to-end on the RTX 3070 Laptop 8 GB: a real first+last-frame 608×352
render completed 124 H.264 frames at 24 fps in 208.6 seconds, with 5.372 GB peak
allocated VRAM. The linked workflow decodes video only, so normal Video Studio
MMAudio/speech tools remain available afterwards. Its latent-video Refine path is
not part of this FL2V workflow; choose the 480×864 profile directly for a larger H3
render.

## LTX-2.3 on limited VRAM

Choose **LTX 2.3 Distilled 1.1 · Q3 · recommended for 8 GB** above the tabs.
The model switch automatically sets the native 8-step distilled schedule, CFG 1,
24 fps, Euler ancestral sampling, and LTX quality choices. The recommended 8 GB
starting point is **416p**; 288p is a quicker draft. Exact dimensions are aligned
to 32 pixels and frame counts to 8n+1. A requested duration is rounded to the
nearest valid frame count (within one sixth of a second). Frame size and duration
still determine activation memory; a larger quant does not replace that memory.

Q3 is the default compromise between retained detail, system memory and streaming
cost. Q2 is offered for tighter memory; Q4 for higher quality with more headroom.
The three choices use the same encoders and VAEs. Model downloads are selected
individually, use pinned Hugging Face revisions, and verify SHA-256 after download.
The Q3 package is about **21.2 GB** including Gemma 3 12B Q4_K_M, the LTX-2.3
embedding connectors, and both video/audio VAEs. Existing Wan assets are retained.
Allow system RAM for CPU offload as well as VRAM; 32 GB or more is recommended.

Measured on this RTX 3070 Laptop: a 5-second 736×416 clip, 8 steps, native sound,
and a cached prompt completed in about 117 seconds, peaking at 5.99 GB allocated
VRAM. A 3-second audio-driven portrait, FILM to 48 fps and x2 enlargement to
832×1408 completed in about 186 seconds, at 6.07 GB allocated VRAM. Cold text
encoding adds time; timings vary with the scene, resolution and available memory.

Under **Models**, choose an LTX model and press **Download and set up this model**: its files and its engine in one click.
The LTX worker has its own environment under `video-studio/ltx/env`. Setup can
reference an already installed compatible FIBO or Video Studio environment
read-only, avoiding duplicate CUDA installations. Additional packages install in
the LTX environment only. ComfyUI and ComfyUI-GGUF are pinned to the revisions in
`videostudio/ltx.py`; no separately running ComfyUI server is required. The native
Comfy LTX nodes perform conditioning, joint audio/video sampling and tiled VAE
decoding. GGUF blocks stream between CPU and CUDA; the text encoder unloads before
the diffusion model starts. Encoded prompts are cached between jobs.

Both backends share Image to Video, first/last frame conditioning, chains of up to
six pictures, Continue, Styles, FILM and enlargement. Ingredients with LTX goes through
one FLUX 3 Klein first frame of all the pictures (see Ingredients to Video below).
Phantom keeps its dedicated **Wan** model and Replace video its own choice of engine, even
when LTX is selected; they are not represented as native LTX capabilities.

**LTX synchronized sound** generates sound during video sampling and takes priority
over automatic MMAudio. Disable it to make a silent clip or use the existing
MMAudio workflow. **Image + Audio to Video** uses the supplied recording as audio
conditioning and copies that audio into the final clip, including after FILM.
Use a clear, visible face for dialogue; prompt following and lip quality depend
on the shot and model. For deterministic speech editing, the existing speech and
MuseTalk tools also remain available after either backend generates a clip.

LTX Refine re-encodes the rendered motion at the requested size (up to 576p on
these profiles), runs the late distilled steps, and retains its original audio.
Refine follows the last video's model family; it never sends LTX latents to Wan.
Multi-part refinement follows the existing single-clip restriction.

LoRAs are separated by model family. LTX adapters live under
`models/VideoStudio/ltx/loras` or `models/Lora/ltx`; they can be selected in the
normal slots or referenced by `<lora:name:weight>`. Wan adapters never load into
LTX. A LoRA with no compatible model layers fails with an explicit message.

The worker uses the existing job lifecycle: progress events, queue locking,
background completion and cancellation. Outputs retain `.first.png`, `.last.png`
and `.json`; LTX metadata includes the backend, base frame rate/count, audio
mode, model and peak allocated VRAM. These private outputs and downloaded model
files do not belong in a source release.

The 🎬 button under the txt2img and img2img results sends the picture to Image to Video (it used to go to the SVD
tab).

Forge Studio's frame dialog and Simulation 360's camera button can also send PNG frames here. Repeated sends
fill the next free Image to Video picture (up to six) or Ingredient (up to four), preserving existing inputs.
Image to Video reveals additional rows and updates its picture count automatically. A full destination asks
you to clear a slot; it never replaces a picture silently. Capture several shots or world viewpoints to collect
references, then write the prompt and Generate when ready.

In a video made from several pictures, each picture is a frame of the video (part 1 ends on picture 2 and part 2
starts on it, so that frame is kept once). The two Wan experts are loaded once for all the parts, and FILM and the
enlargement run once on the joined video. Refine works on single clips, not on these.

After a clip is made, **Continue from the last frame** puts its last frame into Image to Video, so a longer
scene can be built from 5-second pieces.

**Refine the last video** is a video Hires fix. Make takes quickly at 480p (about 5 min for 5 s, 8 min for 7 s),
and when one is right, refine it to 576p or 720p. The take is encoded at the larger size and only the last one
(light) or two (stronger) of the four steps run on it, so the motion and the composition stay and the detail is
drawn again. 576p is exactly 1080x1920 after x1.875 enlargement. 720p fits clips of up to 5 s on 8 GB.

A job runs on by itself: reloading or closing the page does not stop it, and Forge's queue stays held until it
ends. **Show the last video** brings back the newest result (or the progress of the running job).

## Sound and speech

**Sound and speech for the last video** puts sound on a finished clip:

* **AI sound effects (MMAudio large 44.1 kHz)**, generated from the frames themselves (what is seen, and when it
  moves) plus optional plain English words ("waves on a beach, footsteps on sand"). Clips longer than 8 s are made in
  overlapping 8 s windows and crossfaded. When the clip also has speech, the background is made from the words only:
  a talking face on screen makes MMAudio murmur.
* **Speech from text**, in Chatterbox's 23 languages. Hebrew goes through Phonikud first, which adds the vowel marks
  and stress (Chatterbox's Hebrew is barely intelligible without them). Voices: four Hebrew samples (two men, two
  women), or **copy the voice of a recording** (5-15 s of clear speech, any language). A fast Hebrew voice (Piper,
  one male voice, a few seconds a line) is there too. Phonikud's voices are licensed for non-commercial use.
* **Speech from a recording**: a sound file or the microphone.
* **Lips moved to the words (MuseTalk 1.5)** over the whole clip, so the lower face looks the same before, during
  and after the words. If the speech is longer than the clip, the video plays once and holds its last frame;
  MuseTalk continues animating the mouth there. Motion is never replayed or reversed to fill long speech.
* **The mix**: speech at its start time, the background ducked under it, the whole at about -14 LUFS.

Measured on the RTX 3070 Laptop: a 7 s Hebrew line takes about 1 minute (Chatterbox), effects for a 7 s clip about
1.5 minutes, lips about 1.5 minutes. Faces need to be reasonably large for lip sync: make a medium close-up (Image to
Video from a crop) for a character who talks.

## Ingredients to Video

Choose the workflow in the tab; it stays interactive for both video families.

**Automatic** (the default) uses the first-frame way whenever a complete FLUX 3 Klein is installed, and Phantom
otherwise. Explicit Phantom uses Wan independently of the main video selector; the result details name the engine
actually used.

**First frame by FLUX 3 Klein, then the selected video model.** FLUX 3 Klein draws one frame of the scene with all
the ingredient pictures as its references - its own editing, each picture at its own shape (`p.flux3_references` in
sd-forge-flux3) - and the selected Wan or LTX model animates it as Image to Video. Klein reads a whole character sheet
and keeps the face, the clothes and the drawn style; Image to Video keeps what the first frame shows. Measured on
Shai's 3D character sheet (2026-11-09): this kept him; Phantom kept his clothes but drew a different, real person.

FLUX 3 does not have to be the selected image checkpoint: with another one selected, the extension loads Klein's own
engine for that one picture and unloads it afterwards; the selected checkpoint and its options stay as they were.
The frame is drawn at 8 steps: on a two-character frame (1376x768, two references) 8 steps looked as good as 16 in
42 s instead of 83 (2026-11-11). Measured end to end with two pictures and LTX Q3 at 416p, 5 s, native sound, FILM
48 fps and x2 enlargement: 6.5 min, both characters kept through the shot, 5.8 GB peak VRAM. A temporary engine adds
about 20 s of loading. Video Studio's Stop works during this first-frame phase as well as during the video worker.

A native LTX Ingredients route (the official IC-LoRA recipe: Dev Q3 + Ingredients adapter on a reference sheet) was
built and tested on 2026-11-11 and removed: it returned the pictures as separate panels instead of one scene, needed
a 23 GB extra package, and was slower than the first-frame way.

**Phantom: the pictures go into the video.** Phantom-Wan 14B (ByteDance's subject-to-video model on Wan 2.1 14B; the FusionX merge, so 8 steps at CFG 1 are
enough; Q3_K_M GGUF, 7.2 GB in `models/VideoStudio/phantom`). Each picture is encoded by the VAE into one latent frame
of its own, and they go along after the video's frames, clean at every step (ComfyUI's `WanPhantomSubjectToVideo` /
`time_dim_concat`); the model's answer for them is dropped. The pictures are fitted whole on white, as Phantom was
trained (a crop would cut a head off). Name each ingredient in the prompt ("the white dog from picture 1..."). The
shape is the Shape at the top of the tab (shared by every sub-tab, with the picture sampler). Wan 2.2 high/low LoRAs
are left out (another model); Wan 2.1 14B LoRAs fit.
Measured on the RTX 3070 Laptop: 832 x 480, 5 s, two ingredients in 8.5 min.

**Character sheets** (`videostudio/sheets.py`). A reference sheet - front, side and back, rows of heads, a close-up,
on a studio backdrop - shows one person many times and small; given whole, Phantom reads a crowd and the person in
the video comes out a stranger. So a sheet is split before it goes in: Time Strata's BiRefNet-lite cuts the figures
out (on the card in under a second when it has room, ~6-20 s on the processor), the tallest are the full-body views,
the front is the first of the widest (arms out; the side view is narrow, the back comes after the front), and a big
figure cut by the bottom edge is the close-up. The front and the close-up go in as two ingredients of the same
person. It runs only for pictures on a smooth backdrop, and only when the full-body figures share their colours
(same clothes, same skin), so a photo of several different people is used whole. The details under the video say
when a sheet was split.

## Replace a character with Wan 2.2

Chosen with **Made with: Wan 2.2**. Wan 2.2 Animate 14B in its replacement mode (Q3_K_S GGUF, 8 GB on disk), with the lightx2v I2V distill LoRA (so 6
steps are enough) and the relight LoRA (the character takes the scene's light). What happens:

1. **Find the people** numbers everyone on the first frame, from the left; choose who is replaced.
2. The video is read at 16 (or 24) fps. DWPose finds that person's whole-body pose on every frame and follows them
   (box overlap from frame to frame); a 512 x 512 crop of the face is taken per frame; SAM 2.1 cuts the person out,
   prompted with their body points on four key frames (other people's points are marked "not this one").
3. The cut-out is grown (7 x 7 dilation, three times) and, by default, filled to its box (the official setting: the
   character may have another shape, hair or clothes); **Outline** keeps more of the background instead.
4. Wan draws the character from the picture into the hole, following the skeleton, with the face motion through
   its face adapter, in parts of 77 frames; each part starts from the last 5 frames of the one before, so they join.
5. The video's own sound is put back (or MMAudio makes one if it had none).

The prompt is optional (empty: the official "the person in the video is moving"), but describing the character
(clothes, trousers, shoes, hair) makes a real difference. Best character pictures: the whole body, facing the camera,
on a plain background. Wan Animate takes ONE character per picture: a picture of several people is numbered too, and
the chosen one is cut out (SAM) onto white before use; **Who becomes whom → Everyone in the picture** replaces each
person of the video with one of the picture (from the left, or reversed), one pass per person, each pass on the
result of the one before. Very different body shapes (a child for an adult) can bend.

Character sheets are recognized before group-person segmentation. The complete
front view is used for Animate, and a large close-up is retained for the optional
face pass. The repeated views are one identity in Find the people as well.
This avoids SAM treating a sheet's many heads as separate people and erasing the
body with its negative prompts. The worker shows and saves the actual front view.

**A character from Characters, with all its angles.** **🔁 Replace a character** in the Characters tab sends the
character's whole-body front view as the picture, and its side and back views with it (its drawn views, or the HD
views cut from the sheet); they show under the picture. With **Each part of the video gets the view that matches the
way the person faces** on (the default), the way the person faces is read from the DWPose skeleton of every frame
(the shoulders' order and width against the torso, the nose, which ear shows), and each 77-frame part takes the view
its frames show most: the back view for someone walking away, the side view for a profile (mirrored when the
person faces the other way; the side view's own direction is read the same way). A part where the person is not
found keeps the view of the part before it. Wan Animate takes one picture per part, so a turn inside a part keeps
that part's view. Only the first character's pass uses the views; uploading another picture, or **✕ Don't use the
views**, drops them. While it works, the progress line says which view each part took ("1 back -> back, 2 front
-> front").

**Also swap in the face of the picture** (optional, off by default; available when FaceFusion is installed next to Forge)
finishes with a face swap: at 480p Wan draws a dancer's face at about 40 pixels with the driving face's expression,
so it is a look-alike; HyperSwap (512 boost) + GFPGAN put each character's real face from the picture on their dancer,
matched by position on the first frame, about a minute per person. Use this for photographic faces;
leave it off for drawn and 3D characters, whose style it can change. The video without it is kept as `-raw.mp4`.

The person is followed by SAM 2 (prompted on the first frame), not by boxes: when two dancers cross, box overlap
jumped to the partner. Each frame's skeleton is the detected body whose points lie inside SAM's cut.

Each frame's area also covers its two neighbours on each side: the VAE packs four frames into one latent frame, and
a fast-moving skirt otherwise left traces in the background that came out as white smoke.

## Replace the environment with Wan 2.2

Chosen with **Made with: Wan 2.2**: slower, and stronger on a glowing place such as lava.

The people of a video stay exactly as filmed; the place around them is drawn anew (a volcano, a snowfield, a
neon city). It is a VFX comp, built from models that fit an 8 GB card, after the way Mickmumpitz shoots AI VFX
(a prepared plate is what the video model starts from, keyframes set the look, the real people go back on top).

**Models it needs.** FLUX 3 Klein, a Wan 2.2 model from Models, and the Replace a character files (SAM 2.1,
DWPose). Its two small helpers, YOLO 11 segmentation (`models/yolo/yolo11m-seg.pt`, 45 MB, the feet check) and
RVM (`models/time-strata/rvm_resnet50_fp32.onnx`, 107 MB, the soft people matte, shared with Time Strata), are
downloaded by the tab itself on the first Preview or Generate and checked by size and sha256.

1. **The camera (in Forge).** The background's motion between each pair of frames is one homography: corners are
   followed with Lucas-Kanade and the homography is fitted with RANSAC, so people who move on their own fall out as
   outliers (`videostudio/camera.py`). Chained, these carry a picture made for one frame to any other frame.
   **An edited video** (several shots) is cut into its shots first: a cut changes most of the picture at once
   (thumbnails 14-18 apart against at most 5 for a fast camera, and their colours stop matching). Each shot gets a
   place of its own - its first frame a keyframe drawn anew, no part, no FILM frame and no camera motion across the
   cut, the matte, the stones, the crust and the people's light starting again. Carried across a cut, the place
   stayed while the filmed people jumped to the next shot, and the comp showed. A shot of under 5 plate frames at
   the very end is left out.
2. **A clean plate (FLUX 3 Klein, in Forge).** Klein's edit draws the new place on the first frame **without the
   people** (**Preview a frame** shows it, with the filmed people of that frame put back on top, and Generate keeps
   it). Every next keyframe (one per ~2.5 s) is what the camera already saw, carried along the camera track (from
   the first keyframe directly where it can, so nothing is redrawn twice), and Klein repairs only the new areas past
   the edges, colour-matched and blended over a wide soft band. Klein usually redraws the whole picture a little
   moved and larger (7% down and 2% larger, measured, when the camera tilted up), so its repair is first laid back
   over the carried picture (a similarity transform from ORB matches; `camera.align_repair`): blended unaligned,
   the band showed a second, fainter volcano beside the first. What Klein is given past the old edge is a soft
   blur, not the edge column repeated: from those straight streaks and the line where they began it drew a post
   standing at the side of the picture, which the video model then kept (`camera.soften_new`). Taking Klein's whole picture each time drifted: every
   edit re-encodes it, and by the sixth keyframe the place had turned blue, soft and noisy. Klein also likes to lower
   the horizon for a dramatic sky, which left far-away people floating in it, so the prompt says where the ground
   ends, measured from the frame's own sky. Before any keyframe is drawn, YOLO 11 finds everyone on every fourth
   frame (it finds the small people far away that a matte model leaves out) and their feet are carried back along
   the camera track to the shot's first frame: the horizon and the far distance stay above the highest point anyone
   stands on during the shot, so someone who walks up a path later in the shot does not walk into a sky drawn there.
   The far distance (a volcano) is drawn into at least the top 18% only when the camera sees a horizon: the filmed
   frame shows sky (4% or more), or Klein's clean plate has at least 8% of haze or sky above its ground. With
   neither (a camera looking down), the clean plate's own textured distant ridge stays. (The filmed sky counts
   because Klein may draw trees up to the top edge, which measured as no haze at all, and that shot lost its
   volcano.) Forced to 18% there, the far words painted a smooth violet mound with a glowing cut-out edge over the
   ridge, whose outline stayed above it as a second line. How far down the far distance reaches, and whether a far
   subject was drawn, goes to the finishing passes (`key{k}-far.json`, the job's `far`).
   Where the camera tilts back up past what the previous keyframe saw, the carried picture there is the first
   keyframe's alone (`camera.next_key`): blended half and half with the previous keyframe's repeated last row, it
   brought pale vertical streaks into the sky that every later keyframe and the video kept.
   Each keyframe is then checked: if the people's feet on that frame stand in its sky (the run of bright grey or
   blue from the top of each column), the part of it under and around those people - from the top down to just
   below their feet, a fifth of the frame wider on each side - is dropped and drawn again by Klein as ground, with
   the horizon above the highest of them, and the one with fewer feet in the air is kept. (Drawing the whole
   keyframe again did nothing on a carried keyframe: the old sky came back with the carry.) A redrawn keyframe
   starts the carry again, so the keyframes after it are carried from it, and the shot's first keyframe is checked
   against everyone's feet over the whole shot, since every later one is carried from it. The check ends as one
   line in the Generate details: "feet check: pass" or "feet check: FAIL" with the keyframe and its share of feet
   in the sky. Where someone stands above a carried keyframe's old top edge, the
   ground there is Klein's repair, told that the ground goes on to the top, not the smoke continued upwards.
   Klein filled the spot a person was taken from with a wisp of smoke; the people walked through that spot later
   and stood in a pale fog, so the words ask for the ground there as solid as around it, with no smoke or mist. Each keyframe is a one-reference edit: given two references, Klein drew
   the second one again and ignored the edit. A picture of the new place (optional) goes along as a second reference
   on the first keyframe only. No side edge stays dark or empty: a band at the edge that is darker than the band
   next to it and flat across (a dark border Klein drew, an edge column repeated where no keyframe sees) is
   replaced by its neighbour's mirror, on the keyframes and again on every finished frame (`camera.edge_guard`).
   A softer, textured darkening toward a side on a keyframe Klein drew from scratch (a vignette, measured 55 -> 42
   over a tenth of the width) is lifted back to the light just inside it (`camera.lift_edges`): carried in as the
   camera panned, it stood beside the side strip as a dark vertical band. It is measured row by row, each edge
   pixel against its own row just inside, from the upper quarter of those ratios, and only a gradual fall-off
   counts: a vignette darkens every row evenly toward the edge, a tree trunk or rock standing at the edge darkens
   only its own rows and is a step. (Taken from column means, a trunk over half the height counted as a vignette and
   the snow under it was lifted into a pale vertical strip.)
   Mirroring any darker edge band also mirrored a lava crack next to a dark rock into a symmetric strip, so the
   band must be flat as well. Above the top edge, when the camera tilts up into a smooth sky or smoke, the seen
   picture is continued as smoke or sky (`camera.extend_up`) instead of Klein's repair, which drew a second ridge
   there; over treetops or buildings (a detailed top) Klein's aligned repair continues them, since a smooth band
   there read as a grey stripe across a forest. A slanted side edge (the camera turned a little) is not a tilt up:
   the top rows of the columns beside it are unseen too, and the smoke continued from them stood down the side as
   a grey pillar. A side edge is told from a top edge by its steepness (a tilt's top line stays near level even
   when the camera rolls); counting the fully unseen rows of a tilt as a side strip left the whole top to Klein,
   which drew a second volcano over the first. Below that edge too, in the soft band where the seen picture fades
   out, it fades into the continued smoke and not into Klein's repair, whose volcano (drawn higher up) showed
   through there as a faint second cone. A narrow side strip (under a fifth of the width) where Klein's repair does not continue the seen
   picture - it had redrawn the place from another height, smoke where the carried picture has ground - is the
   seen picture next to it shifted over the strip instead (`camera.mirror_sides`, measured per row in LAB),
   mirrored only in the last few pixels at the edge; a wide mirror showed its fold as a light line and made
   stones a symmetric pile. The shifted band is a copy, so a thing of its own in it (a cairn on the skyline) stood
   beside itself: in rows of smooth smoke or sky (where a thing stands out as a silhouette), a blob bigger than a
   stone and far from its row's median is taken out of the copy - the row's own colour with the next band's fine
   texture, fading in from the seen edge, so the thing goes on a little and melts into haze instead of ending at a
   straight line. Not in rows of rough ground: a dark patch there is ground, and washing it out made the strip a
   pale flat column again. Klein's repair is no way out: it had a cairn of its own at the edge. Not where something glows next to the edge: a lava crack copied there became a
   symmetric blot the video model kept.
   **No plants the words did not ask for**: a keyframe that kept a plant of the video (measured by excess green,
   `places.green_mask`; a darkened bush is below any saturation test) has that plant filled from the ground
   around it first and then repaired by Klein as ground (`ui.redraw_green`). Greyed instead of filled, Klein
   drew it as a dark soft patch. Skipped when the words ask for green.
   **Far away** (optional, e.g. *a huge volcano erupting, glowing lava falls down its dark slopes*) is drawn after
   the clean plate, by a masked Klein edit of only the haze or sky above the ground on the first keyframe (the band
   is measured: the rows from the top with little detail and no glow). Put in the main words instead, Klein composed
   a new view around the volcano and dropped the horizon to a third of the picture, so the far people floated again.
   The later keyframes carry it along with the rest, and Wan is told about it.
3. **The people (DWPose + SAM 2.1 + RVM).** Everyone found on the first frame is followed by SAM 2.1 as an object of
   their own. When someone new walks in (two checks in a row), the tracking window is cut there and starts again
   with everyone followed so far plus the new person. Someone found late was usually there before (DWPose missed
   a small child far away on the first checks, and a newcomer must be seen twice): SAM follows them backwards from
   there to the shot's start, until they are out of view or their mask jumps; without it a child standing in the
   shot from its first frame was missing for its first second. RVM's matte is joined to it near the people, which adds what
   they hold and wear (a backpack SAM's body points left out). A small part of the matte beside someone but not
   joined to them - the head of a flower held by a stem too thin for both mattes - is joined back along RVM's soft
   matte where that runs to them as a thin line (the stem, found as the strongest path through the soft matte).
   **What a hand holds.** RVM often has nothing there while a small held thing moves at arm's length (a carnation
   held out was empty in its matte for 1.5 s), and later its soft cloud beside the stem pulled in a grey patch of
   the filmed street. So a part of SAM's matte apart from the body, no bigger than half a hand's box, within two
   hand sizes of one of DWPose's hands, not taller than wide and with no body keypoint in it (not a person), is
   what that hand holds: it is joined to the hand along the thin line the frame itself shows (pixels that differ
   from their 7 px median; the weakest fifth of the path must stand out; a small price per pixel keeps a blurred
   stem straight), and RVM's pixels within its own size of the part and its stem are left out. It counts only
   when held parts are found on 5 of the 9 frames around (a far child's head beside a raised hand for two frames
   is not held). Frames where SAM lost the held part for a moment (up to 6 frames, same shot) get it back from a
   nearby frame that has it: looked for around where it was by colour over its shape, taken only when the best
   match is clearly better than the area around it (half the typical error), then joined to the hand the same
   way (the stem may be motion-blurred there). A held thing has its own alpha: no erosion and a hard edge (0.6 px),
   and in the comp it is treated like skin - a quarter of the ambient colour pull and of the relight, no light
   wrap and no "low sun" rim calming (a red flower read as warm backlight) - so a carnation stays pink and its
   stem shows (chroma 16 -> 24 of the filmed 47 on a snowy forest, where the place's darker light takes the
   rest). Otherwise a part beside someone is left out, since alone it floated in the air as a blob. The cut loses a pixel at its edge, which still holds
   the filmed background, and gets a soft edge; on the edge no channel may be brighter than the person just inside
   it (despill), so no light fringe shows on a dark place. DWPose's feet are kept for the stones (below).
   **What someone sits on** goes with them: for everyone DWPose sees sitting (thighs near level), SAM is asked
   about points beside and below their hips, and a mask that is a thing of its own (not a person, not the whole
   ground) reaching the hips - a bench, a chair, a low wall - is followed and kept from the video like the people.
   The place is drawn empty, and a bench drawn somewhere else left a woman sitting on the air.
4. **The place (Wan 2.2 I2V, first + last frame).** The keyframes carried to every frame make the prepared plate.
   One clip is drawn between each pair of keyframes, starting from its stretch of the plate noised to the chosen
   strength (**Strong**: from step 1 of 4, high-noise expert for one step; **Gentle**: from step 2, the low-noise
   expert only), so the camera move stays and the place comes alive (flowing lava, smoke, light). Wan draws the
   place empty: the people never go through it, so they cannot leave ghosts. The plate is every second frame of a
   24-60 fps video; FILM draws the frames between. Each expert loads once for all the parts.
5. **The finish of the plate** (`videostudio/look.py`, **Finishing**; the lava, stones and heat passes run only
   when the place has glowing ground):
   * green plants the keyframes kept turn to the place's ash (unless the words ask for green), found by excess
     green rather than saturation, since a graded bush is dark and dull green;
   * **Lava crust and flow**: thin veins far away on the ground are dropped (they read as floating squiggles; above
     the horizon nothing is dropped, so a far volcano keeps its crater and the lava run down its slope), and the channels
     get a cracked black crust with bright gaps, open in the hot core of wide channels (on the ground only: over a
     far crater the crust became a ring of cracked cells, a glowing portal on the volcano's side). The crust is a Voronoi
     crack texture on two flow-map phases: carried with the camera track and along the channel (structure tensor
     of the channel mask, toward the camera), each phase reset while its weight is zero, with a slow pulse;
   * **Stones under the feet**: where DWPose finds a foot planted (still between two checks once the camera's
     motion is taken out; a carried child's feet are skipped), a dark stone is put on the ground and held there along
     the camera track for a few seconds either side, only where the plate glows under it, with a hot rim;
   * the glow lights the ground around it, falling off with distance (on the ground only: spread over a far
     crater's smoke and cone it made a round glowing disc), and the far field sinks into smoke lit from below;
   * **a dark sky** (with Lava crust and flow): the bright, grey, unlit top of the picture - a pale overcast reads
     as a cloudy day, not an active volcano - is graded to heavy charcoal and brown, darkest at the top, lit orange
     from below where it meets the ground and over the glow, its cloud shapes kept (a little stronger than drawn).
     Smoke the crater lights is darkened too (only the lava itself is kept bright: left out, the crater-lit smoke
     stayed as a round orange disc around the crater), turned from pink to orange, and the crater's pale core
     to deep orange: left bright in a darkened sky it read as a round sun. It stays lighter than the dark ground, so
     the volcano's outline reads;
   * **Heat shimmer and embers**: the plate (never the people) wavers just above the glow, and embers rise from it
     with motion blur, carried with the camera.
   * the heights of these passes (the far field, the sky, the ground's lava and light, the crater's light) were laid
     out for a camera that sees a horizon. For a shot whose camera looks down they follow how far down its far
     distance reaches (scaled by its band against 18%, at least 0.3), the orange from below goes only where
     something glows near, and a thin strip of far land with no far subject drawn takes the ground's colour family
     (its brightness and texture kept): at the fixed heights the passes laid a pink sky with an orange cut-out
     outline over it, haze over near ground and a crater's light column over lava spots on the ground.
     At the sky's boundary (found on the smoothed mask, so stony ground is not taken for one) a pixel that is half
     sky, half ridge is finished as that mix of its brightest and darkest neighbours' finished colours, and the
     sharpening there keeps texture only: given the mask's share of the darkening it came out darker than both sides
     (a dark hairline like a crack) or paler (a glowing line), and the sharpening rang along the ridge.
6. **The comp.** The filmed people over the finished plate: their blacks and light level matched to the ground
   around them (filmed daylight is flatter and brighter than a dark place, and that alone made them look pasted
   in), the place's tint, warm light from the glow stronger toward their feet and on the edges that face it (a
   rim), a little of the background wrapped over the edge and a soft contact shadow. The rim and the wrap reach only
   a few pixels in (a distance transform), so a thin leg keeps its own colour instead of turning pale and
   see-through; their blacks go down to the ground's but are never lifted above their own (a hazy drawn ground
   has grey blacks, and matching those halved the people's contrast with raised blacks - measured 0.5 x + 19 - so
   they read as pale figures in a fog); very dark pixels are lifted evenly rather than by a large gain, which
   turned their colour noise into blue specks; the haze and the bloom are kept off the people. In a place with no
   fire of its own (snow, a forest, a night street) the people take its ambient light instead: its colour, more in
   their shadows (a cool fill from the sky), the filmed key light's colour taken off their highlights (a low warm
   sun on the hair and shoulders turned to the colour of the rest of them), and a little less exposure where the
   new place is darker than the filmed one. Then three measured steps in LAB against the drawn place right around
   them (by eye, the street sun stayed on the hair and a vest stayed street-bright): their colours spread around the
   place's own cast no more than the place's colours do (a dim forest is grey-blue; measured on the snowy forest,
   gloves went from b +6 to about the snow's -12), warm highlights pulled to the colour of the place's own
   highlights (not a green-yellow vest), and their near-whites (bright and near-neutral: gloves, not a vest) no
   brighter than the place's diffuse white (at most 0.65x; measured: gloves at the snow's shadow, the people's mean
   lightness 62-68 -> 55-59 in a dusk forest). Skin hues get a quarter of the colour changes, so faces stay natural. A place of fire keeps the warm
   light from the glow. Measurements are smoothed over time so the
   light does not flicker. Matching a bright daylight film to a dark place takes their contrast down (measured
   0.45x on a man walking over lava), and their own texture went with it, so the jeans read as soft and
   see-through though their matte was solid: their local detail (above a 1.5 px blur at the source size) is kept
   at the square root of that gain instead (legs 10.4 -> 13.8 in sharpness at the same brightness), and so is
   the middle-scale detail well inside them (to 6 px), where a soft, low-bitrate source keeps most of its texture
   (+25% on a man filmed close).
   **One final grade** then goes over people and place together: bloom from the glow (over
   the horizon a far crater's light goes up into its smoke as a narrow column lit from below, broken by the
   smoke's shapes, instead of a round bloom that read as a sun; only where a far subject was drawn), one
   curve (warm only on a place of fire), grain and a slight vignette, the step that makes the layers sit together.
7. **Enlarging.** Real-ESRGAN enlarges the finished video, but it paints small, soft filmed people into smears,
   so the people are put back from a plain Lanczos enlargement of the comp (lightly sharpened), and the grain goes
   on after, once, over everything at the final size. Smooth areas of the place (sky, haze, smoke, snow) and a few
   pixels around them take the plain enlargement too (`post.smooth_from_plain`): Real-ESRGAN adds nothing there
   and drew a dark outline along their edges (a distant ridge against the sky: 3.2 levels deep, 18 at worst,
   against 0.7 for the plain enlargement). The video's own sound is put back.

Check videos are left in the job's work folder: `people.mp4` (the matte), `plate.mp4` (the carried keyframes),
`background.mp4` (the drawn place) and `comp.mp4` (the comp before enlarging). Turn off **Keep the filmed people**
to get the empty place alone.

Measured on an 8 GB RTX card at 480p: Preview a frame 75-90 s; Generate 9-15 minutes for 5.5 s (9 for a steady
landscape clip with 3 keyframes, 15 for a moving portrait clip with a cut and 6) and 52 minutes for 22 s of an
edited video with 3 shots: keyframes 10.6 min (13, ~50 s each), people 4.6 min, Wan 9.7 min with its conditions,
decode 1.9, FILM 1.0, finish and comp 12.0, enlarging 4.4, the people put back sharp with the grain 3.4. The card
peaked at 7.3 GB. **Stop** ends a job within a second, at any step, and frees the card.

Limits:
* The place is drawn for the camera's view; a camera that turns far away from what the keyframes saw makes Klein
  invent the rest at the next keyframe, and a fast whip pan can show the seam between the two for a moment.
* People are cut from the filmed video at its own sharpness; a soft phone video stays soft (they are not
  re-drawn). Hair and motion blur are cut with RVM's soft edge, but a person crossing a very busy background can
  keep a little of it in their hair.
* Light that is part of the filmed picture stays in its shape: a low sun behind someone still lights the same side
  of their hair. The comp takes its warm colour off and matches their level to the place, but does not move it.
* Only what people sit on is kept from the video; what they lean on or hold large (a car, a door) is redrawn.
* Nothing in the new place touches the people: they cast a soft contact shadow and take the place's light, but do
  not splash lava or leave footprints in snow; the stones under their feet are only for glowing ground.
* The finishing passes are written for a glowing place (lava, fire); on any other place only the grade runs.
* An edited video gets a new place for every shot, drawn from that shot's first frame: they share the words but
  not the exact layout, so a cut shows the same kind of place, not the same spot from another angle.
* Far away: Klein draws a clean, simple cone for "a volcano"; ask for its shape in the words if it matters.

## The Wan model

Wan 2.2 I2V A14B with the lightx2v 4-step distillation of 2026-04-12 (`lightx2v/Wan2.2-Distill-Models`), as GGUF
(`Abiray/Wan2.2-LightX2V-260412-4STEP-GGUF`), Q3_K_M: 7.2 GB for each of the two experts. The high-noise expert
lays out the motion for the first two steps, the low-noise expert draws the detail in the last two. CFG 1,
shift 5, Euler. The text encoder (UMT5-XXL fp8) and the VAE (Wan 2.1) are ComfyUI's repackaged files.
A Q4_K_M pair (19.3 GB) is listed under Models for a sharper result when there is disk space.

## How it fits in 8 GB

* **Separate process.** Each job runs in `videostudio/engine/worker.py`; Forge frees its own models first and
  holds its queue while the job runs. Everything the job loads is returned when it exits.
* **Weights stay in system memory.** The 40 transformer blocks are copied to the card one at a time on a side
  stream while the previous block computes; as many blocks as fit stay on the card.
* **3-bit weights are decoded on the card** in one fused kernel just before their matrix product.
* **int8 math.** Each matrix product runs on the int8 tensor cores (weight per channel, activations per
  token): 16 ms instead of 44.7 ms for an 8192x5120x13824 product on this card.
* **SageAttention** (8-bit attention): 0.54 s instead of 1.19 s for one 480p self-attention.
* **The VAE's 3D convolutions run as 2D convolutions.** PyTorch 2.9 for Windows runs Conv3d without cuDNN
  (4.6 s and 9.4 GB for one layer); as a sum of 2D convolutions it takes 0.11 s and 2.6 GB.
* **Memory cap.** On Windows a full card borrows system memory instead of failing, and the job then crawls.
  The worker caps itself at the free memory, and when that runs out it repeats the step with fewer blocks
  on the card and smaller slices. Large frames are encoded and decoded in tiles.

## Engine environment

The worker runs in `webui/video-studio/env` (PyTorch 2.9.1 + CUDA 13, SageAttention 2.2, Triton). On this PC it is
a hard-linked copy of the Forge Neo environment (`tools/link_env.py`, no extra disk space). Without it the worker
runs on Forge's own Python, slower (no SageAttention; Forge's PyTorch has no FlashAttention on Windows).

## Files

```
models/VideoStudio/diffusion/      the two experts (.gguf)
models/VideoStudio/text_encoders/  umt5_xxl_fp8_e4m3fn_scaled.safetensors
models/VideoStudio/vae/            wan_2.1_vae.safetensors
models/VideoStudio/loras/          Wan 2.2 LoRAs (also read from models/Lora/wan)
models/VideoStudio/animate/        Wan 2.2 Animate 14B (.gguf), lightx2v I2V and relight LoRAs
models/VideoStudio/sam2.1-hiera-small/  SAM 2.1 (cuts the person out)
models/ControlNetPreprocessor/     CLIP-ViT-H-14 and DWPose (openpose/), shared with ControlNet
output/video-studio/<date>/        clips (.mp4) with .json settings and first/last frame pictures
models/VideoStudio/voices/         Chatterbox multilingual, Phonikud, Piper, reference voices (add your own .wav)
video-studio/voice-env/            the voices' Python (hard links of Simulation 360's Chatterbox env + Forge's GPU PyTorch)
video-studio/cache/                prompt embeddings and compiled kernels
video-studio/jobs/                 each job's settings, inputs and worker log
```

## Options

* **Quality**: 480p, 576p or 720p at the pictures' aspect ratio. Time grows faster than the pixel count.
* **Length**: 1 to 7.5 s at 16 fps (Wan 2.2 is trained on 81 frames = 5 s).
* **Smooth motion**: FILM in-between frames (Deforum's model): 16 -> 32 fps with Wan, 24 -> 48 with LTX and MiniMax-H3.
* **Enlarge**: every frame after interpolation, by RTX Video Super Resolution where the card and driver have it (12 ms a
  frame at 480p, against 500 ms with Real-ESRGAN, and it keeps the weave of cloth), else by Real-ESRGAN x2. It runs in
  a process of its own with Forge's Python (`engine/rtx_enlarge.py`).
* **LoRA**: two slots; a file named `...high...` / `...low...` goes to that expert only.
* **Advanced**: model, steps, shift, CFG (above 1 the negative prompt is used and each step costs double),
  sampler (euler / lcm), attention, int8 on/off, exact width and height.

Write prompts in English and describe the motion in order: what moves, how, and where the camera is.
Between two very different pictures, describe ONE continuous shot ("the camera tracks with him as the sand gives
way to a courtyard, no cuts") and spell out each action ("pushes his right arm into the sleeve, then the left");
give the story room: 7 s (113 frames) did a whole change of clothes where 5 s cut to the last frame.

## Engine API (for scripts)

```python
import json, subprocess
job = {
  "mode": "flf2v", "prompt": "...", "start_image": "a.png", "end_image": "b.png",
  "width": 480, "height": 832, "frames": 81, "fps": 16, "steps": 4, "shift": 5.0, "cfg": 1.0, "seed": 1,
  "text_encoder": ".../umt5_xxl_fp8_e4m3fn_scaled.safetensors", "vae": ".../wan_2.1_vae.safetensors",
  "experts": [{"path": ".../high.gguf", "until_sigma": 0.9, "label": "high noise"},
              {"path": ".../low.gguf", "label": "low noise"}],
  "cache_dir": "...", "output_dir": "...", "basename": "clip"}
json.dump(job, open("job.json", "w"))
subprocess.run([r"webui\video-studio\env\Scripts\python.exe", r"extensions\sd-forge-video-studio\videostudio\engine\worker.py", "job.json"])
```

Several pictures: `"parts": [{"start_image", "end_image", "prompt"}, ...]` (one per pair; `"seed"` + part index is
each part's noise); the parts are joined and finished as one video.

Replacing a character: `"mode": "replace"`, `"driving_video"`, `"character_image"`, `"person"` (0 = leftmost),
`"start"`, `"seconds"`, `"fps"`, `"mask_shape"` (`box` / `outline`), `"keep_sound"`, `"model"` (the Animate .gguf),
`"clip_vision"`, `"pose_detector"`, `"pose_model"`, `"sam_model"` (folder), and the lightx2v / relight files in
`"loras"`. The job folder gets `prepared.mp4` (the mask and the skeleton side by side) for checking.

Refining: add `"init_video": "take.mp4"`, `"init_every": 2` (when the take was made at 32 fps with FILM) and
`"denoise_start_step": 3` (light) or `2` (stronger).

The worker prints progress as `@@VS {json}` lines and ends with `{"stage": "done", "video": ...}` or
`{"stage": "error", ...}`. Creating the file named in `cancel_file` stops it after the current block.

## Credits

LTX: Lightricks LTX-2.3 / Distilled 1.1 (LTX community license), GGUF quantization
by Unsloth, ComfyUI native LTX nodes (GPL-3.0), and City96 ComfyUI-GGUF
(Apache-2.0). Sources and reference workflows:
https://huggingface.co/Lightricks/LTX-2.3,
https://huggingface.co/unsloth/LTX-2.3-GGUF,
https://docs.comfy.org/tutorials/video/ltx/ltx-2-3,
https://github.com/Lightricks/ComfyUI-LTXVideo,
https://github.com/city96/ComfyUI-GGUF.

Model code follows ComfyUI (`comfy/ldm/wan`) and Forge Neo, after Wan-Video/Wan2.1 (Apache-2.0). GGUF dequantisation
follows llama.cpp's formats via gguf-py. Weights: Wan-AI (Apache-2.0), lightx2v distillation, GGUF by Abiray.
Ingredients: Phantom (Phantom-video, Apache-2.0), the FusionX merge by vrgamedevgirl84, GGUF by QuantStack.
Replacement follows Wan-Video/Wan2.2 `wan/animate.py` and its preprocessing (Apache-2.0; the skeleton drawing is
copied from it) and ComfyUI's `model_animate.py` / `WanAnimateToVideo`; Animate GGUF by QuantStack, relight and
lightx2v LoRAs from Kijai's WanVideo_comfy; DWPose (Apache-2.0) as in Forge's ControlNet; SAM 2.1 (Meta, Apache-2.0)
through transformers. The sharper new place: SeedVR2 3B (ByteDance-Seed, Apache-2.0), Comfy-Org's int8 repack, through
ComfyUI's own SeedVR2 nodes. The place without the people: LaMa (advimman/lama, Apache-2.0), read through spandrel.

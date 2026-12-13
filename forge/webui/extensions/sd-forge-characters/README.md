# Characters

A character manager and a storyboard for Forge: describe a character in any language (or give a reference picture),
get a consistent **character sheet** drawn by FLUX 3 Klein or Ideogram 4.6 over a pose template, with the character
drawn again at full size in every pose you choose (a face close-up, ¾ and profile, the body from the front, the side
and the back, from above and from below), keep your characters in
**projects**, and send them anywhere: Video Studio's **Ingredients to Video** and **Image to Video**, **FIBO /
FLUX 3 native controls**, **img2img**, **Inpaint**. The **🎬 Storyboard** sub-tab plans a film or a series as folders
(episodes, scenes, shots) whose pictures and words go out in one press, and whose results come back into the shot.

## 🎭 Characters

The tab has one place that shows things: the **main view** on the right. The sheets you just drew show there, and so
does the character you click in **My characters** under it.

1. **Drawn by**: **FLUX 3 Klein** or **Ideogram 4.6**, whatever checkpoint is selected at the top of the page (only
   the installed ones can be chosen; the choice is remembered). Klein follows the template's skeletons closely and
   keeps a real person's face from photos; Ideogram turns every head to its own angle and draws clean, even sheets.
2. In **The character** (left), write who you want - Hebrew, English, any language: *"סבא חביב בן 70 עם זקן לבן
   ארוך, משקפיים עגולים, כובע קסקט חום, סוודר ירוק סרוג"*. Press **✨ Create the character sheet**. The prompt writer
   (the 🌐 of the hebrew-translator extension) first turns the words into the character - a JSON with `name`,
   `summary`, `appearance`, `style` and `avoid` - and leaves it in the box, where you can change it.
3. Optional: a **Reference picture** - the character is made from it (with or without words).
4. **Pose template**: the layout of the sheet. The built-in one is an OpenPose sheet (front, side and back with arms
   out, three rows of heads turning, a big close-up). **Make this template the default** keeps your own.
5. **Sheets to draw**: 1-4 versions with consecutive seeds. **HD views of every sheet**: *Off*, *Drawn views* (the
   default: every view chosen in **Views to draw** drawn on its own at full size by the model chosen above, from a pose
   template with a single skeleton, the sheet showing the model the character; Ideogram 4.6 about a minute a view in
   one job, FLUX 3 Klein about 1:45 a view), *HD* (the sheet twice
   as large and every view cut out and enlarged by RTX Video Super Resolution, R-ESRGAN 4x+ without an RTX card, about
   a minute a sheet) or *HD + new detail* (FLUX 3 Klein then draws each view again over its enlarged self at a low
   strength, for real detail in the face and the clothes, about seven minutes a sheet). While it works the frog spins over the main view with the share done and the time
   left; **⏹ Stop** ends it after the current step (the sheets already drawn stay). The sheets show in the main view;
   click the one to keep, name it, choose or type a **Project** and press **💾 Save to my characters** (its HD views
   are saved with it).
6. **The views**: ◀ ▶ on the picture, the arrow keys, a swipe or the strip under it go from the whole sheet to each
   view; **⤢ Full size** opens it large (◀ ▶ there too), **⬇ Download** saves it. Dragging or sending sends the view
   shown. Any sheet gets drawn views with **🎨 Draw the views** (the model and the views chosen on the left), a
   sheet without views gets HD views with **🔍 Make HD views**, and HD views get **✨ Add new detail** later.
7. **My characters** (under the main view): all projects or one, search. Click one to see it in the main view: rename
   it, move it to another project, **✏️ Draw new versions** (it goes back into the create column) or **🗑 Delete**
   (it moves to `output/characters/_trash`, nothing is erased).
8. **Send to** (under the main view), for the sheet shown: **🎬 Ingredients to Video**, **🖼 Image to Video**,
   **🔁 Replace a character**, **🧩 FIBO / FLUX 3 native**, **🖌 img2img**, **🩹 Inpaint**, or **🗂 Add to a shot…**
   of the storyboard. For a video, write what it does (any language, optional): it is written as a Wan (or LTX)
   prompt that names the character as "the ... from picture 1"; without words a plain prompt is made of the
   character. **🔁 Replace a character** sends the whole-body front view as the picture, the character's description
   as the prompt, and its front, side and back views with it (the drawn views, or the HD views cut from the sheet):
   Video Studio gives each part of the video the view that matches the way the person faces.
9. Drag: a character (its tile or the big sheet) can be dragged onto any picture box of Forge, or onto a shot.
10. **🧊 A 3D model of the chosen character** (left, under Create): Simulation 360's Hunyuan3D-2 builds a textured
   model of the sheet's front view (about 3 minutes); **🌍** stands it in Simulation 360.

## 🎬 Storyboard

A **project** is made of folders inside folders, named as you like: a film is usually scenes with shots in them, a
series episodes → scenes → shots (**+ New project** offers both, or an empty one). Any folder can hold folders and
also its own work; a "shot" is simply a folder you work in.

- **The tree** (left): click to open a folder, ▸ to unfold, drag a folder onto another to move it there. The dot is
  its state: grey an idea, blue it has pictures, amber sent, green it has a result.
- **The board**: a folder's folders show as storyboard cards (the chosen result, else a picture), numbered; drag a
  card onto another to change the order. **+ Shot / + Scene / + Episode / + Folder**, rename, duplicate, delete
  (to `output/storyboard/_trash`).
- **A shot**:
  - **What happens here**, in any language: *"התנין הרופא והכלב הבלש מתווכחים במסעדה"*.
  - **Camera** chips (wide, close-up, over the shoulder, push-in, orbit ...): they go into the written prompt.
  - **Pictures**, in the order they are sent (picture 1, 2, 3...): click a character under them (the project's cast)
    or drag one in, **+ Picture** for a file, or drop pictures from the Recent strip, a result or a folder (a location
    you made earlier, a prop). Each has a label ("Crocodile Doctor", "Restaurant") the prompt uses; drag to reorder.
  - **🌐 Write it for** + a place: the writer gets your words, who each picture is (a character's look from its
    record) and the camera, and writes the prompt for that place (Wan or LTX Ingredients, Image to Video, the
    checkpoint of txt2img / img2img). You can change it.
  - **Send**: the pictures go into that place's slots in order (its old pictures are cleared first), the prompt into
    its prompt (written first if the box is empty), and the tab opens. Choose the model there and press Generate.
  - A bar then follows the work (**Working on: project › scene › shot**): every new result made there is copied into
    the shot (Video Studio's copy with sound replaces its silent clip); **⤓ Keep the one shown** keeps one by hand,
    **↩ Back to the board** returns.
  - **Results**: ★ chooses the shot's take for the timeline, 🎞 sends one to Forge Studio's timeline, ⤵ (a video)
    puts its last frame into the next shot as picture 1 (a new shot is made when there is none), ✕ removes.
- **🎞 Chosen results to the editor timeline, in order**: the chosen take of every shot under the folder, in the
  board's order, goes to Forge Studio's timeline.

**📸 More pictures of the character** (under the reference): one picture gives a likeness; several give the person.
Add a few pictures, or give a folder (a LoRA's training pictures, the frames of a video), and the best are picked by
the face (`forgecharacters/refs.py`, insightface buffalo_l on the card for a few seconds): the folder's own person
only (ArcFace), large and sharp, **a calm mouth** (106 landmarks: a closed mouth measures 0.25-0.3 height over
width, a shout 0.85 - a shout among the references made the sheet shout), spread over the ways the head turns, never
two frames of one moment. FLUX 3 gets the pose template, the best whole picture (clothes, build) and head-and-
shoulders crops of the others (1-4 in all), with a prompt naming which picture is which. A folder of 296 frames is
looked through in about a minute. The pictures are kept with the saved character (`reference-2.png` ...).
Several folders can be given, one per line (or split by `;`): for example a LoRA's frontal training frames plus a
small folder of calm side views, so the turned heads of the sheet keep the face too.

**Sheet prompt (advanced)**: the text around the character, with `{appearance}`, `{style}`, `{avoid}` and
`{reference}` filled in. It is the JSON form that worked on Shai's sheets (2026-11-09); change it and save it if you
like.

## How it works

- The sheet with **FLUX 3 Klein** (`forgecharacters/engines.py`): Klein's engine draws with the template (and the
  pictures of the character) as its references, each at its own shape; the sheet has the template's shape at about
  1024². When FLUX 3 is the selected checkpoint its loaded engine is used; otherwise Klein's own engine is loaded for
  the job and let go after it (Video Studio's way), so the selected checkpoint stays. About 60-70 s a sheet on an
  RTX 3070 Laptop (16 steps).
- The sheet with **Ideogram 4.6** (sd-forge-ideogram46, its own worker process): on the built-in template the
  caption places every view in its box (`templates/pose-sheet.json`) with its pose, which turned the heads better
  than handing Ideogram the pose sheet as a picture; on a template of your own the template is image 1 and an edit
  caption turns its skeletons into the character (pictures of the character are images 2-5). All the sheets of one
  press are one worker job (the model loads once, about 80 s, then about 40 s a sheet).
- The drawn views (`parts.draw_views`, templates made by `tools/make_view_templates.py` from a 3D skeleton in
  OpenPose's colors, `templates/views.json`): FLUX 3 Klein draws each one from the sheet's matching figure (front,
  side or back, cut out and enlarged: from the whole sheet it copied a second figure into the low angle), a close-up
  of the sheet's face, up to two photos of the person and the view's skeleton last, at the template's size (16 steps).
  The two angle views hang the arms by the sides, since held-out arms made Klein draw the angle as a second figure.
  Ideogram 4.6 has no skeleton input: each view is a caption of its own (the pose in words, one figure in a box of the
  view's shape) with the whole sheet as image 1 and its face as image 2, and all the views are one worker job
  (`items`: a prompt and size per picture, the model loaded once).
- The HD views (`forgecharacters/parts.py`): the view boxes come from `templates/pose-sheet.json` for the built-in
  template, from a `<template>.json` next to a template of your own, or else each skeleton is found as a blob of its
  own. Each view is cut a little wider than its box and enlarged to 1536 px on its long side by NVIDIA RTX Video Super
  Resolution (R-ESRGAN 4x+ on a computer without an RTX card), one pass of the model and Lanczos for the rest;
  *new detail* is Klein img2img over it (about 1 MP, strength 0.35, 6 steps, the character's appearance and style
  plus the view's pose), pasted back into the large sheet with a soft edge.
- Why the video keeps the character: Phantom (Video Studio's other Ingredients way) kept the clothes of a stylized
  3D character but drew a different, real person. Klein drawing the first frame from the whole sheet keeps the face,
  the clothes and the style, and Wan's Image to Video keeps what the first frame shows.
- The 3D model (`forgecharacters/model3d.py`) uses Simulation 360's own pieces: Video Studio's sheet reader for
  the front view, `sim360.objects.cut_out`, and `sim360.solid.make` (its Hunyuan3D, started when needed, with
  Forge's models off the card, under Forge's queue). Hunyuan3D needs ~16 GB of free memory and FLUX 3 Klein holds
  ~10 GB after drawing sheets: when Simulation 360's memory check refuses, FLUX 3 is released **on Forge's main
  thread** and the check is made again (released from another thread its memory stayed committed to the process:
  12.6 GB before and after; on the main thread 12.6 -> 2.5 GB). FLUX 3 loads again by itself at the next sheet.
  The kept object is written straight into `simulation-360/_library/<id>/` (picture, model, `object.json` with a
  two-legged body) and its id is remembered in `character.json` (`sim360_kept`), so a second 🌍 does not copy again.
- The writer is asked over Forge's own route `POST /translator/write` with the fields `ch_character` (target
  `character`) and `ch_video` (target `wan_ingredients`); it shares the card with Forge (it leaves the card when a
  render starts).

## Files

```
output/characters/<project>/<name>/character.json   the character, the idea, the sheet prompt, the seed
                                   sheet.png        the sheet
                                   template.png     the template it was drawn on
                                   reference.png    the reference picture, when one was used
                                   reference-2.png …  more pictures of the character, when several were used
                                   views/           the views: views.json, sheet-hd.png, 01-front.png … (or
                                                    01-face.png … for drawn views)
                                   model.glb        the 3D model, when one was made
                                   model-picture.png  the cut-out front view it was made of
output/characters/_templates/   templates made default
output/characters/_trash/       deleted characters
output/characters/_work/        the last sheets drawn and not saved, with their <sheet>.views/ (replaced at every
                                Create)

output/storyboard/<project>/node.json                 the project
output/storyboard/<project>/<folder>/.../node.json    a folder: kind, what happens, camera, prompt, order of its
                                                      folders, labels and order of its pictures, the chosen result
                                   .../assets/        its pictures (copies)
                                   .../results/       what was made from it (copies)
output/storyboard/_trash/                             deleted folders and files
```

The copies in `assets/` and `results/` carry a `.no-library` marker, so Forge Studio's library (the Recent strip)
does not list them a second time.

## API

The tab's work is plain Python and HTTP, usable from scripts.

Write a character from words (Python):

```python
import json, urllib.request
req = urllib.request.Request("http://127.0.0.1:7860/translator/write",
                             json.dumps({"text": "סבא עם זקן לבן וכובע קסקט", "field": "ch_character"}).encode(),
                             {"Content-Type": "application/json"})
character = json.loads(json.load(urllib.request.urlopen(req))["prompt"])
```

The same with curl and JavaScript:

```bash
curl -s -X POST http://127.0.0.1:7860/translator/write -H "Content-Type: application/json" -d "{\"text\": \"a pirate cat\", \"field\": \"ch_character\"}"
```

```javascript
const r = await fetch("/translator/write", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({text: "a pirate cat", field: "ch_character"})});
const character = JSON.parse((await r.json()).prompt);
```

Draw a sheet with the API (FLUX 3 Klein selected; Forge started with `--api`): the sheet prompt from
`forgecharacters.sheet.compose(character)`, the template as the init picture, strength 1:

```python
payload = {"init_images": [template_base64], "denoising_strength": 1.0, "prompt": sheet_prompt,
           "width": 1024, "height": 1024, "steps": 16, "cfg_scale": 1, "sampler_name": "Euler", "seed": 11}
# POST http://127.0.0.1:7860/sdapi/v1/img2img
```

The library is `forgecharacters.library` (`save`, `characters`, `load`, `update`, `trash`) over plain folders.

### The library and the storyboard (`/characters/api/`)

| Route | What it does |
|---|---|
| `GET library?project=&q=` | saved characters (`id`, `name`, `project`, `sheet` URL, `appearance`, `style` ...) and all project names |
| `POST save`, `rename`, `trash` | save a drawn sheet, rename / move a character, move it to `_trash` |
| `POST write_video {id, idea, ltx}` | a video prompt for one character (Ingredients: its sheet is picture 1) |
| `GET board/projects`, `POST board/project {name, template}` | storyboard projects; a new one (`film`, `series`, `empty`) |
| `GET board/tree?project=` | the project as nested folders (kind, what happens, state, thumbnail, counts) |
| `GET board/node?project=&path=` | one folder: what happens, camera, prompt, pictures, results |
| `POST board/folder`, `rename`, `move`, `reorder`, `duplicate`, `trash` | change the tree |
| `POST board/add` (form: `project`, `path`, `role`=`assets`/`results`, `character` or `url` or `file`, `label`) | add a picture or a result |
| `POST board/update {project, path, note, camera, prompt}` | what happens, the camera chips, the prompt |
| `POST board/write {project, path, target, idea, video_mode}` | the prompt written for `ingredients`, `i2v`, `native`, `img2img`, `inpaint` |
| `GET board/timeline?project=&path=` | the chosen result of every folder under `path`, in order (files) |

```bash
curl -s -X POST http://127.0.0.1:7860/characters/api/board/project -H "Content-Type: application/json" -d "{\"name\": \"Croc and Dog\", \"template\": \"film\"}"
curl -s -X POST http://127.0.0.1:7860/characters/api/board/add -F project="Croc and Dog" -F path="Scene 1/Shot 1" -F character="Examples/Crocodile Doctor"
curl -s -X POST http://127.0.0.1:7860/characters/api/board/write -H "Content-Type: application/json" -d "{\"project\": \"Croc and Dog\", \"path\": \"Scene 1/Shot 1\", \"target\": \"ingredients\", \"idea\": \"the crocodile doctor checks the dog's paw\"}"
```

```python
import json, urllib.request
def post(route, body):
    req = urllib.request.Request("http://127.0.0.1:7860/characters/api/" + route, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))
post("board/project", {"name": "Croc and Dog", "template": "series"})
print(post("board/write", {"project": "Croc and Dog", "path": "Episode 1/Scene 1/Shot 1", "target": "ingredients",
                           "idea": "התנין הרופא והכלב הבלש מתווכחים במסעדה"})["prompt"])
```

```javascript
const tree = await (await fetch("/characters/api/board/tree?project=" + encodeURIComponent("Croc and Dog"))).json();
```

## Tests

```
webui\venv\Scripts\python.exe -m unittest discover -s extensions\sd-forge-characters\tests
webui\venv\Scripts\python.exe extensions\hebrew-translator\tests\test_prompt_writer.py
```

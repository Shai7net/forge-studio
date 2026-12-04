# Dialogue

A tab for the talking shots of a scene. Each **row** is a face (a picture or a video) and how it speaks; the rows
are made one by one or all together, and joined into one clip of the scene.

## How to use

1. **+ New dialogue** (or 👄 from another tab: the picture or video shown there becomes the face of the next row).
2. In each row:
   - **The face**: drop a picture or a video on the box (from a folder, from the **Recent** strip at the top of the
     tab, from a result), click it to choose a file, or **🎭 My characters**. A video can be cut (✂ from - to).
   - **How it speaks**:
     - **📝 Words**: what the character says, in any language; a voice (Chatterbox: Hebrew man/woman, or a copy of a
       voice from a 5-15 s sample, or Piper), the language and the emotion.
     - **🎤 My recording**: a sound file, or ● Record from the microphone. It is shown as a waveform: ▶ plays the
       part that is kept, the **green circle** is where it starts and the **blue circle** where it ends (drag them;
       the ✂ fields under it follow, or type there), the white line is where it plays (click the wave to move it).
     - **🎭 My face acting**: a video of your face saying the line (a file, or ● Camera); LivePortrait copies the
       acting onto the character, with the video's sound. *What moves*: the expression (default), the lips only, or
       the expression and the head (large head turns can leave a seam on a still picture).
   - **🕑 Speech starts at**: where the words fall inside the face's video - drag the orange block on the bar or type
     the second. The whole video plays; the mouth stays closed before and after the words.
   - **Lips**: *Auto (by the face)* picks the engine; or choose one. **More**: the face type (human / animal or
     creature), face polish, duplicate the row (same face and voice), remove it.
   - **▶ Generate** makes that row; every make is a new **take** in the preview on the side (★ = the one used in the
     scene, ✕ removes it).
   - **👥 Multi-dialogue** (under the row, once it has a face): one shot with several people, each saying their own
     parts. The click finds the people of the video (or picture) and frames each in a colour - yellow, red, green,
     blue... (left to right) - on the row's picture and in the preview. Then:
     - add the parts: **📂 Add a recording** (or drop one), **● Record**, or **📝 Add words** (written, made into a
       voice: a woman found in the shot gets a woman's voice, a man a man's, unless you choose another), or
       **🎭 Add face acting** / **● Camera** (a video of your face saying the part: LivePortrait puts its expression
       and lips on that person, and its sound is the part; *What moves* as in a single row; start its ✂ cut where the
       face rests with the mouth closed, since the acting is copied relative to that first moment). A long
       recording of the whole conversation can be cut into its turns: put the white line where a turn ends and
       **✂ Split at the line**.
     - give each part its person: pick the person's circle, then click the parts they say (they take the colour).
       A new part goes to the next person in turn.
     - place them: drag a part along the shot's timeline, drag its ends to cut it (or type the numbers in the part's
       box below).
     - **▶** plays the parts **with the shot**: the preview's **👥 The shot** view plays the video in step with them,
       the people framed in their colours, the one speaking lit up - so it is seen before anything is made that each
       part falls where that mouth should move.
     - **▶ Generate**: each person's lips are drawn on their own face only (see below); the shot's own sound stays
       under the words, quieter (🔈 to leave it out).
3. **Generate all** makes every row in turn and then joins their chosen takes into **one clip of the scene** (each
   scaled into the first one's frame, 25 fps). While it works the window shows the frog with the share done, the
   time left and the row being made; at the end the window's **🎬 The scene** view plays the one video of the whole
   scene (⤓ to download it). **Row N** next to it shows a row and its takes. **🎞 Join the scene** joins again after a change; **→ Editor timeline**
   sends the scene to Forge Studio's timeline. The green Timeline bar under the Recent strip works as on every tab.

## The lip machine

One engine per row, never a mix (measured on the same line, 2026-11-30, RTX 3070 Laptop 8 GB):

| The row | Engine | Why |
|---|---|---|
| words or a recording, human face | FaceFusion **EdTalk** + GFPGAN 60 % | sharpest mouth, skin and beard kept; 41 s for 5 s (MuseTalk smeared the lower face, 71 s) |
| words or a recording, animal / cartoon | FaceFusion **Wav2Lip**, no face enhancer | GFPGAN took a dog's nose for a human one; EdTalk hardly moved it; MuseTalk pasted a human mouth |
| my face acting | **LivePortrait** (expression) | the acting and its sound; ~20 s for 4 s at 3.2 GB of video memory |

A character from **My characters** is marked human or creature by its description (dog, crocodile, robot ...).
LivePortrait pairs the two videos frame by frame: both go in at the **lower frame rate of the two** and the result is
timed back to it, so a 30 fps face video on a 24 fps character video does not run ahead of its words.

Each engine runs in its own Python, one row at a time, under Forge's queue with Forge's models off the card:
FaceFusion (`<root>/facefusion`, its venv), Video Studio's voice environment and MuseTalk, LivePortrait (the
`sd-webui-live-portrait` extension). PersonaLive was tried for the acting and left out: 23 minutes for 4 seconds on
an 8 GB card (it asks for 12 GB), and its license says academic research only.

### 👥 Multi-dialogue: who speaks where

- **Finding the people** (`dialogue/faces.py`): about 6 looks a second at the shot; insightface's buffalo_l (SCRFD
  finds the faces, ArcFace tells them apart, the models Forge keeps in `models/insightface`) on the card for the few
  seconds it takes (5.5 s for a 7 s 1696x960 shot; 24 s on the CPU), then the card is let go. A face joins the person
  it looks most like (and was near a moment ago); a track that broke apart is joined again; faces seen seldom or much
  smaller than the shot's main people (the crowd behind them) are left out. Each person's face is kept as a picture
  for its circle, and whether it is a man or a woman picks the default voice of their words.
- **Making it** (`dialogue/multi.py`): a person's parts that follow each other closely are one run. For each run a
  square that follows that face through the shot is cut out (enlarged to 512, so a face in a wide shot is big enough),
  the row's lip engine draws the mouth on that one face, and the result goes back into the shot **only over that face**
  (a soft oval, faded in and out at the ends of the run) - the other people, the room and every other moment stay as
  they were. Measured: two people, 3.3 s + 3.5 s of speech on a 7 s 1696x960 shot, EdTalk + GFPGAN, about 2 minutes.
  A face-acting part is a run of its own: its face video (first frame held before it, last after) drives the square
  with LivePortrait (one face-acting part of 2.6 s: 42 s).
- LivePortrait pairs the two videos **frame by frame**, so the character's video is brought to the face video's rate
  (the lower of the two, at most 30) before it goes in - in single rows too. A 32 fps Wan shot left at 32 against a
  30 fps face video drifted 6 frames in 3 s: a doubled face on a moving shot, the acting 7 % ahead of its sound.

## Files

```
output/dialogue/<name>/dialogue.json   the rows in order (face, how it speaks, voice, cuts, speech start, engine ...)
                      /files/          what you gave (faces, recordings, face videos, voice samples)
                      /takes/          what was made, one video per take with its sound
                      /scene/scene.mp4 the chosen takes joined
                      /faces/          👥 the people found in a row's shot (<row>-<time>.json, their face pictures)
output/dialogue/_trash/                deleted dialogues and takes (moved, never erased)
```

## API (`/dialogue/api/`)

| Route | What it does |
|---|---|
| `GET available` | which engines and voices are installed |
| `GET projects`, `POST project {name}`, `project/rename`, `project/trash` | dialogues |
| `GET project?name=` | the rows with their files, takes, lengths and job state |
| `POST line/add {project, after, copy}`, `line/update {project, id, fields}`, `line/remove`, `line/reorder` | rows |
| `POST line/file` (form: `project`, `id`, `field` = face/audio/acting/sample, `file` or `url` or `character`) | a file for a row |
| `POST faces {project, id}` | 👥 find the people of the row's shot; the row becomes a multi-dialogue |
| `POST line/file` with `field` = part / part_acting | 👥 a recording / a face video that acts it, as a new part (the next person in turn, after the last part) |
| `POST line/update {..., fields: {parts: [...]}}` | 👥 the parts: `{id, person: p1/p2..., kind: audio/text/acting, file, in, out, start, text, voice, language, emotion, region}` |
| `POST part/voice {project, id, part}` | 👥 make a words part's voice now (so it lies on the timeline at its real length) |
| `POST make {project, ids, join}` / `POST cancel {project}` / `GET status?project=` | make rows (join = then the scene) |
| `POST send {url or character, project}` | 👄: the face of the next row |
| `POST scene {project}` | join the chosen takes |

```bash
curl -s -X POST http://127.0.0.1:7860/dialogue/api/project -H "Content-Type: application/json" -d "{\"name\": \"Scene 1\"}"
curl -s -X POST http://127.0.0.1:7860/dialogue/api/make -H "Content-Type: application/json" -d "{\"project\": \"Scene 1\", \"ids\": [\"<row id>\"], \"join\": true}"
```

```python
import json, urllib.request
def post(route, body):
    req = urllib.request.Request("http://127.0.0.1:7860/dialogue/api/" + route, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))
rows = json.load(urllib.request.urlopen("http://127.0.0.1:7860/dialogue/api/project?name=Scene%201"))["lines"]
post("line/update", {"project": "Scene 1", "id": rows[0]["id"], "fields": {"mode": "text", "text": "שלום!", "speech_start": 1.0}})
post("make", {"project": "Scene 1", "ids": [r["id"] for r in rows], "join": True})
```

```javascript
await fetch("/dialogue/api/send", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({url: "/file=outputs/txt2img-images/2026-11-30/00001-1234.png"})});
```

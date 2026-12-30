"""Replace video with MiniMax-H3: what is asked of the model for a character, a place or an object, and the two jobs
behind each (the preparation in the Wan environment: SAM 2.1, DWPose, RVM; then the drawing in MiniMax's own).

No Gradio and no Forge here: the tab (ui.py) calls these, and the tests do."""
import os

from . import h3, models

ENGINE_H3 = "MiniMax-H3: fast, the closest likeness"
ENGINE_WAN = "Wan 2.2"
ENGINES = (ENGINE_H3, ENGINE_WAN)
# shown beside the choice, and above the download button (the license, "Excluded Territories" and use 4)
LICENSE = ("MiniMax-H3's [license](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE) does not cover the EU, the "
           "UK, South Korea and the USA, neither for using it nor for showing what it makes. Wan 2.2 has no such limit, but it "
           "cannot change an object.")
# the area drawn; the finished video is enlarged after. Measured on an RTX 3070 Laptop, 8 GB (2026-12-12).
QUALITY = {"480p: sharp": 480 * 864, "350p: quick draft": 352 * 640}
SPEED = {"4 steps: fast": 4, "8 steps: finer detail": 8}
PEOPLE = {"The filmed people, in the new place's light": "lit", "The filmed people, exactly as filmed": "film",
          "Drawn again with the place (faces may change)": "drawn"}
ACTIONS = {"Replace it with something else": "replace", "Add something new there": "add", "Remove it": "remove"}
TAKE = {"Automatic": "auto", "1": "1", "2": "2", "3": "3", "Only what I painted": "paint"}
SHARED = ("sam2", "sam2_config", "sam2_pre", "sam2_proc", "sam2_video", "dw_det", "dw_pose")  # the preparation's
FPS = 24


SHARPEN = ("seedvr2_model", "seedvr2_vae")   # SeedVR2: the new place drawn again at the finished size (optional)


def lama_file():
    """LaMa's file: ours, or the one the Cleaner extension already has. None: the place is cleaned in the simpler way."""
    own = models.file_path("big_lama")
    cleaner = os.path.join(models.WEBUI_DIR, "extensions", "sd-webui-cleaner", "models", "big-lama.safetensors")
    size = models.FILES["big_lama"]["size"]
    if models.present("big_lama"):
        return own
    return cleaner if os.path.isfile(cleaner) and os.path.getsize(cleaner) == size else None


def finish_missing():
    """What a new place's finish could use and is not here: SeedVR2's files and LaMa's. All optional."""
    return [k for k in SHARPEN if not models.present(k)] + ([] if lama_file() else ["big_lama"])


def sharpen_files():
    """SeedVR2's files for the job (engine/seedvr2.py), or None while any is missing: the place is then enlarged with
    the Enlarge choice, as before."""
    if any(not models.present(k) for k in SHARPEN):
        return None
    return dict(model=models.file_path("seedvr2_model"), vae=models.file_path("seedvr2_vae"))


def files(kind):
    """The MiniMax files a replacement needs: the reference model, its turbo LoRA, and the LoRA for characters."""
    return ["h3_ref_model", "h3_text", "h3_vae", "h3_projection", "h3_fusion"] + (["h3_swap"] if kind == "swap" else [])


def missing(kind):
    return [k for k in list(files(kind)) + list(SHARED) if not models.present(k)]


# ---------------------------------------------------------------------- the words

def who(index, count):
    """How the model is told which person: numbered from the left, as the tab shows them."""
    if count <= 1:
        return "the person"
    if count == 2:
        return f"the person on the {('left', 'right')[min(index, 1)]}"
    if count == 3:
        return ("the person on the left", "the person in the middle", "the person on the right")[min(index, 2)]
    order = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
    return f"the {order[min(index, 7)]} person from the left"


def swap_prompt(swaps, count):
    """`swaps`: [{"person": index from the left, "pictures": n, "views": ["side", "back"], "words": ""}], the pictures
    of all of them in a row as <Picture 1>, <Picture 2>, ... The model keeps what it is not told to change: without
    the outfit in words a dog detective kept the suit of the man he replaced, and told to keep the 'fur' he lost his
    trousers (2026-12-12)."""
    lines, at = [], 1
    for swap in swaps:
        them, pic = who(swap["person"], count), f"<Picture {at}>"
        line = (f"{them[0].upper() + them[1:]} in <Video 1> is replaced by the character in {pic}, exactly as drawn in "
                f"{pic}: the same head and face, the same hair or headwear, the same clothes and colours from the "
                f"collar down to the shoes. The character does everything that person does, at the same moment: the "
                f"same steps and gestures, and the head turns and looks to the same side when theirs does.")
        views = list(swap.get("views") or [])
        if views:
            shown = " and ".join(f"<Picture {at + 1 + i}> from the {v}" for i, v in enumerate(views))
            line += f" The same character is shown in {shown}."
        words = (swap.get("words") or "").strip()
        if words:
            line += f" The character in {pic}: {words.rstrip('.')}."
        lines.append(line)
        at += 1 + len(views)
    if len(swaps) > 1:
        # drawn together, the man replaced on the left turned up on the right instead of the woman there, until the
        # second character appeared halfway through the shot (2026-12-12)
        lines.insert(0, f"{('Two', 'Three', 'Four')[min(len(swaps), 4) - 2]} people in <Video 1> are replaced, each by "
                        "a different character, from the first frame to the last.")
        lines.append("None of the people who were replaced is seen anywhere in the video, not even in the first frame.")
    return " ".join(lines) + " Everyone and everything else in <Video 1> stays the same: the place, the light, the camera."


def place_prompt(words, far="", picture=False):
    words = (words or "").strip().rstrip(".")
    if picture:
        text = ("The place in <Video 1> is replaced by the place in <Picture 1>, exactly as in <Picture 1>: the same ground "
                "under the people's feet, the same things on both sides and behind them, the same sky, the same time of day "
                "and the same light. Nothing of the old place in <Video 1> is left.")
        text += f" The new place: {words}." if words else ""
    else:
        text = "Replace the place in <Video 1> with a new one" + (f": {words}." if words else ".")
    if (far or "").strip():
        text += f" In the distance: {far.strip().rstrip('.')}."
    return text + (" The light of the new place falls on the people. Keep the people from <Video 1> exactly as they are: "
                   "the same faces, hair, clothes, movement and timing. The camera moves the same way as in <Video 1>.")


def object_prompt(action, words, picture=False, old=""):
    """`words`: the new object, or the one to remove; `old`: what is there now (helps the model, and is optional)."""
    words, old = ((x or "").strip().rstrip(".") for x in (words, old))
    old = old or (words if action == "remove" else "") or "the marked object"
    rest = " Everyone and everything else in <Video 1> stays the same: the people, the place, the light, the camera."
    if action == "remove":
        return (f"<Video 1> without {old}: the soft blurred patch in it becomes sharp "
                f"and natural, only the surroundings that continue behind it, with no object there." + rest)
    new = words or "the object in <Picture 1>"
    like = ", exactly the object in <Picture 1>: the same shape, colours and material" if picture and words else ""
    if action == "add":
        return (f"<Video 1> with one thing added: {new}{like}. It is really there in the scene: the right size, lit by the "
                f"same light, with its own shadow or reflection, and it stays with the place or person it is on." + rest)
    return (f"{old[0].upper() + old[1:]} in <Video 1> is replaced by {new}{like}. It has the same place, size and movement, "
            f"is held or touched the same way, and is lit by the same light." + rest)


# ---------------------------------------------------------------------- the jobs

def prepare_job(kind, video, width, height, start, seconds, folder, **extra):
    return dict(mode="prepare", edit=kind, driving_video=video, width=int(width), height=int(height), fps=FPS,
                start=float(start), seconds=float(seconds), prepared_out=os.path.join(folder, "shot.npz"),
                output_dir=folder, attention="auto", pose_detector=models.file_path("dw_det"),
                pose_model=models.file_path("dw_pose"), sam_model=os.path.dirname(models.file_path("sam2")), **extra)


def edit_job(kind, prepared, prompt, pictures, steps, seed, loras=(), **extra):
    """`loras`: the user's own MiniMax LoRAs, after the ones that make this fast (Turbo Fusion) and exact (swap)."""
    comfy, custom = h3.runtime_paths()
    own = [dict(path=h3.path("h3_fusion"), strength=1.0)]
    if kind == "swap":
        own.append(dict(path=h3.path("h3_swap"), strength=1.0))
    return dict(backend="h3", mode="replace" if kind == "swap" else "environment" if kind == "place" else "object",
                h3_edit=kind, prepared=prepared, prompt=prompt, reference_images=list(pictures), fps=FPS,
                steps=int(steps), cfg=1.0, shift=12.0, audio_shift=3.0, sampler="euler", scheduler="simple",
                attention="comfy kitchen attention", spectrum=False, h3_family="ref2va", watch_scale=0.5,
                mask_pixels=24 if kind == "object" else 64,  # around a thing: only its edge, not the face beside it
                h3_loras=own + [dict(path=l["path"], strength=float(l["strength"])) for l in loras], loras=[],
                model=h3.path("h3_ref_model"), text_encoder=h3.path("h3_text"), vae=h3.path("h3_vae"),
                projection=h3.path("h3_projection"), comfy_runtime=str(comfy), h3_custom_runtime=str(custom),
                workflow_revision=h3.WORKFLOW_REVISION, model_label="MiniMax-H3 Ref2VA, Turbo Fusion",
                seed=int(seed), **extra)

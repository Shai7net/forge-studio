"""The character sheet: the prompt around a character, and FLUX 3 Klein drawing it over the pose template.

The way that worked for Shai (2026-11-09): FLUX 3 Klein img2img at strength 1, "edit with reference", with an
OpenPose sheet (front / side / back, rows of heads, a close-up) as the reference and a JSON prompt naming the
character and asking for every view of it. Klein keeps the layout and draws one consistent character in it.
"""

import json
import os
import re

from . import BUILTIN_TEMPLATE, SETTINGS_FILE

# The prompt around the character. {appearance}, {style}, {avoid} and {reference} are filled in (JSON-escaped);
# the user can change the rest in the tab (Sheet prompt).
DEFAULT_TEXT = """{
 "prompt": "A professional character reference sheet featuring {appearance} {style}. {reference}Multiple consistent views following the exact uploaded OpenPose reference: front, side, back, facial rotations and full-body poses. Identical face, outfit, proportions and accessories in every view. Clean light gray studio background, soft professional lighting.",
 "style": "{style}",
 "reference": "Strictly follow the uploaded pose sheet layout and skeleton positions",
 "consistency": "Same character identity, facial structure, clothing and proportions across every angle",
 "negative_prompt": "{avoid}"
}"""

REFERENCE_LINE = ("The layout and every pose come only from the first reference picture, the pose sheet: each skeleton "
                  "in it becomes this character, the full-body views, every small head in the rows of heads and the "
                  "large close-up. The character's look comes from the second reference picture: the same face, hair, "
                  "skin tone, build, clothes and accessories. ")
# several pictures of the character (2026-12-04): the second is the whole person, the rest are closer views of the face
REFERENCES_LINE = ("The layout and every pose come only from the first reference picture, the pose sheet: each skeleton "
                   "in it becomes this character, the full-body views, every small head in the rows of heads and the "
                   "large close-up. Reference pictures 2 to {n} are photographs of this one person: picture 2 shows the "
                   "whole person (build, clothes and accessories), pictures 3 to {n} show the same face closer. Keep "
                   "exactly that face in every view: the same bone structure, eyes, nose, mouth, wrinkles, beard, "
                   "hairline and skin, the same age. ")
# with "keep the head turns" (the default): measured on his LoRA folder (ArcFace likeness to his own frames, 0.92 for
# his frames themselves; seed 424242): one picture 0.60 on front faces / 0.80 best, with 2 turned heads; four pictures
# and no turn line 0.70 / 0.89 but the rows of heads all turned to the front (his folder has hardly a calm side view);
# four pictures with this line 0.62 / 0.88 and the template's turns back (5). A stronger line ("never a pose... from
# behind") turned the close-up round to his back and fell to 0.58 / 0.70.
TURNS_LINE = ("Each small head keeps the angle of its skeleton in the pose sheet (some in profile, some in "
              "three-quarter view): the photographs set the face, not the angle. ")
DEFAULT_STYLE = "Premium stylized 3D animation, polished cinematic rendering"
DEFAULT_AVOID = ("different faces, inconsistent clothing, extra limbs, distorted anatomy, skeleton overlays, text, "
                 "cropped body")
KEYS = ("name", "summary", "appearance", "style", "avoid")
# A reference picture and no words: the picture is the character, look and style alike
FROM_REFERENCE = {
    "name": "", "summary": "The character from the reference picture.",
    "appearance": "the character shown in the reference pictures after the pose sheet, with exactly that face, hair, "
                  "skin tone, body, clothes and accessories.",
    "style": "The same look and rendering style as the reference pictures after the pose sheet",
    "avoid": DEFAULT_AVOID}


# ---------------------------------------------------------------------- the character

def parse_character(text):
    """The character dict from the tab's box (the writer's JSON), or None when the box holds plain words."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except ValueError:
        return None
    if not isinstance(value, dict) or not str(value.get("appearance") or "").strip():
        return None
    return {k: str(value.get(k) or "").strip() for k in KEYS}


def _esc(text):
    return json.dumps(str(text))[1:-1]


def compose(character, reference=False, text=None, keep_turns=True):
    """The sheet prompt: the template text with the character's appearance, style and things to avoid in it.
    `reference`: False, True (one picture of the character) or the number of pictures of it; `keep_turns`: with
    several pictures, the heads keep the pose sheet's angles (else the face comes first and the heads turn front)."""
    line = ""
    if reference:
        n = 1 if reference is True else int(reference)
        line = REFERENCE_LINE if n <= 1 else REFERENCES_LINE.replace("{n}", str(n + 1)) + (TURNS_LINE if keep_turns else "")
    style = (character.get("style") or DEFAULT_STYLE).strip().rstrip(".")
    appearance = (character.get("appearance") or "").strip()
    if appearance and appearance[-1] not in ".!?":
        appearance += "."
    avoid = character.get("avoid") or DEFAULT_AVOID
    out = text if (text or "").strip() else DEFAULT_TEXT
    for key, value in (("{appearance}", appearance), ("{style}", style), ("{avoid}", avoid),
                       ("{reference}", line)):
        out = out.replace(key, _esc(value))
    return out


def is_english(text):
    """True when the text has no letters outside Latin (so it needs no writer)."""
    return not any(ch.isalpha() and ord(ch) > 0x24F for ch in text or "")


# ---------------------------------------------------------------------- settings

def settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(**changes):
    data = settings()
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def default_template():
    path = settings().get("template")
    return path if path and os.path.isfile(path) else BUILTIN_TEMPLATE


def sheet_text():
    return settings().get("sheet_text") or DEFAULT_TEXT


# ---------------------------------------------------------------------- drawing

def fit16(width, height, area=1024 * 1024):
    scale = (area / (width * height)) ** 0.5
    return max(256, round(width * scale / 16) * 16), max(256, round(height * scale / 16) * 16)


def flux3_glue():
    """The FLUX 3 extension's glue when FLUX 3 is the checkpoint selected at the top of the page, else None."""
    try:
        from flux3 import glue
        from modules import shared
        return glue if glue.active(shared.sd_model) else None
    except Exception:
        return None


# ---------------------------------------------------------------------- Ideogram 4.6

FROM_PICTURES = ("the character in the reference images, with exactly that face, hair, skin tone, body, clothes and "
                 "accessories")


def _look(character, pictures):
    look = (character.get("appearance") or "").strip().rstrip(".")
    if not look or look == FROM_REFERENCE["appearance"].rstrip("."):
        look = FROM_PICTURES
    return look


def _style(character):
    """Ideogram's style_description for the character's style (photo or not: its verifier's two key orders)."""
    style = (character.get("style") or DEFAULT_STYLE).strip().rstrip(".")
    if style == FROM_REFERENCE["style"]:
        style = "The same look and rendering style as the reference images"
    lower = style.lower()
    if re.search(r"\bphoto|photograph|realistic|realism|cinematic still|dslr", lower) and "3d" not in lower:
        return {"aesthetics": "clean, consistent, professional character reference sheet",
                "lighting": "soft, even studio lighting", "photo": style, "medium": "photograph"}
    medium = "3d_render" if re.search(r"\b3d\b|render|cgi|pixar|clay", lower) else (
        "painting" if re.search(r"paint|watercolou?r|oil|gouache", lower) else "illustration")
    return {"aesthetics": "clean, consistent, professional character model sheet",
            "lighting": "soft, even studio lighting", "medium": medium, "art_style": style}


def ideogram_caption(character, views, pictures=0):
    """Ideogram's own caption for a sheet on the built-in layout: every view an element in its box, with its pose
    (Ideogram turns each head to its angle this way; with the pose sheet as a picture most heads faced the front,
    2026-12-11). `pictures`: reference pictures of the character (images 1 ...)."""
    look = _look(character, pictures)
    who = (f"the character from image 1{'' if pictures < 2 else f' (images 2 to {pictures} show the same face closer)'}"
           if pictures else "the same character")
    elements = []
    for view in views:
        elements.append({"type": "obj", "bbox": list(view["box"]),
                         "desc": f"{view.get('pose') or view.get('label')}: {who}, {look}. The same face, outfit, "
                                 "proportions and colors as in every other view."})
    return {
        "high_level_description": f"A professional character reference sheet of {look}: three full-body views on "
                                  "top (front, side, back), three rows of five head turns at the lower left and a "
                                  "large close-up at the lower right, the same character in every view.",
        "style_description": _style(character),
        "compositional_deconstruction": {
            "background": "A clean, plain light gray studio background, the same over the whole sheet, no frames, "
                          "no lines between the views, no text, no labels.",
            "elements": elements}}


def ideogram_instruction(character, pictures=0):
    """For a pose template of the user's: an edit of the template (image 1) into the sheet, the character from
    images 2 ... when there are pictures of it."""
    look = _look(character, pictures)
    if pictures:
        look += f" (the character from image 2{'' if pictures < 2 else f'; images 3 to {pictures + 1} show the same face closer'})"
    style = _style(character)
    return {"instruction_caption": {
        "high_level_instruction": f"Turn the OpenPose pose sheet in image 1 into a professional character reference "
                                  f"sheet of {look}: every skeleton becomes this same character in exactly that pose, "
                                  "on a clean light gray studio background",
        "content_change_instructions": [
            {"type": "character_reference:character_modify",
             "desc": f"Each skeleton of image 1 becomes {look}, the same face, outfit and proportions in every view, "
                     "each head at the angle of its skeleton."},
            {"type": "background_change", "desc": "A clean light gray studio background with soft lighting instead "
                                                  "of black, no text and no labels."}],
        "content_that_stay_the_same": [
            {"type": "layout_reference", "desc": "The layout of image 1: where each figure stands, its pose and size, "
                                                 "and the angle of every head."}],
        "style_change_instructions": [
            {"type": "style_change", "desc": (style.get("art_style") or style.get("photo") or DEFAULT_STYLE) + "."}],
        "style_that_stay_the_same": []}}


# ---------------------------------------------------------------------- drawn views (one pose, full size)

def view_prompt(character, view, face=False, photos=0, figure=None):
    """FLUX 3 Klein's prompt for one view of the character drawn on its own (parts.draw_views): the first reference
    picture is the sheet's own figure for this view (`figure`: "front", "side" or "back"; None: the whole sheet), a
    close-up of its face the second when there is one (`face`), `photos` photographs of the person next, and the
    view's skeleton last."""
    style = (character.get("style") or DEFAULT_STYLE).strip().rstrip(".")
    look = _look(character, photos).rstrip(".")
    n = 1 + int(bool(face)) + int(photos)
    refs = (f"the first reference picture (its {figure} view)" if figure else
            "the first reference picture, a character reference sheet")
    if face:
        refs += ", and of the second, a close-up of the same face"
    if photos:
        first = 2 + int(bool(face))
        refs += (f"; reference picture {first} is a photograph of this person" if photos == 1 else
                 f"; reference pictures {first} to {n} are photographs of this person") + ": keep exactly that face"
    whole = ("a detailed head-and-shoulders portrait" if view.get("framing") == "head" else
             "the whole figure from the top of the head to the feet, nothing cut off")
    text = {
        "prompt": f"{view['pose']}: {look}. {style}. This is exactly the character of {refs}: the same face, hair, "
                  "skin tone, build, outfit, colors and accessories. The pose, the camera angle and the framing come "
                  f"only from the OpenPose skeleton in the last reference picture (picture {n + 1}), at the size it "
                  f"has there. Exactly one person in the whole picture, {whole}, on a clean light gray studio "
                  "background, soft professional lighting, sharp focus, fine detail in the face, the hair and the "
                  "fabric.",
        "style": style,
        "negative_prompt": f"{character.get('avoid') or DEFAULT_AVOID}, several figures, a character sheet, a "
                           "skeleton, colored lines, text, labels"}
    return json.dumps(text, ensure_ascii=False, indent=1)


def view_caption(character, view, face=False, photos=0):
    """Ideogram's caption for one view drawn on its own: the sheet is image 1, a close-up of its face image 2 when
    there is one, photographs of the person next. Ideogram turns a figure by the words (no skeleton picture)."""
    look = _look(character, photos)
    who = "the character from image 1, a character reference sheet" + (
        " (image 2 is a close-up of the same face)" if face else "")
    if photos:
        first = 2 + int(bool(face))
        who += f"; images {first} and after are photographs of this person: exactly that face"
    framing = view.get("framing")
    box = ([40, 120, 1000, 880] if framing == "head" else
           [40, 250, 960, 750] if view.get("width") == view.get("height") else [25, 220, 975, 780])
    style = _style(character)
    style["aesthetics"] = "clean, professional character turnaround view, sharp and detailed"
    return {
        "high_level_description": f"{view['pose']}: a single view of {look}, on a clean light gray studio "
                                  "background.",
        "style_description": style,
        "compositional_deconstruction": {
            "background": "A clean, plain light gray studio background with soft, even lighting, no text, no labels.",
            "elements": [{"type": "obj", "bbox": box,
                          "desc": f"{view['pose']}: {who}, {look}. Exactly the same face, hair, outfit, proportions "
                                  "and colors as in image 1."}]}}


def draw(prompt, template, reference, seed, steps=16):
    """One sheet (a PIL picture) by FLUX 3 Klein: the template, and the picture(s) of the character when there are
    any (a path, or a list of paths), are its references; the size follows the template's shape."""
    from PIL import Image
    from modules import processing, shared
    glue = flux3_glue()
    if glue is None:
        raise RuntimeError("Select FLUX 3 Klein at the top of the page: it draws the character sheets.")
    refs = []
    pictures = reference if isinstance(reference, (list, tuple)) else ([reference] if reference else [])
    for path in [template] + list(pictures):
        with Image.open(path) as im:
            refs.append(im.convert("RGB"))
    w, h = fit16(*refs[0].size)
    p = processing.StableDiffusionProcessingImg2Img(
        sd_model=shared.sd_model, init_images=[refs[0]], denoising_strength=1.0, prompt=prompt, negative_prompt="",
        width=w, height=h, steps=int(steps), cfg_scale=1.0, sampler_name="Euler", seed=int(seed),
        do_not_save_samples=True, do_not_save_grid=True)
    p.flux3_edit_mode = glue.EDIT_MODES[0]
    p.flux3_references = refs
    try:
        res = processing.process_images(p)
    finally:
        p.close()
    return res.images[0]

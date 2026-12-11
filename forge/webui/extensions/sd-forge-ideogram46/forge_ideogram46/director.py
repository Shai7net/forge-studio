"""The prompt Ideogram 4.6 reads, taken from Forge's own prompt box.

Plain words go as they are. A JSON caption - the one 🌐 (hebrew-translator) writes, or one typed by hand - goes
minified, its top-level keys in the order Ideogram's caption verifier expects (ideogram4/caption_verifier.py):
high_level_description, style_description, compositional_deconstruction for a new picture, or a single
instruction_caption for an edit. Keys only an LLM pipeline uses (aspect_ratio, target_canvas) are left out: the
picture's shape comes from width/height or the first reference.

Until 2026-12-11 this wrapped Deno's Ideogram Director node, with its own fields in the lower panel; the prompt box
and 🌐 replaced them.
"""

import json
import re

CAPTION_KEYS = ("high_level_description", "style_description", "compositional_deconstruction")
EDIT_KEYS = ("high_level_instruction", "content_change_instructions", "content_that_stay_the_same",
             "style_change_instructions", "style_that_stay_the_same")
LLM_ONLY = ("aspect_ratio", "target_canvas")

_LORA = re.compile(r"<lora:([^:>]+)(?::([^:>]*))?(?::[^>]*)?>", re.I)


def split_loras(prompt):
    """(the prompt without <lora:name:weight> tags, [(name, weight)]). The tags come from Forge's LoRA gallery."""
    found = []
    for name, weight in _LORA.findall(prompt or ""):
        try:
            value = float(weight) if weight.strip() else 1.0
        except ValueError:
            value = 1.0
        found.append((name.strip(), value))
    text = _LORA.sub(" ", prompt or "")
    if text.lstrip().startswith("{"):
        return text.strip(), found
    return re.sub(r"[ \t]{2,}", " ", re.sub(r"\s*,\s*(,\s*)+", ", ", text)).strip(" ,\n"), found


def parse(prompt):
    """The caption as a dict when the prompt is a JSON object, else None."""
    text = (prompt or "").strip()
    if not text.startswith("{"):
        return None
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"The prompt starts with '{{' but is not valid JSON ({exc}). Fix it, or press 🌐 to "
                         "write the caption again.") from None
    return value if isinstance(value, dict) else None


def ordered(caption):
    """The caption with its top-level keys in the verifier's order, LLM-only keys left out."""
    if isinstance(caption.get("instruction_caption"), dict):
        inner = caption["instruction_caption"]
        return {"instruction_caption": {**{k: inner[k] for k in EDIT_KEYS if k in inner},
                                        **{k: v for k, v in inner.items() if k not in EDIT_KEYS}}}
    known = {k: caption[k] for k in CAPTION_KEYS if k in caption}
    rest = {k: v for k, v in caption.items() if k not in CAPTION_KEYS and k not in LLM_ONLY}
    return {**known, **rest}


def add_treatment(caption, treatment):
    """A Forge style on a JSON caption: its words join the high-level description (or the edit's instruction),
    so the JSON stays valid."""
    treatment = (treatment or "").strip(" ,\n")
    if not treatment:
        return caption
    key = "high_level_description"
    target = caption
    if isinstance(caption.get("instruction_caption"), dict):
        target, key = caption["instruction_caption"], "high_level_instruction"
    before = str(target.get(key) or "").strip()
    target[key] = (before.rstrip(".") + ". " if before else "") + treatment.rstrip(".") + "."
    return caption


def render(prompt):
    """(the text the model reads, the caption dict or None)."""
    caption = parse(prompt)
    if caption is None:
        return (prompt or "").strip(), None
    caption = ordered(caption)
    return json.dumps(caption, ensure_ascii=False, separators=(",", ":")), caption


def boxes(caption):
    """How many elements of a caption are placed by a bounding box (for the infotext)."""
    elements = ((caption or {}).get("compositional_deconstruction") or {}).get("elements") or []
    return sum(1 for e in elements if isinstance(e, dict) and isinstance(e.get("bbox"), list))

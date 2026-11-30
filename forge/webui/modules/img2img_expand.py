"""img2img → Expand (Forge Studio): a picture made bigger to another shape, the new area drawn by the model.

The tab gives a picture, a shape (a ratio such as 16:9), where the picture stays (center, left, right, top, bottom)
and extra room on every side. Generate then runs ordinary img2img inpainting on a canvas of the new shape:
- the canvas holds the picture where it stays, and the new area is first filled by LaMa (the Cleaner extension) from
  what is around it, so the model starts from a scene that already goes on (the table goes on, the wall goes on) and
  not from a colour field; without LaMa, the picture's own edges stretched outward and blurred (masked content
  "original"). With the stretched edges the models drew a new scene beside the old one (a net, a second room,
  2026-11-28);
- the mask is the new area plus a strip reaching into the picture on each side that grew (12 % of the picture's
  shorter side, at least `OVERLAP` px), so the seam is drawn too; img2img blurs it by at least `MIN_BLUR` px (a thin
  strip left a visible line where the new area was brighter or sharper than the picture);
- the size follows the model, not the tab's Width x Height: about 1 MP for SDXL, FLUX and the newer models, 0.4 MP for
  SD 1.5 / 2 (Width x Height left at 512 x 512 drew SDXL at 680 x 384 and it fell apart), rounded to 8.
"""

import importlib.util
import math
import os

from PIL import Image, ImageDraw, ImageFilter

RATIOS = ["1:1", "4:5", "3:4", "2:3", "9:16", "16:9", "3:2", "4:3", "21:9"]
ANCHORS = ["center", "left", "right", "top", "bottom"]
OVERLAP = 24
MIN_BLUR = 24
AREA_LARGE = 1024 * 1024  # SDXL, FLUX, the newer models
AREA_SMALL = 640 * 640  # SD 1.5 / 2
LAMA_SIDE = 1536  # LaMa fills at most this long a side (then the fill is enlarged: it is redrawn anyway)
STRENGTH = {"flux": {"prompt": 0.9, "empty": 0.75}, "sd": {"prompt": 0.65, "empty": 0.6}}  # Auto (see strength)


def parse_ratio(text):
    try:
        a, b = (float(x) for x in str(text).split(":", 1))
        if a > 0 and b > 0:
            return a / b
    except ValueError:
        pass
    raise ValueError(f"Expand: not a shape: {text!r} (use something like 16:9)")


def plan(w, h, ratio, extra=0.0, anchor="center"):
    """The canvas (W, H) in the picture's own pixels and where the picture sits on it (x, y)."""
    ar = parse_ratio(ratio)
    extra = max(0.0, min(1.0, float(extra or 0)))
    base_w, base_h = w * (1 + 2 * extra), h * (1 + 2 * extra)
    if base_w / base_h < ar:
        W, H = base_h * ar, base_h
    else:
        W, H = base_w, base_w / ar
    W, H = max(w, round(W)), max(h, round(H))
    mx, my = round(w * extra), round(h * extra)
    x, y = (W - w) // 2, (H - h) // 2
    if anchor == "left":
        x = min(mx, W - w)
    elif anchor == "right":
        x = max(W - w - mx, 0)
    elif anchor == "top":
        y = min(my, H - h)
    elif anchor == "bottom":
        y = max(H - h - my, 0)
    return W, H, x, y


def output_size(W, H, area, multiple=8):
    """The size the model draws at: the canvas's shape with the given area (the tab's Width x Height)."""
    k = math.sqrt(max(64 * 64, area) / (W * H))
    return max(multiple, round(W * k / multiple) * multiple), max(multiple, round(H * k / multiple) * multiple)


def build(image, ratio, extra=0.0, anchor="center"):
    """(canvas RGB, mask L, (x, y, w, h) of the picture on the canvas). Raises ValueError when nothing would grow."""
    image = image.convert("RGB")
    w, h = image.size
    W, H, x, y = plan(w, h, ratio, extra, anchor)
    if W <= w + 1 and H <= h + 1:
        raise ValueError("Expand: the picture already has this shape. Choose another shape, or give it extra room.")
    # the edges stretched outward: left and right columns first, then the top and bottom rows of that (corners too)
    canvas = Image.new("RGB", (W, H))
    canvas.paste(image, (x, y))
    if x > 0:
        canvas.paste(image.crop((0, 0, 1, h)).resize((x, h)), (0, y))
    if W - x - w > 0:
        canvas.paste(image.crop((w - 1, 0, w, h)).resize((W - x - w, h)), (x + w, y))
    row = canvas.crop((0, y, W, y + 1))
    if y > 0:
        canvas.paste(row.resize((W, y)), (0, 0))
    row = canvas.crop((0, y + h - 1, W, y + h))
    if H - y - h > 0:
        canvas.paste(row.resize((W, H - y - h)), (0, y + h))
    # streaks soften: the new area is the stretched edges blurred (a colour field, not lines to copy)
    new_area = Image.new("L", (W, H), 255)
    ImageDraw.Draw(new_area).rectangle((x, y, x + w - 1, y + h - 1), fill=0)
    blurred = canvas.filter(ImageFilter.GaussianBlur(max(12, min(W, H) // 16)))
    canvas = Image.composite(blurred, canvas, new_area)
    # better: LaMa goes on with the scene into the new area
    filled = lama_fill(canvas, new_area)
    if filled is not None:
        canvas = Image.composite(filled, canvas, new_area)
    # the mask: the new area, reaching OVERLAP px into the picture on the sides that grew
    mask = Image.new("L", (W, H), 255)
    o = max(OVERLAP, round(0.12 * min(w, h)))
    left = x + (o if x > 0 else 0)
    top = y + (o if y > 0 else 0)
    right = x + w - 1 - (o if W - x - w > 0 else 0)
    bottom = y + h - 1 - (o if H - y - h > 0 else 0)
    if right > left and bottom > top:
        ImageDraw.Draw(mask).rectangle((left, top, right, bottom), fill=0)
    return canvas, mask, (x, y, w, h)


_lama_module = None


def lama_fill(canvas, new_area):
    """`canvas` with `new_area` filled by LaMa (the Cleaner extension), or None when LaMa is not there or failed."""
    global _lama_module
    try:
        if _lama_module is None:
            from modules import paths
            path = os.path.join(paths.script_path, "extensions", "sd-webui-cleaner", "scripts", "lama.py")
            if not os.path.isfile(path):
                return None
            spec = importlib.util.spec_from_file_location("img2img_expand_cleaner_lama", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _lama_module = module
        W, H = canvas.size
        k = min(1.0, LAMA_SIDE / max(W, H))
        small = (max(8, round(W * k / 8) * 8), max(8, round(H * k / 8) * 8))
        out = _lama_module.clean_object(canvas.resize(small, Image.LANCZOS), new_area.resize(small, Image.NEAREST))
        out = out[0] if isinstance(out, (list, tuple)) else out
        if out is None:
            return None
        return out.convert("RGB").resize((W, H), Image.LANCZOS)
    except Exception as e:  # the stretched edges are still there
        print(f"Expand: LaMa did not fill the new area ({e}); using the picture's stretched edges")
        return None


def model_area():
    """The area the loaded model draws well at."""
    try:
        from modules import shared
        m = shared.sd_model
        if getattr(m, "is_sd1", False) or getattr(m, "is_sd2", False):
            return AREA_SMALL
    except Exception:
        pass
    return AREA_LARGE


def blur(canvas):
    """The mask blur for a canvas: 4 % of its shorter side, at least MIN_BLUR (the mask is blurred at the canvas's own
    size, before it is scaled to the size drawn at, so a fixed 24 px was a hard line on a big picture)."""
    return max(MIN_BLUR, round(0.04 * min(canvas.size)))


def soft_inpainting_on(script_args):
    """`script_args` with Forge's Soft Inpainting switched on (its own other settings kept) for SD 1.5 / SDXL: their
    mask is otherwise rounded to black and white, so the line where the drawn area meets the picture stayed hard
    (a sleeve that stops at a straight edge, 2026-11-28). FLUX 3 samples by itself and blends softly already."""
    try:
        from modules import scripts, shared
        if getattr(shared.sd_model, "is_flux3", False):
            return script_args
        for s in scripts.scripts_img2img.alwayson_scripts:
            if s.title() == "Soft Inpainting" and s.args_from is not None and s.args_from < len(script_args):
                args = list(script_args)
                args[s.args_from] = True
                return tuple(args) if isinstance(script_args, tuple) else args
    except Exception as e:
        print(f"Expand: could not switch Soft Inpainting on ({e})")
    return script_args


def strength(chosen, prompt):
    """The denoising strength. 0 is Auto: by the model and whether there is a prompt (STRENGTH, measured on a snooker
    picture made 16:9, 2026-11-28): SD 1.5 / SDXL drew a second table beside the first one from 0.8 up and kept the
    scene from 0.65; FLUX 3 kept the scene at 0.95 and went blurry at 0.6. With no prompt the model has nothing to go
    on but the picture, so it only refines what LaMa continued (freely it made up a woman and a vase). Any other value
    is used as it is."""
    chosen = float(chosen or 0)
    if chosen > 0:
        return chosen
    family = "flux" if _is_flux() else "sd"
    return STRENGTH[family]["prompt" if str(prompt or "").strip() else "empty"]


def _is_flux():
    try:
        from modules import shared
        return bool(getattr(shared.sd_model, "is_flux3", False))
    except Exception:
        return False


def prepare(image, ratio, anchor, extra_percent, area=None):
    """For img2img's Expand mode: (canvas, mask, (width, height) to draw at, a line for the infotext)."""
    if image is None:
        raise ValueError("Expand: put a picture in the Expand tab first")
    anchor = anchor if anchor in ANCHORS else "center"
    extra = max(0.0, float(extra_percent or 0)) / 100
    canvas, mask, _ = build(image, ratio, extra, anchor)
    width, height = output_size(canvas.width, canvas.height, area or model_area())
    note = f"{ratio}, {anchor}" + (f", +{round(extra * 100)}% around" if extra else "")
    return canvas, mask, (width, height), note

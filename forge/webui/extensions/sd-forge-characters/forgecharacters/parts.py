"""The HD views of a sheet: the whole sheet larger, and every view in it (front, side, back, each head, the close-up)
cut out on its own and made large, so each can be looked at, dragged and sent by itself.

    <sheet>.views/  (in the library: <character>/views/)
        views.json          what is there: [{name, label, file, box}], the way it was made
        sheet-hd.png        the whole sheet, twice as large
        01-front.png ...    each view

Where the views are comes from the pose template: the built-in one has its layout in templates/pose-sheet.json (the
same boxes Ideogram draws in); a template of the user's has one next to it (<template>.json) or each of its
skeletons is found as a blob of its own.

"HD" enlarges by RTX Video Super Resolution, R-ESRGAN 4x+ without an RTX card (seconds; engines.upscale); "HD + new detail" then lets FLUX 3 Klein draw each view again over its
enlarged self at a low strength, so faces and cloth get real detail, not only sharper edges (about twenty seconds a view).
"""

import hashlib
import json
import os
import re
import shutil
import time

from . import BUILTIN_TEMPLATE, engines

OFF, HD, DRAWN, DETAIL = "Off", "HD", "Drawn views", "HD + new detail"
MODES = (OFF, HD, DRAWN, DETAIL)
VIEWS_FILE = "views.json"
HD_SHEET = "sheet-hd.png"
LONG_SIDE = 1536        # an HD view's long side
MARGIN = 12             # a view is cut this much (of 1000) wider than its box
DETAIL_STRENGTH = 0.35  # the detail pass: low enough to keep the character, enough to draw pores and threads
DETAIL_STEPS = 6
SECONDS = {"hd": 60, "detail_view": 22, "klein_load": 25,  # what each usually takes here (the frog's clock)
           "view_klein": 105, "view_ideogram": 57, "ideogram_load": 50, "hd_sheet": 6}
VIEWS_TEMPLATES = os.path.join(os.path.dirname(BUILTIN_TEMPLATE), "views.json")


def view_templates(names=None):
    """The built-in single-view pose templates (templates/views.json, made by tools/make_view_templates.py):
    [{name, label, path, pose, framing, width, height}], only those in `names` when it is given."""
    try:
        with open(VIEWS_TEMPLATES, encoding="utf-8") as f:
            views = json.load(f)["views"]
    except (OSError, ValueError, KeyError):
        return []
    folder = os.path.dirname(VIEWS_TEMPLATES)
    out = [dict(v, path=os.path.join(folder, v["file"])) for v in views if os.path.isfile(os.path.join(folder, v["file"]))]
    if names is not None:
        wanted = set(names)
        out = [v for v in out if v["name"] in wanted or v["label"] in wanted]
    return out


# ---------------------------------------------------------------------- where the views are

def _digest(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()
    except OSError:
        return ""


def _read_layout(path):
    try:
        with open(path, encoding="utf-8") as f:
            parts = json.load(f).get("parts") or []
    except (OSError, ValueError, AttributeError):
        return None
    good = []
    for p in parts:
        box = p.get("box") if isinstance(p, dict) else None
        if isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box):
            y1, x1, y2, x2 = (max(0, min(1000, int(v))) for v in box)
            if y2 > y1 and x2 > x1:
                good.append(dict(p, box=[y1, x1, y2, x2], name=str(p.get("name") or f"view-{len(good) + 1:02d}"),
                                 label=str(p.get("label") or p.get("name") or f"View {len(good) + 1}")))
    return good or None


def builtin_layout():
    return _read_layout(os.path.splitext(BUILTIN_TEMPLATE)[0] + ".json") or []


def is_builtin(template):
    return bool(template) and (os.path.realpath(template) == os.path.realpath(BUILTIN_TEMPLATE)
                               or _digest(template) == _digest(BUILTIN_TEMPLATE))


def layout(template):
    """The views of a pose template: [{name, label, box: [top, left, bottom, right] on 0-1000, pose?}]."""
    if not template or is_builtin(template):
        return builtin_layout()
    own = _read_layout(os.path.splitext(template)[0] + ".json")
    if own:
        return own
    from PIL import Image
    try:
        with Image.open(template) as im:
            boxes = find_views(im)
    except OSError:
        return builtin_layout()
    return [{"name": f"view-{k:02d}", "label": f"View {k}", "box": b} for k, b in enumerate(boxes, 1)]


def find_views(picture, threshold=40):
    """The skeletons of a pose template, each a lit blob of its own (its lines grown a little, so a head's dots and
    its neck come together): boxes [top, left, bottom, right] on 0-1000, top to bottom and left to right. Heads drawn
    touching each other come out as one view."""
    import numpy as np
    from scipy import ndimage
    # the brightest channel: OpenPose's dark blue limbs are almost black in gray
    lit = np.asarray(picture.convert("RGB")).max(axis=2) > threshold
    h, w = lit.shape
    grow = max(3, int(0.012 * min(h, w)))
    labels, _ = ndimage.label(ndimage.binary_dilation(lit, structure=np.ones((grow, grow), bool)))
    found = []
    for rows, cols in ndimage.find_objects(labels):
        if (rows.stop - rows.start) * (cols.stop - cols.start) >= 0.002 * h * w:
            found.append([round(rows.start * 1000 / h), round(cols.start * 1000 / w),
                          round(rows.stop * 1000 / h), round(cols.stop * 1000 / w)])
    return sorted(found, key=lambda b: (round(b[0] / 60), b[1]))


def background(picture):
    """The sheet's background color: the middle of its edge pixels."""
    import numpy as np
    a = np.asarray(picture.convert("RGB"))
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    return tuple(int(v) for v in np.median(edge, axis=0))


def cut_view(sheet, view, views, fill):
    """One view cut out a little wider than its box. Whatever in it does not reach the middle of the view's box (a
    hand stretched out from the next figure, the hair of the head below) is painted over with the background,
    softly."""
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy import ndimage
    x1, y1, x2, y2 = crop_box(view["box"], sheet.size)
    crop = sheet.crop((x1, y1, x2, y2))
    a = np.asarray(crop).astype(np.int16)
    things = np.abs(a - np.array(fill, np.int16)).max(axis=2) > 45  # not the background's soft light and shade
    grow = max(2, min(crop.size) // 120)
    labels, _ = ndimage.label(ndimage.binary_dilation(things, structure=np.ones((grow, grow), bool)))
    ox1, oy1, ox2, oy2 = crop_box(view["box"], sheet.size, margin=0)
    qx, qy = (ox2 - ox1) // 4, (oy2 - oy1) // 4  # the middle half of the box
    inner = labels[oy1 + qy - y1:oy2 - qy - y1, ox1 + qx - x1:ox2 - qx - x1]
    keep = np.isin(labels, np.unique(inner[inner > 0]))
    stray = things & ~keep
    if not stray.any():
        return crop
    mask = Image.fromarray((ndimage.binary_dilation(stray, iterations=grow * 2) * 255).astype(np.uint8))
    mask = mask.filter(ImageFilter.GaussianBlur(grow))
    return Image.composite(Image.new("RGB", crop.size, fill), crop, mask)


def crop_box(box, size, margin=MARGIN):
    """A view's box in pixels of a picture of `size`, `margin` (of 1000) wider on every side."""
    w, h = size
    y1, x1, y2, x2 = box
    y1, x1 = max(0, y1 - margin), max(0, x1 - margin)
    y2, x2 = min(1000, y2 + margin), min(1000, x2 + margin)
    return round(x1 * w / 1000), round(y1 * h / 1000), round(x2 * w / 1000), round(y2 * h / 1000)


# ---------------------------------------------------------------------- making them

def folder_of(sheet_path):
    """Where a sheet's views go: <character>/views for a saved one, <sheet>.views for one just drawn."""
    base = os.path.dirname(sheet_path)
    if os.path.basename(sheet_path) == "sheet.png" and os.path.isfile(os.path.join(base, "character.json")):
        return os.path.join(base, "views")
    return os.path.splitext(sheet_path)[0] + ".views"


def read(folder):
    try:
        with open(os.path.join(folder, VIEWS_FILE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    data["views"] = [v for v in data.get("views") or [] if os.path.isfile(os.path.join(folder, v.get("file", "")))]
    return data


def plan(count, mode, klein_loaded, model=None, views=None):
    """The job's stages for the views of `count` sheets (engines.Job). `model` and `views` (names): the drawn
    views."""
    if mode == DRAWN:
        n = len(view_templates(views)) or 1
        if model == engines.IDEOGRAM:
            return [(f"views{k}", SECONDS["hd_sheet"] + SECONDS["ideogram_load"] + n * SECONDS["view_ideogram"])
                    for k in range(count)]
        return ([("klein_views_load", 0 if klein_loaded else SECONDS["klein_load"])] +
                [(f"views{k}", SECONDS["hd_sheet"] + n * SECONDS["view_klein"]) for k in range(count)])
    if mode not in (HD, DETAIL):
        return []
    views = len(builtin_layout()) or 19
    out = [(f"hd{k}", SECONDS["hd"]) for k in range(count)]
    if mode == DETAIL:
        out.insert(0, ("klein_detail_load", 0 if klein_loaded else SECONDS["klein_load"]))
        out += [(f"detail{k}", SECONDS["detail_view"] * views) for k in range(count)]
    return out


def make_views(sheet_path, template, mode, job, character=None, number=0, klein=None):
    """Cuts the sheet into its views and makes them large (the stages "hd<number>" and "detail<number>" of `job`).
    `klein`: (glue, engine) for the detail pass. Returns the folder's views.json data."""
    from PIL import Image, ImageDraw, ImageFilter
    folder = folder_of(sheet_path)
    tmp = folder + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    with Image.open(sheet_path) as im:
        sheet = im.convert("RGB")
    views = layout(template)
    fill = background(sheet)
    job.stage(f"hd{number}", "Making the HD views…")
    hd_sheet = engines.upscale(sheet, 2)
    job.check()
    made = []
    for k, view in enumerate(views, 1):
        crop = cut_view(sheet, view, views, fill)
        scale = LONG_SIDE / max(crop.size)
        large = engines.upscale(crop, scale) if scale > 1 else crop
        file = f"{k:02d}-{re.sub(r'[^a-z0-9-]+', '-', view['name'].lower()).strip('-') or 'view'}.png"
        large.save(os.path.join(tmp, file))
        made.append({"name": view["name"], "label": view["label"], "file": file, "box": view["box"],
                     "pose": view.get("pose", "")})
        job.part(k / len(views), f"HD views: {k} of {len(views)}")
        job.check()
    if mode == DETAIL and klein is not None:
        glue, engine = klein
        job.stage(f"detail{number}", "FLUX 3 Klein draws new detail into each view…")
        character = character or {}
        look = (character.get("appearance") or "").strip().rstrip(".")
        style = (character.get("style") or "").strip().rstrip(".")
        for k, view in enumerate(made, 1):
            path = os.path.join(tmp, view["file"])
            with Image.open(path) as im:
                large = im.convert("RGB")
            w, h = _fit16(*large.size)
            prompt = ". ".join(x for x in (
                look, view["pose"] or view["label"], style,
                "A sharp, detailed, high-resolution view of this exact character: the same face, hair, clothes and "
                "colors, crisp eyes, fine skin, fur and fabric texture, on a plain light gray studio background") if x)
            picture = engines.klein_draw(glue, engine, prompt, None, w, h, 1000 + k, job, steps=DETAIL_STEPS,
                                         init=large, denoise=DETAIL_STRENGTH,
                                         on_step=lambda f, k=k: job.part((k - 1 + f) / len(made),
                                                                         f"New detail: view {k} of {len(made)}"))
            picture.save(path)
            # back into the large sheet, its edge blended in
            x1, y1, x2, y2 = crop_box(view["box"], hd_sheet.size)
            piece = picture.resize((x2 - x1, y2 - y1), Image.LANCZOS)
            mask = Image.new("L", piece.size, 0)
            edge = max(4, min(piece.size) // 14)
            ImageDraw.Draw(mask).rectangle([edge, edge, piece.width - edge, piece.height - edge], fill=255)
            hd_sheet.paste(piece, (x1, y1), mask.filter(ImageFilter.GaussianBlur(edge / 2)))
        engine.offload_all()
    hd_sheet.save(os.path.join(tmp, HD_SHEET))
    data = {"made": time.time(), "mode": mode if (mode != DETAIL or klein is not None) else HD, "sheet": HD_SHEET,
            "views": made}
    with open(os.path.join(tmp, VIEWS_FILE), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(tmp, folder)
    return read(folder)


def _fit16(width, height, area=1024 * 1024):
    scale = (area / (width * height)) ** 0.5
    return max(256, round(width * scale / 16) * 16), max(256, round(height * scale / 16) * 16)


# ---------------------------------------------------------------------- drawn views

# the sheet's figure each drawn view is drawn from with FLUX 3 Klein: one figure, not the whole sheet (from the whole
# sheet Klein copied a second figure into the low angle, 2026-12-11)
FIGURE_OF = {"face-profile": "side", "body-side": "side", "body-back": "back"}


def figures_of(sheet, template):
    """The sheet's front, side and back figures cut out and enlarged to about 1024 tall: {name: picture}, empty for
    a template without them."""
    views = layout(template)
    fill = background(sheet)
    out = {}
    for name in ("front", "side", "back"):
        view = next((v for v in views if v["name"] == name), None)
        if view is not None:
            crop = cut_view(sheet, view, views, fill)
            out[name] = engines.upscale(crop, 1024 / crop.height) if crop.height < 1024 else crop
    return out


def face_of(sheet, template):
    """A close-up of the sheet's face, enlarged (a clearer face for the model than the sheet's small one), or None
    for a template with no close-up."""
    views = layout(template)
    view = next((v for v in views if v["name"] == "close-up"), None)
    if view is None:
        return None
    crop = cut_view(sheet, view, views, background(sheet))
    return engines.upscale(crop, 1024 / max(crop.size)) if max(crop.size) < 1024 else crop


def draw_views(sheet_path, template, job, character, number=0, model=engines.KLEIN, photos=(), names=None, seed=0,
               klein=None):
    """Each chosen single-view pose template drawn on its own, full size, as a view of this sheet's character (the
    stage "views<number>" of `job`): FLUX 3 Klein from the template's skeleton (`klein`: its (glue, engine)), or
    Ideogram 4.6 from the view's words, all in one worker job. The sheet itself (and a close-up of its face, and up
    to two `photos` of the person) are the references; the whole sheet, twice as large, comes first in the list.
    Returns the folder's views.json data."""
    from PIL import Image
    folder = folder_of(sheet_path)
    tmp = folder + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    with Image.open(sheet_path) as im:
        sheet_im = im.convert("RGB")
    views = view_templates(names) or view_templates()
    job.stage(f"views{number}", f"Drawing {len(views)} view{'s' if len(views) > 1 else ''} of the character…")
    engines.upscale(sheet_im, 2).save(os.path.join(tmp, HD_SHEET))
    face = face_of(sheet_im, template)
    pictures = []
    for path in list(photos or [])[:2]:
        with Image.open(path) as im:
            pictures.append(im.convert("RGB"))
    identity = [sheet_im] + ([face] if face is not None else []) + pictures
    from . import sheet as sheets
    made = []

    def keep(k, view, picture):
        file = f"{k:02d}-{view['name']}.png"
        picture.save(os.path.join(tmp, file))
        made.append({"name": view["name"], "label": view["label"], "file": file, "pose": view["pose"]})

    if model == engines.IDEOGRAM:
        items = [(sheets.view_caption(character, v, face is not None, len(pictures)), v["width"], v["height"])
                 for v in views]
        drawn = engines.ideogram_draw(None, identity[:5], 0, 0, seed, len(items), job, items=items, what="view")
        for k, (view, picture) in enumerate(zip(views, drawn), 1):
            keep(k, view, picture)
    else:
        glue, engine = klein
        figures = figures_of(sheet_im, template)
        for k, view in enumerate(views, 1):
            with Image.open(view["path"]) as im:
                skeleton = im.convert("RGB")
            name = FIGURE_OF.get(view["name"], "front")
            figure = figures.get(name)
            refs = ([figure] if figure is not None else [sheet_im]) + identity[1:] + [skeleton]
            prompt = sheets.view_prompt(character, view, face is not None, len(pictures),
                                        name if figure is not None else None)
            picture = engines.klein_draw(glue, engine, prompt, refs, view["width"], view["height"],
                                         seed + k, job,
                                         on_step=lambda f, k=k: job.part((k - 1 + f) / len(views),
                                                                         f"Drawing view {k} of {len(views)}"))
            keep(k, view, picture)
            job.check()
    data = {"made": time.time(), "mode": DRAWN, "model": model, "sheet": HD_SHEET, "views": made}
    with open(os.path.join(tmp, VIEWS_FILE), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(tmp, folder)
    return read(folder)

"""Several pictures of one character, for a sheet that keeps the face exact (2026-12-04, Shai's ask: one reference
gave a likeness, not the person; his LoRA's training folder holds 296 frames of him).

From a folder (or a few uploaded pictures) the best ones are picked: insightface (buffalo_l: SCRFD finds the face,
ArcFace says who it is) on the card for a few seconds; faces of other people are left out (far from the folder's
own identity), and so are small, blurred and half-turned-away ones. Then the picks are spread over the ways the head
turns (front, a three-quarter view to each side), never two frames of the same moment. FLUX 3 gets:
- the best whole picture (clothes, build, hair: the character as a whole), at most 1 MP;
- head-and-shoulders crops of the other picks (the face from other angles), about 0.36 MP each, so four pictures cost
  about as many tokens as two whole ones.
"""

import os

import numpy as np

EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
MAX_SCAN = 400          # a folder of a long video: an even spread of this many is looked at
_app = None


def _analyser():
    global _app
    if _app is None:
        from insightface.app import FaceAnalysis
        from . import WEBUI_DIR
        app = FaceAnalysis(name="buffalo_l", root=os.path.join(WEBUI_DIR, "models", "insightface"),
                           allowed_modules=["detection", "recognition", "landmark_2d_106"],
                           providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        app.prepare(ctx_id=0, det_size=(640, 640), det_thresh=0.5)
        _app = app
    return _app


def release():
    global _app
    _app = None
    import gc
    gc.collect()


def pictures_in(folder):
    if not folder or not os.path.isdir(folder):
        return []
    names = sorted(n for n in os.listdir(folder) if n.lower().endswith(EXTS))
    if len(names) > MAX_SCAN:   # an even spread over the folder (frames of a video are in time order)
        names = [names[int(i * len(names) / MAX_SCAN)] for i in range(MAX_SCAN)]
    return [os.path.join(folder, n) for n in names]


def folders_in(text):
    """The folders of the box: one per line or split by ';' (his LoRA set + a small folder of calm side views)."""
    return [f.strip().strip('"') for f in (text or "").replace(";", "\n").splitlines() if f.strip().strip('"')]


def _load(path, longest=960):
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        scale = min(1.0, longest / max(im.size))
        if scale < 1:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        return im


def _sharpness(gray):
    """Variance of a Laplacian: how much fine detail the face has (a blurred frame scores low)."""
    g = gray.astype(np.float32)
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())


def _yaw(kps, box):
    """How far the head turns: the nose's place between the eyes, -1 (to one side) .. 0 (front) .. 1."""
    le, re_, nose = kps[0], kps[1], kps[2]
    mid = (le[0] + re_[0]) / 2
    half = max(4.0, abs(re_[0] - le[0]) / 2)
    return float(np.clip((nose[0] - mid) / (half * 1.6), -1, 1))


def look(paths, progress=None):
    """One record per picture with a usable face: {path, box, kps (in the loaded picture), size, sharp, yaw, emb, w, h}."""
    app = _analyser()
    det, rec, marks = app.det_model, app.models["recognition"], app.models.get("landmark_2d_106")
    from insightface.app.common import Face
    out = []
    for i, path in enumerate(paths):
        if progress:
            progress(i, len(paths))
        try:
            im = _load(path)
        except Exception:  # noqa: BLE001 - an unreadable file is skipped
            continue
        arr = np.asarray(im)
        bgr = np.ascontiguousarray(arr[:, :, ::-1])
        boxes, kpss = det.detect(bgr, max_num=0, metric="default")
        if boxes is None or not len(boxes):
            continue
        k = int(np.argmax((boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])))   # the largest face
        x0, y0, x1, y1, score = [float(v) for v in boxes[k]]
        if score < 0.6 or (x1 - x0) < 48:
            continue
        face = Face(bbox=boxes[k][:4], kps=kpss[k], det_score=score)
        rec.get(bgr, face)
        # how open the mouth is: the 20 mouth points' height over their width (closed ~0.25-0.3, shouting ~0.85,
        # measured on his frames): an open mouth would teach the sheet a shout
        mouth = 0.3
        if marks is not None:
            marks.get(bgr, face)
            m = face.landmark_2d_106[52:72]
            mouth = float((m[:, 1].max() - m[:, 1].min()) / max(1.0, m[:, 0].max() - m[:, 0].min()))
        crop = arr[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)].mean(axis=2)
        out.append({"path": path, "box": [x0, y0, x1 - x0, y1 - y0], "kps": kpss[k].tolist(), "w": im.width,
                    "h": im.height, "size": (x1 - x0) / im.width, "sharp": _sharpness(crop) if crop.size else 0.0,
                    "yaw": _yaw(kpss[k], boxes[k]), "score": score, "mouth": mouth,
                    "emb": face.normed_embedding.astype(np.float32)})
    return out


def pick(found, count=4):
    """The pictures to send: the folder's own person only, sharp and large, spread over the head's turn."""
    if not found:
        return []
    embs = np.stack([f["emb"] for f in found])
    centre = embs.mean(axis=0)
    centre /= np.linalg.norm(centre) + 1e-9
    sims = embs @ centre
    same = [f for f, s in zip(found, sims) if s > max(0.35, float(np.median(sims)) - 0.2)]   # other people out
    if not same:
        return []
    sharp = np.array([f["sharp"] for f in same])
    size = np.array([f["size"] for f in same])
    for f, a, b in zip(same, sharp / (np.percentile(sharp, 90) + 1e-9), size / (np.percentile(size, 90) + 1e-9)):
        calm = 1.0 if f["mouth"] < 0.45 else 0.55 if f["mouth"] < 0.6 else 0.15   # a calm face over a shout
        f["quality"] = float(min(1.2, a) * min(1.2, b) * f["score"] * calm)
    # first: the best near-front picture (the whole one); then the best of each side, then the best of what is left
    order = sorted(same, key=lambda f: -f["quality"])
    chosen = []
    # each wish is a list of ever looser tests: a calm face at that angle, then a little less turned, then a calm face
    # at any angle. A calm face wins over the angle: his LoRA folder (296 frames) had side views only mid-shout, and
    # a shout among the references made the sheet shout (2026-12-04).
    calm = lambda f: f["mouth"] < 0.5  # noqa: E731
    wants = [[lambda f: abs(f["yaw"]) < 0.25 and calm(f)],
             [lambda f: f["yaw"] <= -0.3 and calm(f), lambda f: f["yaw"] <= -0.12 and calm(f), calm],
             [lambda f: f["yaw"] >= 0.3 and calm(f), lambda f: f["yaw"] >= 0.12 and calm(f), calm],
             [calm], [calm]]

    def fresh(f):   # not a near copy of a picked frame (the same moment of a video)
        return all(float(f["emb"] @ c["emb"]) < 0.93 or abs(f["yaw"] - c["yaw"]) > 0.2 for c in chosen)

    for tests in wants:
        if len(chosen) >= count:
            break
        best = None
        for test in tests:
            best = next((f for f in order if f not in chosen and test(f) and fresh(f)), None)
            if best is not None:
                break
        if best is None:
            best = next((f for f in order if f not in chosen and fresh(f)), None)
        if best is not None:
            chosen.append(best)
    while len(chosen) < count:
        best = next((f for f in order if f not in chosen and fresh(f)), None)
        if best is None:
            break
        chosen.append(best)
    return chosen[:count]


def head_crop(rec, side=600):
    """The head and shoulders of a picked picture, a square `side` px wide (the face about a third of it)."""
    from PIL import Image
    im = _load(rec["path"])
    x, y, w, h = rec["box"]
    # the square stays inside the picture (moved, or made smaller), so there is never a filled margin
    s = min(max(w, h) * 2.6, im.width, im.height)
    cx = min(max(x + w / 2, s / 2), im.width - s / 2)
    cy = min(max(y + h * 0.62, s / 2), im.height - s / 2)
    box = (int(cx - s / 2), int(cy - s / 2), int(cx + s / 2), int(cy + s / 2))
    return im.crop(box).resize((side, side), Image.LANCZOS)


def whole(rec, area=1024 * 1024):
    """The whole picked picture, at most `area` pixels."""
    from PIL import Image
    with Image.open(rec["path"]) as im:
        from PIL import ImageOps
        im = ImageOps.exif_transpose(im).convert("RGB")
        scale = min(1.0, (area / (im.width * im.height)) ** 0.5)
        return im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS) if scale < 1 else im.copy()


def references(paths, count=4, progress=None):
    """(the PIL pictures for FLUX 3 in order: the whole best one, then head crops; the picked records)."""
    found = look(paths, progress)
    chosen = pick(found, count)
    if not chosen:
        return [], []
    pics = [whole(chosen[0])] + [head_crop(c) for c in chosen[1:]]
    return pics, chosen

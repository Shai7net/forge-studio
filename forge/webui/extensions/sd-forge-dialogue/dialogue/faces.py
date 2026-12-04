"""Who is in a shot (👥 Multi-dialogue): the faces of a video found, followed through it and told apart.

Frames are sampled a few times a second; insightface (buffalo_l: SCRFD finds the faces, ArcFace tells them apart, the
models Forge already keeps in models/insightface) runs on the card for the few seconds it takes and lets go of it. A face in one
sample joins the person it looks most like (ArcFace similarity), helped by where it was a moment ago; tracks of the
same face that broke apart are joined again. Faces seen too seldom or much smaller than the shot's main people (the
crowd behind them) are left out. The people are numbered left to right and each gets a colour: yellow, red, green...

Everything is in the ORIGINAL video's seconds and pixels; the row's ✂ cut only shifts the time when the shot is made.
"""

import json
import os
import subprocess

import numpy as np

COLORS = ["#facc15", "#ef4444", "#22c55e", "#3b82f6", "#a855f7", "#f97316", "#ec4899", "#06b6d4"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_app = None
# on the card when it can (7 s for a 7 s shot; 24 s on the CPU), and let go of it right after (release)
PROVIDERS = ["CUDAExecutionProvider", "CPUExecutionProvider"]


def analyser(models_root):
    """insightface's detector + recogniser."""
    global _app
    if _app is None:
        from insightface.app import FaceAnalysis
        app = FaceAnalysis(name="buffalo_l", root=models_root, allowed_modules=["detection", "recognition", "genderage"],
                           providers=PROVIDERS)
        app.prepare(ctx_id=0 if "CUDAExecutionProvider" in PROVIDERS else -1, det_size=(640, 640), det_thresh=0.45)
        _app = app
    return _app


def release():
    global _app
    _app = None
    import gc
    gc.collect()


def probe(ffmpeg, path):
    """(width, height, fps, seconds) of a video, (w, h, 0, 0) of a picture."""
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", path], capture_output=True, text=True, errors="replace",
                       creationflags=NO_WINDOW)
    import re
    out = r.stderr or ""
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", out)
    if not m:
        raise ValueError("This file has no picture")
    w, h = int(m.group(1)), int(m.group(2))
    f = re.search(r"([\d.]+) fps", out)
    d = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", out)
    secs = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)) if d else 0.0
    return w, h, float(f.group(1)) if f else 0.0, secs


def frames(ffmpeg, path, rate, w, h):
    """The video's frames at `rate` a second (RGB arrays), or the picture once."""
    still = os.path.splitext(path)[1].lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", path]
    cmd += (["-frames:v", "1"] if still else ["-vf", f"fps={rate}"]) + ["-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=NO_WINDOW)
    size = w * h * 3
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.wait()


def _iou(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return inter / (a[2] * a[3] + b[2] * b[3] - inter + 1e-6)


def _unit(v):
    return v / (np.linalg.norm(v) + 1e-9)


def find(path, ffmpeg, models_root, save_dir, prefix, progress=None):
    """Finds the people of the shot. Returns {w, h, seconds, rate, people: [{id, color, boxes, first, last, size,
    thumb}], frame: {t, file}} and writes each person's face (thumb) and the frame the row shows into `save_dir`."""
    from PIL import Image

    w, h, fps, seconds = probe(ffmpeg, path)
    still = seconds <= 0 or os.path.splitext(path)[1].lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
    # about 6 looks a second, at most ~70 in all (a long shot is sampled more thinly)
    rate = 1.0 if still else max(1.0, min(6.0, 70.0 / max(seconds, 0.1)))
    app = analyser(models_root)
    det, rec, ga = app.det_model, app.models["recognition"], app.models.get("genderage")
    from insightface.app.common import Face

    samples = []          # per sample: [(box[x,y,w,h], emb, score)]
    pictures = []         # small copies of a few samples, for the faces' pictures and the row's frame
    for i, img in enumerate(frames(ffmpeg, path, rate, w, h)):
        bgr = np.ascontiguousarray(img[:, :, ::-1])
        bboxes, kpss = det.detect(bgr, max_num=0, metric="default")
        found = []
        for b, k in zip(bboxes, kpss if kpss is not None else [None] * len(bboxes)):
            x0, y0, x1, y1, score = [float(v) for v in b]
            if x1 - x0 < w * 0.025:      # a face in the far crowd: not one of the shot's people
                continue
            face = Face(bbox=b[:4], kps=k, det_score=score)
            rec.get(bgr, face)
            if ga is not None:
                ga.get(bgr, face)   # a man or a woman: the voice a words part starts with
            found.append(([x0, y0, x1 - x0, y1 - y0], _unit(face.normed_embedding.astype(np.float32)), getattr(face, "sex", None)))
        samples.append(found)
        pictures.append(img)
        if progress:
            progress(min(0.95, (i + 1) / max(1.0, seconds * rate + 1)))
    if not samples:
        raise ValueError("Could not read the video")

    # follow the faces: each face goes to the track it looks most like (and was near a moment ago)
    tracks = []
    for i, found in enumerate(samples):
        pairs = []
        for fi, (box, emb, _s) in enumerate(found):
            for ti, tr in enumerate(tracks):
                sim = float(np.dot(emb, tr["emb"]))
                near = _iou(box, tr["box"]) if i - tr["last"] <= 3 else 0.0
                score = sim + 0.35 * near
                if sim > 0.32 or (near > 0.3 and sim > 0.12):
                    pairs.append((score, fi, ti))
        pairs.sort(reverse=True)
        used_f, used_t = set(), set()
        for score, fi, ti in pairs:
            if fi in used_f or ti in used_t:
                continue
            used_f.add(fi)
            used_t.add(ti)
            box, emb, sex = found[fi]
            tr = tracks[ti]
            tr["boxes"][i] = box
            tr["sex"].append(sex)
            tr["embs"].append(emb)
            tr["emb"] = _unit(np.mean(tr["embs"][-12:], axis=0))
            tr["box"], tr["last"] = box, i
        for fi, (box, emb, _s) in enumerate(found):
            if fi not in used_f:
                tracks.append({"boxes": {i: box}, "embs": [emb], "emb": emb, "box": box, "last": i, "sex": [_s]})

    # one face that the tracking split in two (it turned away, or someone passed in front) is one person again
    merged = True
    while merged:
        merged = False
        for a in range(len(tracks)):
            for b in range(a + 1, len(tracks)):
                A, B = tracks[a], tracks[b]
                if set(A["boxes"]) & set(B["boxes"]):
                    continue
                if float(np.dot(_unit(np.mean(A["embs"], 0)), _unit(np.mean(B["embs"], 0)))) > 0.42:
                    A["boxes"].update(B["boxes"])
                    A["embs"] += B["embs"]
                    A["sex"] += B["sex"]
                    del tracks[b]
                    merged = True
                    break
            if merged:
                break

    n = len(samples)
    for tr in tracks:
        tr["size"] = float(np.median([max(bx[2], bx[3]) for bx in tr["boxes"].values()]))
    top = max([tr["size"] for tr in tracks] or [1.0])
    keep = [tr for tr in tracks if len(tr["boxes"]) >= max(1, round(0.18 * n)) and tr["size"] >= 0.33 * top]
    keep = sorted(keep, key=lambda tr: -len(tr["boxes"]))[:len(COLORS)]
    keep.sort(key=lambda tr: np.median([bx[0] + bx[2] / 2 for bx in tr["boxes"].values()]))  # left to right

    os.makedirs(save_dir, exist_ok=True)
    people = []
    for k, tr in enumerate(keep):
        idx = sorted(tr["boxes"])
        boxes = [None] * n
        for i in range(idx[0], idx[-1] + 1):
            if i in tr["boxes"]:
                boxes[i] = [round(v, 1) for v in tr["boxes"][i]]
            else:   # a look where the face was missed: between the two nearest looks it was found in
                a = max(j for j in idx if j < i)
                b = min(j for j in idx if j > i)
                u = (i - a) / (b - a)
                boxes[i] = [round((1 - u) * p + u * q, 1) for p, q in zip(tr["boxes"][a], tr["boxes"][b])]
        best = max(idx, key=lambda i: tr["boxes"][i][2] * tr["boxes"][i][3])
        x, y, bw, bh = tr["boxes"][best]
        pad = 0.35 * max(bw, bh)
        crop = Image.fromarray(pictures[best]).crop((int(max(0, x - pad)), int(max(0, y - pad)),
                                                     int(min(w, x + bw + pad)), int(min(h, y + bh + pad))))
        crop.thumbnail((160, 160))
        thumb = f"{prefix}-p{k + 1}.jpg"
        crop.convert("RGB").save(os.path.join(save_dir, thumb), quality=90)
        votes = [x for x in tr["sex"] if x in ("M", "F")]
        sex = max(("M", "F"), key=votes.count) if votes else None
        people.append({"id": f"p{k + 1}", "color": COLORS[k], "sex": sex, "boxes": boxes, "first": idx[0] / rate,
                       "last": idx[-1] / rate, "size": round(tr["size"], 1), "thumb": thumb})

    # the frame the row shows: the earliest look where the most of the people are seen
    show = max(range(n), key=lambda i: (sum(1 for p in people if p["boxes"][i] is not None), -i)) if people else 0
    frame = f"{prefix}-frame.jpg"
    Image.fromarray(pictures[show]).convert("RGB").save(os.path.join(save_dir, frame), quality=88)
    return {"w": w, "h": h, "fps": fps, "seconds": seconds if not still else 0.0, "rate": rate, "samples": n,
            "people": people, "frame": {"t": show / rate, "file": frame}}


def box_at(person, t, rate):
    """The person's face box at `t` seconds of the original video (between two looks: in between), or the nearest
    box they were seen in when they are not in the picture at that moment."""
    boxes = person["boxes"]
    known = [i for i, b in enumerate(boxes) if b is not None]
    if not known:
        return None
    x = t * rate
    if x <= known[0]:
        return list(boxes[known[0]])
    if x >= known[-1]:
        return list(boxes[known[-1]])
    i = int(np.floor(x))
    a, b = boxes[i], boxes[min(i + 1, len(boxes) - 1)]
    if a is None or b is None:
        return list(a or b)
    u = x - i
    return [(1 - u) * p + u * q for p, q in zip(a, b)]


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)

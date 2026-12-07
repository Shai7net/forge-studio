"""Replace the environment, the part that runs in Forge: the plan of the video (plate, parts, keyframes) and the
keyframes themselves, the new look of the place drawn by FLUX 3 Klein on frames of the video.

Klein edits frame 0 into the new place without the people (a clean plate); a picture of the new place, when given,
goes along as a second reference. Every later keyframe is the one before, carried along the camera track to its
frame (camera.py) and repaired by Klein where the camera now sees past its edges, so the place stays the same place.
Nothing here imports torch at import.
"""

import hashlib
import json
import os
import subprocess

from PIL import Image

KEY_STEPS = 8  # Klein's edit at 8 steps looks like 16 (measured for the first frames, 2026-11-11)
KEY_AREA = 1024 * 1024
STRENGTHS = {
    "Strong: a new place, the layout of the ground stays": 1,
    "Gentle: the same place in a new look (keeps more of the shapes)": 2,
}
DEFAULT_STRENGTH = next(iter(STRENGTHS))

# The wordings that worked on his clip (2026-12-06). The keyframes are the place WITHOUT the people (a clean plate):
# the filmed people go back on top, and a drawn person under them would show around their edges as a ghost.
# Given a second keyframe as a reference, Klein drew that picture again and ignored the frame it was asked to edit,
# so later keyframes are not drawn beside the first: they are the first carried along the camera track and repaired.
CLEAN = ("Edit <Picture 1>. The same photo from the same camera angle, but empty: there are no people in it at all, "
         "everyone is gone and the ground where they stood is visible, as solid and detailed as the ground around it, "
         "with no smoke, steam or mist where they were. {ground} The place changes: {words}")
# (without "no smoke ... where they were", Klein filled the spot a person was taken from with a wisp of smoke; the
# people walk through that spot later and stood in a pale fog)
# Klein moves the horizon down to make room for a dramatic sky unless told where the ground ends (people far away
# then float in the sky): the sentence is chosen by measuring the frame's sky (sky_line).
GROUND_ALL = ("The camera looks down at the ground as in the photo: the ground fills the picture up to near the top "
              "edge exactly as in the photo, the far ground stays at the same height in the picture, and no horizon, "
              "sky or mountains come lower than the top edge.")
GROUND_SKY = ("The ground fills the picture up to exactly the same height as in the photo: the horizon stays about "
              "{pct}% from the top of the picture, and the far ground stays at the same height in the picture.")
WITH_PLACE = (" Take only the look of the place from <Picture 2>: its ground, light, colours and sky; the camera and "
              "the shape of the ground stay as in <Picture 1>.")
REPAIR = ("Edit <Picture 1>. Repair this photo of an empty place: the streaked, stretched and blurred areas near the "
          "edges become sharp natural ground and sky that continue it; keep everything else exactly where it is, "
          "with the same composition; the place runs on past both sides of the picture. {words} No people.")
# a green bush Klein kept from the filmed place (filled from the ground around it and softened in the picture Klein
# gets): the same ground
GROUND_REPAIR = ("Edit <Picture 1>. Repair this photo of an empty place: the soft blurred patches become the same ground "
                 "as around them, sharp and natural; keep everything else exactly where it is, with the same "
                 "composition. {words} No plants, no people.")
# The far distance (a volcano, a skyline, peaks) is not in the words of the clean plate: asked there, Klein composed a
# new view around it (the horizon dropped to a third of the picture). It is drawn afterwards into the haze at the top
# of keyframe 1 only (a masked edit, far_band), so the ground and its people stay where they are.
FAR_MIN = 0.18  # the far distance gets at least the top 18% of the picture
# ... when the camera sees a horizon at all. A camera looking down sees only a thin strip of far land over the ground
# (Klein's clean plate: under 8% of haze or sky above it); forced to 18% there, the far words painted a smooth violet
# mound with a glowing cut-out edge over Klein's own textured ridge, whose outline stayed above it as a second line.
# There the clean plate's own distant ridge stays (the finishing passes take the thin strip as the far distance).
# A camera that films sky (SKY_SEEN of it or more, as the clean prompt's "no sky") sees a horizon whatever Klein
# drew there: trees reaching the top edge of its clean plate measured as no haze at all, and that shot lost the
# volcano it had had.
FAR_SEEN = 0.08
SKY_SEEN = 0.04
# Not an "Edit <Picture 1>. The same photo" prompt, and no reference picture: with either, Klein copied what was
# there (the masked rows came back as the same ridge). The rows below the band hold the picture in place.
FAR = ("Far away at the top of the picture rises the far distance of the place, large, its dark silhouette sharp and "
       "clear against the sky, in focus, not hidden by mist: {far} It stands behind everything else, cut off by the top "
       "edge of the picture where it is too tall to fit.")
LOOK = ("Edit <Picture 1>. The same photo from the same camera angle with the same people in exactly the same poses, "
        "faces and clothes. Only the place changes: {words}")


def _shot_bounds(first, span, max_span):
    """Bounds of nearly equal parts of at most `max_span` frames over `span` (a multiple of 4) from `first`."""
    count = max(1, -(-span // max_span))
    quarters = span // 4
    bounds = [first]
    for j in range(count):
        bounds.append(bounds[-1] + 4 * (quarters // count + (1 if j < quarters % count else 0)))
    return bounds


def plan_parts(plate_frames, max_span=40, cuts=()):
    """The plate is cut to 1 + 4k frames and split into nearly equal parts of at most `max_span` frames (Wan makes
    1 + 4k frames per clip). Returns (frames used, [b0, b1, ...]): keyframes stand on those plate frames.

    cuts: plate frames where a new shot starts (an edited video). No part runs across one: each shot gets parts of
    its own, its first frame a keyframe of its own (drawn anew, not carried), and the two frames either side of a
    cut stand next to each other in the bounds (a part of span 1, see wan_part). A shot whose length is not 1 + 4k
    ends with a short carried part (under 4 frames). A last shot under 5 frames is left out (the video ends before
    it)."""
    n = int(plate_frames)
    cuts = sorted(c for c in set(int(c) for c in (cuts or ())) if 0 < c < n)
    if cuts and n - cuts[-1] < 5:
        n = cuts.pop()  # a flash of a shot at the very end
    if not cuts:
        span = (max(5, n) - 1) // 4 * 4
        return span + 1, _shot_bounds(0, span, max_span)
    bounds = []
    for first, end in zip([0] + cuts, cuts + [n]):
        last = end - 1
        span = (last - first) // 4 * 4
        shot = _shot_bounds(first, span, max_span) if span >= 4 else [first]
        if shot[-1] != last:
            shot.append(last)  # the rest of the shot (1-3 frames): carried, not drawn by Wan
        bounds += shot
    return bounds[-1] + 1, bounds


def wan_part(a, b):
    """Whether Wan draws the part between bounds a and b (1 + 4k frames, k >= 1). The rest - the two frames either
    side of a cut, the end of a shot - come from the prepared plate (the keyframes carried with the camera)."""
    return b - a >= 4 and (b - a) % 4 == 0


def every_for(fps):
    """Plate step: every second frame of a 24-60 fps video (12-30 fps), every frame of a slower one."""
    return 2 if fps >= 23 else 1


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return "ffmpeg"


def frame_at(video, index, fps, start, width, height, target):
    """Frame `index` of the video at its own frame rate from `start`, scaled to width x height, saved as PNG.
    Same filters as the worker's reader, so the keyframe lies exactly on the plate's frame."""
    vf = f"fps=fps={fps}:round=near,setpts=PTS-STARTPTS,scale={width}:{height}:flags=lanczos,select=eq(n\\,{int(index)})"
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error"]
    if start:
        cmd += ["-ss", f"{float(start):.9f}"]
    cmd += ["-i", video, "-vf", vf, "-fps_mode", "passthrough", "-frames:v", "1", target]
    subprocess.run(cmd, capture_output=True, check=True)
    if not os.path.isfile(target):
        raise RuntimeError(f"Could not read frame {index} of the video.")
    return target


def key_size(width, height):
    """Klein's size for a keyframe: the video's shape at about a megapixel, sides a multiple of 16."""
    s = (KEY_AREA / (width * height)) ** 0.5
    return max(16, round(width * s / 16) * 16), max(16, round(height * s / 16) * 16)


def _words(words):
    return (words or "").strip().rstrip(".") + "."


def clean_prompt(words, place_picture=None, sky=None):
    return CLEAN.format(words=_words(words), ground=ground_sentence(sky)) + (WITH_PLACE if place_picture else "")


def sky_line(rgb):
    """How far down the frame the sky reaches (0..1, 0: no sky), from the top: per column, the run of sky-like pixels
    (bright and grey, white or blue) from the top edge; the median over the columns. rgb: uint8 [H, W, 3]."""
    import numpy as np
    f = rgb.astype(np.float32) / 255
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = (mx - mn) / (mx + 1e-4)
    blue = (f[..., 2] >= f[..., 0]) & (f[..., 2] >= f[..., 1] - 0.02)
    sky = (mx > 0.5) & ((sat < 0.18) | (blue & (sat < 0.6)))
    run = np.argmin(np.vstack([sky, np.zeros((1, sky.shape[1]), bool)]), axis=0)
    return float(np.median(run)) / sky.shape[0]


def ground_sentence(sky):
    if sky is None:
        return ""
    if sky < SKY_SEEN:
        return GROUND_ALL
    return GROUND_SKY.format(pct=int(round(sky * 100 / 5) * 5))


def far_prompt(far):
    return FAR.format(far=_words(far))


def far_band(rgb):
    """How far down a keyframe its far haze or sky reaches before the ground starts (0..1 of the height): the rows
    from the top with little detail and no glow. The far distance is drawn only above that line."""
    import cv2
    import numpy as np
    f = cv2.resize(rgb, (256, max(8, int(256 * rgb.shape[0] / rgb.shape[1]))), interpolation=cv2.INTER_AREA)
    f = f.astype(np.float32) / 255
    g = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
    detail = np.abs(g - cv2.GaussianBlur(g, (0, 0), 1.5))
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = (mx - mn) / (mx + 1e-4)
    ground = (detail > 0.025) | ((sat > 0.45) & (mx > 0.4))
    row = cv2.GaussianBlur(ground.mean(axis=1).astype(np.float32)[:, None], (0, 0), 3)[:, 0]
    hit = np.nonzero(row > 0.12)[0]
    return float(hit[0]) / len(row) if len(hit) else 0.0


def repair_prompt(words, sky=None):
    """sky: where the horizon must stay (0..1 from the top; under 0.04: the ground reaches the top edge), when people
    stand up there: Klein's repair above the old top edge otherwise drew a horizon and sky there, and people standing
    on that far ground floated in it."""
    text = REPAIR.format(words=_words(words))
    return text + " " + ground_sentence(sky) if sky is not None else text


def open_top(rgb):
    """The sky of a drawn place: per column, the run of sky-like pixels (brighter than most of the picture and grey,
    white or blue, as sky_line) from the top edge, and the far mountains seen against it. [H, W] bool at the
    picture's size. A person whose feet are inside it stands on nothing. (Measured on Klein's keyframes, before the
    finishing darkens the sky. Smoothness alone did not work: a crust of lava is as smooth as the sky.)"""
    import cv2
    import numpy as np
    h, w = rgb.shape[:2]
    sw, sh = 256, max(8, int(256 * h / w))
    f = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = (mx - mn) / (mx + 1e-4)
    blue = (f[..., 2] >= f[..., 0]) & (f[..., 2] >= f[..., 1] - 0.02)
    bright = mx > max(0.35, float(np.median(mx)) * 1.2)
    sky = (bright & ((sat < 0.25) | (blue & (sat < 0.6)))).astype(np.uint8)
    sky = cv2.morphologyEx(sky, cv2.MORPH_CLOSE, np.ones((5, 3), np.uint8))
    run = np.argmin(np.vstack([sky, np.zeros((1, sw), np.uint8)]), axis=0)
    run[run > 0.55 * sh] = 0  # bright and grey more than halfway down: a snowfield or a pale road, not sky
    keep = np.arange(sh)[:, None] < run[None, :]
    return cv2.resize(keep.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0


def feet_points(masks, min_area=0.0004):
    """Where each person stands: the lowest pixels of each person's mask (a few points, a little below it).
    masks: [N, H, W] bool, one per person. A person cut off by the bottom edge stands below the picture, and a person
    whose feet are over someone else (a child carried) is not on the ground: neither gives points. Returns [N, 2]
    float (x, y)."""
    import numpy as np
    masks = np.asarray(masks, bool).reshape(-1, *np.shape(masks)[-2:])
    n, h, w = masks.shape
    if not n:
        return np.zeros((0, 2), np.float32)
    union = masks.sum(axis=0)
    pts = []
    for m in masks:
        if m.sum() < min_area * h * w:
            continue
        ys, xs = np.nonzero(m)
        bottom = int(ys.max())
        if bottom >= h - 2:
            continue
        low = ys >= bottom - max(2, int(0.03 * (bottom - ys.min() + 1)))
        y = min(h - 1, bottom + max(2, int(0.01 * h)))
        for x in np.linspace(xs[low].min(), xs[low].max(), 5):
            x = int(round(x))
            # under someone else (their mask counted twice there, or another's below the foot): carried
            if union[min(h - 1, bottom), x] > 1 or (union[y, x] > 0 and not m[y, x]):
                continue
            pts.append((x, y))
    return np.array(pts, np.float32).reshape(-1, 2)


class People:
    """The people on a frame, one mask each: YOLO 11 segmentation (the copy in models/yolo). It finds the small
    people far away that a matte model leaves out (RVM keeps only the main figures). None if it is not installed."""

    def __init__(self, path):
        from ultralytics import YOLO
        import torch
        self.model = YOLO(path)
        self.device = 0 if torch.cuda.is_available() else "cpu"

    def __call__(self, rgb):
        import numpy as np
        h, w = rgb.shape[:2]
        r = self.model.predict(np.ascontiguousarray(rgb), classes=[0], conf=0.25, imgsz=max(640, -(-max(h, w) // 32) * 32),
                               device=self.device, verbose=False, retina_masks=True)[0]
        if r.masks is None or not len(r.masks):
            return np.zeros((0, h, w), bool)
        m = r.masks.data.cpu().numpy() > 0.5
        if m.shape[1:] != (h, w):
            import cv2
            m = np.stack([cv2.resize(x.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0 for x in m])
        return m


def people_model(webui_dir):
    import os
    path = os.path.join(webui_dir, "models", "yolo", "yolo11m-seg.pt")
    if not os.path.isfile(path):
        return None
    try:
        return People(path)
    except Exception as e:  # noqa: BLE001 - the keyframes are drawn as before
        print(f"[Video Studio] people finder: {type(e).__name__}: {e}")
        return None


def floating(rgb, points):
    """The share of the feet that stand on nothing in a drawn picture (in the open top: its sky or haze).
    points: [N, 2] (x, y) in the picture's pixels."""
    import numpy as np
    if not len(points):
        return 0.0
    top = open_top(rgb)
    h, w = top.shape
    xs = np.clip(points[:, 0].round().astype(int), 0, w - 1)
    ys = np.clip(points[:, 1].round().astype(int), 0, h - 1)
    return float(top[ys, xs].mean())


def read_frames(video, fps, start, seconds, width, height, every=1):
    """The video's frames at its own rate (the engine's reader: the same filters), every `every`-th, uint8 RGB."""
    import numpy as np
    cmd = [ffmpeg_exe(), "-loglevel", "error"]
    if start:
        cmd += ["-ss", f"{float(start):.9f}"]
    cmd += ["-i", video]
    if seconds:
        cmd += ["-t", f"{float(seconds):.9f}"]
    cmd += ["-vf", f"fps=fps={fps}:round=near,setpts=PTS-STARTPTS,scale={width}:{height}:flags=lanczos",
            "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, height, width, 3)
    return frames[::every].copy()


def fingerprint(*parts):
    h = hashlib.sha1()
    for p in parts:
        if p and isinstance(p, str) and os.path.isfile(p):
            st = os.stat(p)
            h.update(f"{os.path.basename(p)}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8"))
        else:
            h.update(json.dumps(p, sort_keys=True, default=str).encode("utf-8"))
    return h.hexdigest()[:16]


def fit_to(path, width, height, target):
    """A keyframe stretched to exactly the video's size (Klein's size has the same shape to within a pixel or two;
    a crop would move it off the plate)."""
    with Image.open(path) as im:
        im.convert("RGB").resize((width, height), Image.LANCZOS).save(target)
    return target


def green_mask(rgb, min_share=0.0008):
    """Plants a keyframe kept from the filmed place (a bush, grass): green against red and blue (excess green,
    2G - R - B over the brightness - a dark olive bush has a low saturation in HSV but a clear excess green), not
    black. [H, W] bool, small specks dropped, grown a little so its edge goes too."""
    import cv2
    import numpy as np
    f = rgb.astype(np.float32) / 255
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    exg = (2 * g - r - b) / (r + g + b + 0.06)
    m = ((exg > 0.07) & (g > 0.05)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    h, w = m.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(m)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_share * h * w
    m = keep[labels].astype(np.uint8)
    k = max(3, int(w * 0.015)) | 1
    return cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0


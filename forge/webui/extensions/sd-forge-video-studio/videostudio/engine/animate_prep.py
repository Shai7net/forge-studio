"""Character replacement, part 1: what Wan 2.2 Animate needs from the driving video, made before the model loads.

Follows the official replacement preprocessing (Wan-Video/Wan2.2 wan/modules/animate/preprocess, Apache-2.0):
  - frames at the job's frame rate, scaled to the job's size
  - one person's 133 whole-body keypoints per frame (DWPose here: the same COCO-WholeBody layout as the official
    ViTPose), tracked from the person chosen on the first frame
  - the skeleton picture (the official AAPose drawing) and a 512 x 512 face crop per frame
  - the person's mask (SAM 2.1 prompted with the person's body points on key frames), grown by a 7 x 7 dilation
    three times and filled to a w_len x h_len grid (1 x 1, the official setting, is the whole box), and the
    background = the frame with the mask blacked out
The official tool is for one-person videos; here the person is chosen and tracked, and the other people's bodies
are given to SAM as points that are not the person.
"""

import os
import subprocess

import cv2
import numpy as np
import torch

from .animate_draw import aug_mask, draw_pose, face_box

BODY_POINTS = [0, 1, 2, 5, 8, 11, 10, 13]  # nose, neck, shoulders, hips, ankles in Wan's 20-point body order
SAM_WINDOW = 200  # frames tracked per SAM session (the official uses 400; 200 keeps the session on an 8 GB card)


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def video_size(path):
    cap = cv2.VideoCapture(path)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    if not w or not h:
        raise RuntimeError(f"Cannot read the video {path}")
    return w, h, fps, count


def read_frames(path, width, height, fps, start=0.0, seconds=None):
    """RGB uint8 [N, H, W, 3] at `fps`, scaled to width x height."""
    cmd = [ffmpeg_exe(), "-loglevel", "error"]
    if start:
        cmd += ["-ss", f"{float(start):.9f}"]
    cmd += ["-i", path]
    if seconds:
        cmd += ["-t", f"{float(seconds):.9f}"]
    # Resample timestamps before pose, masks and model inference; never reinterpret the source frame count.
    cmd += ["-vf", f"fps=fps={fps}:round=near,setpts=PTS-STARTPTS,scale={width}:{height}:flags=lanczos",
            "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, height, width, 3)
    if not len(frames):
        raise RuntimeError("The video gave no frames (check the start time).")
    return frames


class Pose:
    """DWPose with onnxruntime: CUDA when it loads, else the CPU."""

    def __init__(self, det_path, pose_path, gpu=True):
        import onnxruntime as ort
        providers = ["CPUExecutionProvider"]
        if gpu and "CUDAExecutionProvider" in ort.get_available_providers():
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        self.det = ort.InferenceSession(det_path, opts, providers=providers)
        self.pose = ort.InferenceSession(pose_path, opts, providers=providers)
        self.on_gpu = "CUDAExecutionProvider" in self.det.get_providers()

    def __call__(self, frame):
        """Every person in an RGB frame: boxes [n, 4] (x1, y1, x2, y2) and keypoints [n, 133, 3] in pixels."""
        from .dwpose.cv_ox_det import inference_detector
        from .dwpose.cv_ox_pose import inference_pose
        boxes = inference_detector(self.det, frame)
        if boxes is None or len(boxes) == 0:
            return np.zeros((0, 4)), np.zeros((0, 133, 3))
        kps, scores = inference_pose(self.pose, boxes, frame)
        return np.asarray(boxes, dtype=np.float32), np.concatenate([kps, scores[..., None]], axis=-1)


def people(pose, frame):
    """People on a frame, numbered left to right: [(box, keypoints)]."""
    boxes, kps = pose(frame)
    order = np.argsort((boxes[:, 0] + boxes[:, 2]) / 2) if len(boxes) else []
    return [(boxes[i], kps[i]) for i in order]


def mark_people(frame, found):
    """The frame with each person's box and number drawn on it (for choosing who is replaced)."""
    out = frame.copy()
    for i, (box, _) in enumerate(found):
        x1, y1, x2, y2 = [int(v) for v in box]
        cv2.rectangle(out, (x1, y1), (x2, y2), (255, 210, 0), 3)
        size = max(0.8, (y2 - y1) / 250)
        cv2.putText(out, str(i + 1), (x1 + 6, y1 + int(34 * size)), cv2.FONT_HERSHEY_SIMPLEX, size, (0, 0, 0), 6)
        cv2.putText(out, str(i + 1), (x1 + 6, y1 + int(34 * size)), cv2.FONT_HERSHEY_SIMPLEX, size, (255, 210, 0), 2)
    return out


def detect_all(pose, frames, report):
    """Everyone on every frame: [(boxes, keypoints)]."""
    found = []
    for n, frame in enumerate(frames):
        found.append(pose(frame))
        if n % 8 == 0:
            report("prepare", 0.05 + 0.3 * n / len(frames), note=f"finding the people: frame {n + 1}/{len(frames)}")
    return found


def first_choice(found, pick):
    """The chosen person on the first frame (numbered from the left) and everyone else there."""
    boxes, kps = found[0]
    if not len(boxes):
        raise RuntimeError("No person was found on the first frame of the video.")
    order = list(np.argsort((boxes[:, 0] + boxes[:, 2]) / 2))
    chosen = order[min(max(0, int(pick)), len(order) - 1)]
    return kps[chosen], [kps[i] for i in order if i != chosen]


def follow(found, cut, start_kps, threshold):
    """The person's keypoints on every frame: the detection whose body points lie inside SAM's cut of them.
    Boxes cannot tell two dancers apart when they cross (the box overlap jumped to the partner, 2026-10-25); SAM
    follows the person by how they look. A frame where nobody fits keeps the last pose."""
    h, w = cut.shape[1:3]
    chosen, others, lost, last = [], [], 0, start_kps
    for (boxes, kps), m in zip(found, cut):
        best, best_score = None, 0.3  # share of the body points inside the cut
        for i, k in enumerate(kps):
            body = k[:17]
            ok = body[:, 2] >= threshold
            if ok.sum() < 3:
                continue
            xs = np.clip(body[ok, 0].astype(int), 0, w - 1)
            ys = np.clip(body[ok, 1].astype(int), 0, h - 1)
            score = float(m[ys, xs].mean())
            if score > best_score:
                best, best_score = i, score
        if best is None:
            lost += 1
        else:
            last = kps[best]
        chosen.append(last.copy())
        others.append([kps[i] for i in range(len(kps)) if i != best])
    return np.stack(chosen), others, lost


def faces(frames, kps):
    """512 x 512 face crops; a frame whose face points are weak (turned away) keeps the last good box."""
    h, w = frames.shape[1:3]
    out = np.zeros((len(frames), 512, 512, 3), np.uint8)
    last = None
    for i, (frame, k) in enumerate(zip(frames, kps)):
        if k[23:91, 2].mean() > 0.3 or last is None:
            box = face_box(k, 1.3, h, w)
            if box[1] - box[0] > 4 and box[3] - box[2] > 4:
                last = box
        if last is None:
            continue
        x1, x2, y1, y2 = last
        out[i] = cv2.resize(frame[y1:y2, x1:x2], (512, 512))
    return out


def skeletons(kps, height, width, threshold):
    out = np.zeros((len(kps), height, width, 3), np.uint8)
    for i, k in enumerate(kps):
        draw_pose(out[i], k, threshold)
    return out


def _body_points(k, threshold, w, h):
    from .animate_draw import split_kp2ds_for_aa
    body = split_kp2ds_for_aa(k)[0]
    pts = [body[i] for i in BODY_POINTS]
    return [[float(p[0]), float(p[1])] for p in pts if p[2] >= threshold and 0 <= p[0] < w and 0 <= p[1] < h]


def masks(frames, kps, others, sam_dir, device, threshold, report):
    """SAM 2.1 masks of one person through the video: prompted with their body points on the first frame (and the
    other people's as 'not this'), then tracked by SAM itself; each later window starts on the previous one's last
    frame, prompted with its mask."""
    h, w = frames.shape[1:3]
    pos = _body_points(kps, threshold, w, h)
    if not pos:
        raise RuntimeError("The chosen person's body is not clear on the first frame: try another start time.")
    neg = [p for other in others for p in _body_points(other, threshold, w, h)]
    return sam_follow(frames, pos, neg, sam_dir, device, report)


def sam_follow(frames, pos, neg, sam_dir, device, report, what="the person", first=None):
    """[N, H, W] uint8: what lies under the points `pos` (and not under `neg`) on the first frame, or under the mask
    `first`, on every frame."""
    from transformers import Sam2VideoModel, Sam2VideoProcessor
    n, h, w = frames.shape[:3]
    dtype = torch.bfloat16 if device.type == "cuda" else torch.float32
    model = Sam2VideoModel.from_pretrained(sam_dir, dtype=dtype).to(device).eval()
    processor = Sam2VideoProcessor.from_pretrained(sam_dir)
    out = np.zeros((n, h, w), np.uint8)
    start = 0
    while True:
        part = frames[start:start + SAM_WINDOW]
        # the frames are resized and normalized on the CPU: on the card a 200-frame window took 2.3 GB in one tensor
        # and a 10-second video ran out of memory before tracking began (2026-11-16)
        session = processor.init_video_session(video=list(part), inference_device=device, video_storage_device="cpu",
                                               processing_device="cpu", dtype=dtype)
        if start == 0 and first is None:
            processor.add_inputs_to_inference_session(inference_session=session, frame_idx=0, obj_ids=1,
                                                      input_points=[[pos + neg]],
                                                      input_labels=[[[1] * len(pos) + [0] * len(neg)]])
        else:
            processor.add_inputs_to_inference_session(inference_session=session, frame_idx=0, obj_ids=1,
                                                      input_masks=out[start] > 0 if start else np.asarray(first) > 0)
        model(inference_session=session, frame_idx=0)
        for output in model.propagate_in_video_iterator(session, start_frame_idx=0):
            m = processor.post_process_masks([output.pred_masks], original_sizes=[[h, w]], binarize=True)[0]
            out[start + output.frame_idx] = m[0, 0].cpu().numpy().astype(np.uint8)
            if output.frame_idx % 8 == 0:
                report("prepare", 0.35 + 0.5 * (start + output.frame_idx) / n,
                       note=f"following {what}: frame {start + output.frame_idx + 1}/{n}")
        del session
        if start + len(part) >= n:
            break
        start += len(part) - 1
    del model
    if device.type == "cuda":
        torch.cuda.empty_cache()
    return out


def cut_out(image, pose, sam_dir, device, pick=0, background=255, margin=0.06):
    """One person from a picture of several: SAM's cut of person `pick` (numbered from the left) on a plain
    background, cropped to them with a margin. Wan Animate takes ONE character per picture: given two men in one
    picture it blended them (2026-10-25). Returns (RGB uint8, number of people in the picture)."""
    frame = np.asarray(image.convert("RGB"))
    found = people(pose, frame)
    if not found:
        return frame, 0
    pick = min(max(0, int(pick)), len(found) - 1)
    others = [k for i, (_, k) in enumerate(found) if i != pick]
    mask = masks(frame[None], found[pick][1], others, sam_dir, device, 0.3, lambda *a, **k: None)[0]
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))  # small holes where two people touch
    mask = whole_figure(image, mask)
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
    out = np.where(mask[..., None] > 0, frame, np.uint8(background))
    ys, xs = np.nonzero(mask)
    if len(xs):
        h, w = mask.shape
        mx, my = int((xs.max() - xs.min()) * margin) + 4, int((ys.max() - ys.min()) * margin) + 4
        out = out[max(0, ys.min() - my):min(h, ys.max() + my + 1), max(0, xs.min() - mx):min(w, xs.max() + mx + 1)]
    return np.ascontiguousarray(out), len(found)


def whole_figure(image, mask):
    """SAM's cut of one person, made whole. Prompted with body points, SAM left holes inside a figure (a purple
    hoodie, a trouser pocket) and dropped white sneakers on a light backdrop; on white those holes became white
    cloth that Wan Animate drew as a flapping sheet beside the dancer (2026-11-11). Holes are filled, and on a plain
    backdrop the person is BiRefNet's figure that SAM's cut lies on (BiRefNet keeps the whole silhouette; separate
    people are separate figures), joined with SAM's cut."""
    from scipy import ndimage
    from .. import WEBUI_DIR, sheets
    mask = ndimage.binary_fill_holes(mask > 0).astype(np.uint8)
    matte = sheets.matte_file(os.path.join(WEBUI_DIR, "models"))
    if not matte or not mask.any():
        return mask
    small, _ = sheets._small(image)
    if not sheets.plain_backdrop(small):
        return mask
    figure = sheets.birefnet_mask(image, matte)
    figure = cv2.resize(figure.astype(np.uint8), (mask.shape[1], mask.shape[0]), interpolation=cv2.INTER_NEAREST)
    labels, count = ndimage.label(ndimage.binary_fill_holes(figure))
    if not count:
        return mask
    overlap = np.bincount(labels[mask > 0], minlength=count + 1)
    overlap[0] = 0
    best = int(overlap.argmax())
    piece = labels == best
    # the figure must be this person (most of it under SAM's cut), not two people who touch
    if overlap[best] < 0.6 * mask.sum() or piece.sum() > 1.8 * mask.sum():
        return mask
    return (piece | (mask > 0)).astype(np.uint8)


def character_picture(job, device, report):
    """The character picture the model gets: as given when it shows one person, else the chosen person
    (`character_person`, numbered from the left) cut out onto white."""
    from PIL import Image
    from .. import WEBUI_DIR, sheets
    path = job["character_image"]
    # A turnaround is one identity, not a group. SAM's negative points on all the
    # other views can erase the chosen body and leave disconnected face fragments.
    views = sheets.split(path, sheets.matte_file(os.path.join(WEBUI_DIR, "models")))
    if views:
        folder = job.get("work_dir") or job["output_dir"]
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, "character-front.png")
        views[0][1].save(target)
        for name, picture in views[1:]:
            if name == "close-up":
                job["character_face"] = os.path.join(folder, "character-face.png")
                picture.save(job["character_face"])
        job["character_sheet"] = True
        report("prepare", 0.0, note="Character sheet: using the complete front view, not the repeated faces",
               preview=target)
        return target
    with Image.open(path) as im:
        image = im.convert("RGB")
    pose = Pose(job["pose_detector"], job["pose_model"], gpu=device.type == "cuda")
    count = len(people(pose, np.asarray(image)))
    pick = job.get("character_person")
    if count <= 1 and not pick:
        return path
    report("prepare", 0.0, note=f"the picture shows {count} people: cutting out number {int(pick or 0) + 1}")
    out, _ = cut_out(image, pose, job["sam_model"], device, int(pick or 0),
                     background=int(job.get("character_background", 255)))
    target = os.path.join(job.get("work_dir") or job["output_dir"], "character-cut.png")
    Image.fromarray(out).save(target)
    if device.type == "cuda":
        torch.cuda.empty_cache()
    return target


def grow(mask, iterations=3, k=7, w_len=1, h_len=1):
    if iterations > 0:
        mask = cv2.dilate(mask, np.ones((k, k), np.uint8), iterations=iterations)
    return aug_mask(mask, w_len, h_len)


LIMBS = ((5, 7), (7, 9), (6, 8), (8, 10), (11, 13), (13, 15), (12, 14), (14, 16), (5, 6), (11, 12), (5, 11), (6, 12),
         (15, 17), (15, 19), (16, 20), (16, 22), (0, 5), (0, 6))  # COCO-WholeBody: arms, legs, trunk, feet, neck


def edit_outline(person, kps, threshold=0.4, reach=2):
    """The area of one person for a model that draws someone else there: SAM's outline, their skeleton as thick as a
    body, and the frames right before and after. SAM alone lost a dark leg beside a dark coat for a second, and the new
    coat stopped in the middle where the old leg was still filmed (2026-12-12)."""
    import cv2
    out = (np.asarray(person) > 0).astype(np.uint8)
    size = [float(np.linalg.norm((k[5, :2] + k[6, :2]) / 2 - (k[11, :2] + k[12, :2]) / 2)) for k in kps
            if min(k[[5, 6, 11, 12], 2]) >= threshold]
    if size:
        thick = max(3, int(0.30 * np.median(size)))
        for m, k in zip(out, kps):
            # a frame where the person was not found holds the last pose: only a skeleton on the outline counts
            seen = k[:17][k[:17, 2] >= threshold, :2].astype(int)
            inside = [m[y, x] for x, y in seen if 0 <= x < m.shape[1] and 0 <= y < m.shape[0]]
            if not inside or np.mean(inside) < 0.3:
                continue
            for a, b in LIMBS:
                if k[a, 2] >= threshold and k[b, 2] >= threshold:
                    cv2.line(m, tuple(int(v) for v in k[a, :2]), tuple(int(v) for v in k[b, :2]), 1, thick)
    return np.stack([out[max(0, i - reach):i + reach + 1].max(axis=0) for i in range(len(out))])


def paint_points(paint, count=6):
    """Points well inside what the user painted, spread over it: [[x, y], ...]."""
    import cv2
    inside = cv2.distanceTransform((np.asarray(paint) > 0).astype(np.uint8), cv2.DIST_L2, 5)
    points, best = [], float(inside.max())
    while len(points) < count and inside.max() >= max(1.0, 0.35 * best):
        y, x = np.unravel_index(int(inside.argmax()), inside.shape)
        points.append([float(x), float(y)])
        cv2.circle(inside, (int(x), int(y)), max(2, int(1.2 * inside[y, x])), 0, -1)
    return points


def stick(frames, paint):
    """[N, H, W] uint8: a painted area that moves with what it was painted on (the wall, a hand, a moving car): the
    corners inside it are followed from frame to frame, and the area shifts, turns and grows with them."""
    import cv2
    h, w = frames.shape[1:3]
    gray = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in frames]
    out, M = [(np.asarray(paint) > 0).astype(np.uint8)], np.eye(3)
    for before, now in zip(gray, gray[1:]):
        step, area = None, cv2.dilate(out[-1], np.ones((9, 9), np.uint8))
        points = cv2.goodFeaturesToTrack(before, 300, 0.005, 5, mask=area * 255)
        if points is not None and len(points) >= 6:
            moved, ok, _ = cv2.calcOpticalFlowPyrLK(before, now, points, None, winSize=(21, 21), maxLevel=3)
            back, ok2, _ = cv2.calcOpticalFlowPyrLK(now, before, moved, None, winSize=(21, 21), maxLevel=3)
            good = (ok[:, 0] == 1) & (ok2[:, 0] == 1) & (np.linalg.norm(back - points, axis=2)[:, 0] < 1.0)
            if good.sum() >= 6:
                step, _ = cv2.estimateAffinePartial2D(points[good], moved[good], method=cv2.RANSAC,
                                                      ransacReprojThreshold=2.0)
        if step is not None and 0.8 < np.hypot(step[0, 0], step[1, 0]) < 1.25:
            M = np.vstack([step, [0, 0, 1]]) @ M
        out.append(cv2.warpAffine(out[0], M[:2], (w, h), flags=cv2.INTER_NEAREST))
    return np.stack(out)


def without(frames, area, small=256):
    """The frames with the area filled from what is around it (soft, no detail), for a model that should not see what
    was there: shown the lamp it was asked to remove, it drew the lamp again."""
    import cv2
    h, w = frames.shape[1:3]
    scale, out = min(1.0, small / min(h, w)), frames.copy()
    size, grow = (max(8, round(w * scale)), max(8, round(h * scale))), max(3, round(0.02 * min(h, w)))
    for i in np.flatnonzero(area.any(axis=(1, 2))):
        hole = cv2.dilate(area[i], cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1)))
        tiny = cv2.resize(frames[i], size, interpolation=cv2.INTER_AREA)
        tiny = cv2.inpaint(tiny, cv2.resize(hole, size, interpolation=cv2.INTER_NEAREST), 5, cv2.INPAINT_TELEA)
        soft = cv2.GaussianBlur(hole.astype(np.float32), (0, 0), grow / 2)[..., None]
        fill = cv2.resize(tiny, (w, h), interpolation=cv2.INTER_CUBIC)
        out[i] = np.clip(frames[i] * (1 - soft) + fill * soft + 0.5, 0, 255).astype(np.uint8)
    return out


def object_choices(frame, paint, sam_dir, device):
    """What SAM 2.1 sees under the paint, from small to large: [(mask, score)]. One stroke down a coat can mean its
    left half, the coat, or the woman who wears it (2026-12-12: the half was replaced)."""
    from PIL import Image
    from transformers import Sam2Model, Sam2Processor
    from transformers.utils import logging
    logging.set_verbosity_error()   # "a model of type sam2_video": the picture part of the same weights
    points, h, w = paint_points(paint), *frame.shape[:2]
    processor, model = Sam2Processor.from_pretrained(sam_dir), Sam2Model.from_pretrained(sam_dir).to(device).eval()
    inputs = processor(images=Image.fromarray(frame), input_points=[[points]], input_labels=[[[1] * len(points)]],
                       return_tensors="pt").to(device)
    with torch.no_grad():
        out = model(**inputs, multimask_output=True)
    masks = processor.post_process_masks(out.pred_masks.float().cpu(), [[h, w]])[0][0].numpy() > 0
    scores, found = out.iou_scores[0, 0].float().cpu().numpy(), []
    del model
    if device.type == "cuda":
        torch.cuda.empty_cache()
    for i in np.argsort(masks.sum(axis=(1, 2))):
        mask = masks[i]
        if mask[paint > 0].mean() < 0.6:
            continue    # not what was painted
        if found and (mask & found[-1][0]).sum() / (mask | found[-1][0]).sum() > 0.9:
            if scores[i] > found[-1][1]:
                found[-1] = (mask, float(scores[i]))
            continue    # the same thing again
        found.append((mask, float(scores[i])))
    return found


def object_choice(found, paint):
    """Which of object_choices() is meant, 0-based, when the user did not say: the middle one of three (a part, the
    thing, what it belongs to); of two, the one that fits the paint, which a stroke never fills. None: none of them."""
    if not found:
        return None
    if len(found) == 3:
        return 1 if found[1][1] >= 0.5 else int(np.argmax([score for _, score in found]))
    if len(found) == 2:
        filled = [(paint > 0)[mask].mean() for mask, _ in found]
        return 0 if found[0][1] >= found[1][1] - 0.15 or filled[0] > 0.5 else 1
    return 0


def object_area(frames, paint, action, sam_dir, device, report, take="auto"):
    """Where the object of an edit is on every frame. `add`: the painted place. `replace` and `remove`: the thing
    under the paint, cut out and followed by SAM 2.1. `take`: which of object_choices() ("1", "2", "3"), "auto", or
    "paint" for the painted area itself, moving with what is under it."""
    paint = (np.asarray(paint) > 0).astype(np.uint8)
    if not paint.any():
        raise RuntimeError("Nothing is marked: paint over the object (or over the place for a new one) on the frame.")
    if action == "add" or take == "paint":
        report("prepare", 0.4, note="the marked place moves with what is under it")
        return stick(frames, paint)
    found = object_choices(frames[0], paint, sam_dir, device)
    pick = min(int(take), len(found)) - 1 if take.isdigit() and found else object_choice(found, paint)
    if pick is None:
        report("prepare", 0.8, note="the object is not clear on its own: using the painted area")
        return stick(frames, paint)
    area = sam_follow(frames, [], [], sam_dir, device, report, "the object", first=found[pick][0])
    return np.stack([area[max(0, i - 1):i + 2].max(axis=0) for i in range(len(area))])


def face_area(kps, shape, threshold=0.5):
    """[N, H, W] uint8, 1 on every face: the hull of its 68 points, a little wider. kps: {frame: everyone's points}."""
    import cv2
    out, read = np.zeros(shape, np.uint8), sorted(kps)
    for i in range(shape[0] if read else 0):
        for k in kps[min(read, key=lambda r: abs(r - i))]:
            points = k[23:91][k[23:91, 2] >= threshold, :2]
            if len(points) < 20:
                continue
            middle = points.mean(0)
            hull = cv2.convexHull((middle + (points - middle) * 1.15).astype(np.int32))
            cv2.fillConvexPoly(out[i], hull, 1)
    return out


def other_faces(face, paint, share=0.25):
    """`face` (face_area) when no face is what was painted over, else nothing: a new coat leaves the face above it as
    filmed, glasses or a mask have to draw on it."""
    import cv2
    count, labels = cv2.connectedComponents(face[0])
    for i in range(1, count):
        if paint[labels == i].mean() > share:
            return np.zeros_like(face)
    return face


def preview(path, frames, pose, mask, fps):
    """Side by side for checking the preparation: the video with the mask tinted, and the skeleton."""
    tint = frames.copy()
    tint[mask > 0] = (tint[mask > 0] * 0.45 + np.array([255, 60, 60]) * 0.55).astype(np.uint8)
    both = np.concatenate([tint, np.maximum(pose, (frames * 0.25).astype(np.uint8))], axis=2)
    h, w = both.shape[1:3]
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p", path]
    subprocess.run(cmd, input=both.tobytes(), capture_output=True, check=True)


def prepare(job, device, report):
    """Returns frames, pose pictures, face crops, background and mask (all uint8, N frames) for the job."""
    width, height, fps = int(job["width"]), int(job["height"]), int(job.get("fps", 16))
    report("prepare", 0.0, note=f"resampling the source video to {fps} fps before motion analysis")
    frames = read_frames(job["driving_video"], width, height, fps, job.get("start", 0.0), job.get("seconds"))
    threshold = float(job.get("pose_threshold", 0.4))
    pose = Pose(job["pose_detector"], job["pose_model"], gpu=device.type == "cuda")
    found = detect_all(pose, frames, report)
    del pose
    start_kps, start_others = first_choice(found, int(job.get("person", 0)))
    raw = masks(frames, start_kps, start_others, job["sam_model"], device, threshold, report)
    kps, _, lost = follow(found, raw, start_kps, threshold)
    report("prepare", 0.9, note=f"{len(frames)} frames; the person's pose was not found on {lost}")
    face = faces(frames, kps)
    skel = skeletons(kps, height, width, threshold)
    shape = job.get("mask_shape", "box")
    w_len, h_len = (1, 1) if shape == "box" else (10, 20)
    grown = np.stack([grow(m, int(job.get("mask_grow", 3)), 7, w_len, h_len) for m in raw])
    # Wan's VAE packs four frames into one latent frame, so a person who moves fast (a skirt in a turn) leaves parts of
    # themselves in the background latent of the neighbouring frames, which the model drew as white smoke
    # (2026-10-25). Each frame's area covers its neighbours' too.
    reach = int(job.get("mask_time", 2))
    if reach > 0:
        grown = np.stack([grown[max(0, i - reach):i + reach + 1].max(axis=0) for i in range(len(grown))])
    bg = frames * (1 - grown[..., None])
    # (Filling this black area with the room behind - a background plate of a static camera - was tried on
    # 2026-11-11: the model then copied the plate and drew no one there. The black area is what says "draw here".)
    if job.get("work_dir"):
        path = os.path.join(job["work_dir"], "prepared.mp4")
        try:
            preview(path, frames, skel, grown, fps)
            report("prepare", 1.0, note="prepared", prepared=path)
        except Exception as e:
            report("prepare", 1.0, note=f"prepared (no preview: {e})")
    return {"frames": frames, "pose": skel, "face": face, "bg": bg, "mask": grown, "fps": fps, "lost": lost,
            "person": raw, "kps": kps}


# ---------------------------------------------------------------------- which way a person faces

def facing(k, threshold=0.4):
    """Which way one person (133 keypoints [x, y, score], COCO-WholeBody) faces in the picture: "front", "back",
    "left" or "right" (a profile, toward that side of the picture), or None when the body is not found. The
    shoulders' width against the torso's length tells a profile; the face's points tell the front from the back."""
    k = np.asarray(k, dtype=np.float32)
    if k.ndim != 2 or len(k) < 13:
        return None
    seen = k[:, 2] > threshold
    if not (seen[5] and seen[6]):
        return None
    ls, rs = k[5, :2], k[6, :2]
    mid = (ls + rs) / 2
    if seen[11] and seen[12]:
        torso = float(np.linalg.norm((k[11, :2] + k[12, :2]) / 2 - mid))
    else:
        torso = 2.2 * float(np.linalg.norm(ls - rs))
    if torso < 1:
        return None
    width = float(ls[0] - rs[0])  # the left shoulder on the picture's right: facing the camera
    face = seen[0] and (seen[1] or seen[2])
    if abs(width) / torso < 0.22:
        if seen[0]:
            return "left" if k[0, 0] < mid[0] else "right"
        if seen[3] != seen[4]:  # one ear: the face turned away from it
            return "right" if seen[3] else "left"
        return None
    if not face:
        return "back"
    return "front" if width > 0 else "back"


def facings(kps, plan, threshold=0.4):
    """The way the person faces most in each part of the video ((first frame, length) per part): a list. A part
    where the body is not found keeps the way of the part before it."""
    from collections import Counter
    out = []
    for s0, length in plan:
        votes = Counter(f for f in (facing(k, threshold) for k in kps[s0:s0 + length]) if f)
        out.append(votes.most_common(1)[0][0] if votes else (out[-1] if out else "front"))
    return out


def picture_facing(path, job, device):
    """Which way the one person of a picture faces (facing()), or None."""
    from PIL import Image
    with Image.open(path) as im:
        frame = np.asarray(im.convert("RGB"))
    pose = Pose(job["pose_detector"], job["pose_model"], gpu=device.type == "cuda")
    found = people(pose, frame)
    if not found:
        return None
    biggest = max(found, key=lambda f: (f[0][2] - f[0][0]) * (f[0][3] - f[0][1]))
    return facing(biggest[1], float(job.get("pose_threshold", 0.4)))


def view_for(direction, views, job, device, folder, cache):
    """The character's picture for a part where the person faces `direction`: {"front", "side", "back"} in `views`
    (paths, from Characters' drawn views); a profile is mirrored when the character's side view faces the other
    way. Returns a path (`cache` keeps the side view's own facing and the mirrored copy)."""
    from PIL import Image, ImageOps
    if direction == "back" and views.get("back"):
        return views["back"]
    if direction in ("left", "right") and views.get("side"):
        if "side_facing" not in cache:
            cache["side_facing"] = picture_facing(views["side"], job, device) or "left"
        if cache["side_facing"] == direction:
            return views["side"]
        if "side_mirrored" not in cache:
            os.makedirs(folder, exist_ok=True)
            target = os.path.join(folder, "character-side-mirrored.png")
            with Image.open(views["side"]) as im:
                ImageOps.mirror(im.convert("RGB")).save(target)
            cache["side_mirrored"] = target
        return cache["side_mirrored"]
    return views.get("front") or job["character_image"]

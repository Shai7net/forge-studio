"""Replace the environment: the people of a video stay exactly as filmed, the place around them is drawn anew.

The VFX way of doing it (a camera track, a clean plate, a matte, a comp), each step with a model that fits 8 GB:
  1. keyframes  (made in Forge before this job) the new place WITHOUT the people on a frame every ~5 s: FLUX 3
                Klein edits frame 0 ("the same photo, empty, the place is now ..."); every later keyframe is the one
                before carried along the camera track to its frame and repaired by Klein (the edges the camera now
                sees), so the lava stays where it was. They arrive as `keyframes` [{index, path}] on plate frames,
                with the camera track (`track`: homographies between plate frames, camera.py).
  2. matte      the people on every frame: DWPose finds them, SAM 2.1 follows each one as its own object (a person
                who walks in later starts a new tracking window there), and RVM adds what they carry or wear near
                them (a backpack SAM's body points left out).
  3. the place  the prepared plate is the keyframes carried along the camera track to every frame between them;
                Wan 2.2 I2V draws each stretch as a first+last clip between its keyframes, started from that plate
                noised to the chosen strength, so it moves with the filmed camera and comes alive (lava flowing,
                smoke). The plate is every second frame of a 24-60 fps video; FILM draws the frames between, so each
                drawn frame has a filmed frame under it. Every expert loads once and samples every part.
  4. comp       the filmed people over the clean place (comp.py): matched to its blacks and light level, lit warm
                from below and from its glowing areas with a rim, a light wrap on the edges and a soft contact
                shadow. Around it the finishing passes (look.py): on the plate, stones under every planted foot, the
                lava's crust and flow, the glow lighting the ground, haze, heat shimmer and embers; over the whole
                comp, one grade (bloom, curve, grain, vignette) so the layers sit together.
The video's own sound is put back under the result.
"""

import json
import os

import cv2
import numpy as np
import torch

from . import attention as attn
from . import wan as wan_mod
from .ops import INT8, BlockStreamer
from .pipeline import (activation_reserve_gb, build_condition, encode_prompts, finish, free_memory,
                       load_expert, plan_resident, preview_png, sigmas_for, start, write_outputs)
from .vae import DECODE_BYTES_PER_PIXEL, ENCODE_BYTES_PER_PIXEL, WanVAE, auto_tile
from .. import camera, comp, look
from ..places import plan_parts, wan_part

SAM_WINDOW = 160  # frames per SAM 2 session at the video's own frame rate (memory grows with the window)
NEW_PERSON_SHARE = 0.3  # a detection with fewer of its body points inside the people already followed is new


# ----------------------------------------------------------------------------------------------- 2. the people

def _body(k, threshold, w, h):
    body = k[:17]
    ok = (body[:, 2] >= threshold) & (body[:, 0] >= 0) & (body[:, 0] < w) & (body[:, 1] >= 0) & (body[:, 1] < h)
    return [[float(x), float(y)] for x, y, _ in body[ok]]


def _candidates(found, threshold, w, h, min_height):
    """People clear enough to follow: at least four body points and a box taller than `min_height` pixels."""
    boxes, kps = found
    out = []
    for box, k in zip(boxes, kps):
        pts = _body(k, threshold, w, h)
        if len(pts) >= 4 and box[3] - box[1] >= min_height:
            out.append(pts)
    return out


def _sitting(kps, threshold, h):
    """(hip point, torso length) of everyone who sits: hips, knees and shoulders seen, the thighs near level."""
    out = []
    for k in kps:
        b = np.asarray(k)[:17]
        pick = lambda ids: [b[i, :2] for i in ids if b[i, 2] >= threshold]  # noqa: E731
        hips, knees, shoulders = pick((11, 12)), pick((13, 14)), pick((5, 6))
        if not hips or not knees or not shoulders:
            continue
        hip, knee, sh = np.mean(hips, 0), np.mean(knees, 0), np.mean(shoulders, 0)
        torso = float(hip[1] - sh[1])
        if torso > 0.04 * h and float(knee[1] - hip[1]) < 0.45 * torso:
            out.append((hip, torso))
    return out


def _one_frame_masks(model, processor, frame, prompts, device, dtype, h, w):
    """SAM 2.1 on one picture: a mask [H, W] bool per prompt (a list of points)."""
    session = processor.init_video_session(video=[frame], inference_device=device, video_storage_device="cpu",
                                           processing_device="cpu", dtype=dtype)
    output = None
    for oid, pts in enumerate(prompts, 1):
        processor.add_inputs_to_inference_session(inference_session=session, frame_idx=0, obj_ids=oid,
                                                  input_points=[[pts]], input_labels=[[[1] * len(pts)]])
        output = model(inference_session=session, frame_idx=0)
    m = processor.post_process_masks([output.pred_masks], original_sizes=[[h, w]], binarize=True)[0]
    return [x for x in m[:, 0].cpu().numpy().astype(bool)]


def support_masks(frame, kps, people_pts, model, processor, device, dtype, threshold=0.4):
    """What the people sit on (a bench, a chair, a low wall), as masks [H, W] bool to follow and keep from the
    video like the people: the new place is drawn empty, and a bench drawn elsewhere left someone sitting on air.
    For everyone sitting, points beside their hips; a point's mask is kept when it is a thing of its own (not a
    person, not the whole ground: 0.2-20% of the picture) that reaches the hips (on a bench: within half a torso)."""
    h, w = frame.shape[:2]
    sitting = _sitting(kps, threshold, h)
    if not sitting or not people_pts:
        return []
    people = np.zeros((h, w), bool)
    for m in _one_frame_masks(model, processor, frame, people_pts, device, dtype, h, w):
        people |= m
    kept = []
    for hip, torso in sitting:
        for dx, dy in [(dx, dy) for dy in (0.1, 0.3) for dx in (-0.8, -0.55, -0.35, 0.35, 0.55, 0.8)]:
            x, y = int(hip[0] + dx * torso), int(hip[1] + dy * torso)
            if not (0 <= x < w and 0 <= y < h) or people[y, x]:
                continue
            m = _one_frame_masks(model, processor, frame, [[[float(x), float(y)]]], device, dtype, h, w)[0]
            area = m.mean()
            # the seat's mask often takes in a little of the legs on it (only what is not a person is kept)
            if not 0.002 < area < 0.2 or (m & people).sum() > 0.6 * m.sum():
                continue
            ys, xs = np.nonzero(m)
            # the hip point is inside the body: the seat's visible part starts up to about half a torso from it
            if np.hypot(xs - hip[0], ys - hip[1]).min() > 0.6 * torso:
                continue
            m = m & ~people
            # parts of one seat (its back, frame, arm) found from different points become one object
            for j, k in enumerate(kept):
                if (cv2.dilate(m.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & k).any():
                    kept[j] = k | m
                    break
            else:
                kept.append(m)
    return kept


def people_matte(frames, pose, sam_dir, device, report, threshold=0.4, every=2, found_kps=None, cuts=()):
    """[N, H, W] uint8 (1 = a person) for every frame: each person is a SAM 2.1 object of their own. Detection runs
    on every `every`-th frame; when someone who is not followed yet stays in view for two checks, the tracking
    window is cut there and starts again with everyone followed so far (as masks) and the new person (as points).
    cuts: frames where a new shot starts (an edited video): a window never runs across one, and each shot starts
    with the people found on its own first frames (SAM's memory of the last shot only confused it)."""
    from transformers import Sam2VideoModel, Sam2VideoProcessor
    n, h, w = frames.shape[:3]
    min_height = 0.06 * h
    cuts = sorted(c for c in set(int(c) for c in cuts or ()) if 0 < c < n)

    def shot_end(i):
        return next((c for c in cuts if c > i), n)

    checked, kps_at = {}, {}
    for i in sorted(set(range(0, n, every)) | set(cuts)):
        found = pose(frames[i])
        checked[i] = _candidates(found, threshold, w, h, min_height)
        kps_at[i] = found[1]
        if found_kps is not None:
            found_kps[i] = found[1]
        if i % (every * 8) == 0:
            report("prepare", 0.05 + 0.25 * i / n, note=f"finding the people: frame {i + 1}/{n}")
    out = np.zeros((n, h, w), np.uint8)
    first = next((i for i in sorted(checked) if checked[i]), None)
    if first is None:
        report("prepare", 0.6, note="no person was found: the whole picture is redrawn")
        return out
    dtype = torch.bfloat16 if device.type == "cuda" else torch.float32
    model = Sam2VideoModel.from_pretrained(sam_dir, dtype=dtype).to(device).eval()
    processor = Sam2VideoProcessor.from_pretrained(sam_dir)
    def with_supports(i, prompts):
        # what the people sit on goes along with them (kept from the video, not drawn anew)
        try:
            found = support_masks(frames[i], kps_at.get(i, []), checked[i], model, processor, device, dtype, threshold)
        except Exception as e:  # never lose the people over it
            print(f"[Video Studio] seat finding skipped: {e}", flush=True)
            found = []
        top = max(list(prompts) + [0])
        for k, m in enumerate(found):
            prompts[top + k + 1] = ("mask", m)
        if found:
            report("prepare", 0.3, note=f"keeping what {'they sit' if len(found) > 1 else 'someone sits'} on")
        return prompts

    def shot_start(i):
        return max([0] + [c for c in cuts if c <= i])

    def back_fill(at, people):
        # someone first followed at frame `at` was often in view before it: DWPose found them late (small, far
        # away), and a newcomer must be seen on two checks before a window starts with them. Left out, a child
        # standing in the shot from its first frame was missing for its first second (the original ground showed
        # through nowhere, she was just gone). Followed backwards from there to the shot's start, until they are
        # out of view, or their mask jumps (SAM latched onto something else)
        lo = max(shot_start(at), at - SAM_WINDOW + 1)
        if not people or at - lo < 1:
            return
        session = processor.init_video_session(video=list(frames[lo:at + 1]), inference_device=device,
                                               video_storage_device="cpu", processing_device="cpu", dtype=dtype)
        last = at - lo
        for k, pts in enumerate(people):
            processor.add_inputs_to_inference_session(inference_session=session, frame_idx=last, obj_ids=k + 1,
                                                      input_points=[[pts]], input_labels=[[[1] * len(pts)]])
            model(inference_session=session, frame_idx=last)
        ref, gone, filled = None, 0, 0
        for output in model.propagate_in_video_iterator(session, start_frame_idx=last, reverse=True):
            fi = lo + output.frame_idx
            m = processor.post_process_masks([output.pred_masks], original_sizes=[[h, w]], binarize=True)[0]
            m = m[:, 0].cpu().numpy().astype(bool).any(axis=0)
            area = int(m.sum())
            if ref is None:
                ref = max(area, 1)
            if area > 2.5 * ref:
                break
            gone = gone + 1 if area < 16 else 0
            if gone >= 6:
                break
            if fi < at:
                out[fi] |= m
                filled += 1
        del session
        if filled:
            print(f"[Video Studio] {len(people)} late-found {'people' if len(people) > 1 else 'person'} followed "
                  f"back {filled} frames from frame {at}", flush=True)

    prompts = with_supports(first, {k + 1: ("points", pts) for k, pts in enumerate(checked[first])})
    back_fill(first, checked[first])
    begin, windows = first, 0
    while begin < n and prompts:
        end = min(n, begin + SAM_WINDOW, shot_end(begin))
        session = processor.init_video_session(video=list(frames[begin:end]), inference_device=device,
                                               video_storage_device="cpu", processing_device="cpu", dtype=dtype)
        # one object at a time, each read on the first frame before the next is added (added together and read
        # once, SAM 2 found no memory for all but the last: "maskmem_features ... cannot be empty")
        for oid, (kind, value) in prompts.items():
            if kind == "points":
                processor.add_inputs_to_inference_session(inference_session=session, frame_idx=0, obj_ids=oid,
                                                          input_points=[[value]], input_labels=[[[1] * len(value)]])
            else:
                processor.add_inputs_to_inference_session(inference_session=session, frame_idx=0, obj_ids=oid,
                                                          input_masks=value)
            model(inference_session=session, frame_idx=0)
        cut, pending, last_masks, new_people = end, 0, {}, []
        for output in model.propagate_in_video_iterator(session, start_frame_idx=0):
            fi = begin + output.frame_idx
            m = processor.post_process_masks([output.pred_masks], original_sizes=[[h, w]], binarize=True)[0]
            m = m[:, 0].cpu().numpy().astype(bool)
            out[fi] = m.any(axis=0)
            last_masks = {oid: m[k] for k, oid in enumerate(session.obj_ids) if k < len(m)}
            if fi % 8 == 0:
                report("prepare", 0.3 + 0.3 * fi / n, note=f"following {len(prompts)} people: frame {fi + 1}/{n}")
            if fi in checked and fi > begin + 2:
                fresh = []
                for pts in checked[fi]:
                    xs = np.clip(np.array([p[0] for p in pts], int), 0, w - 1)
                    ys = np.clip(np.array([p[1] for p in pts], int), 0, h - 1)
                    if out[fi][ys, xs].mean() < NEW_PERSON_SHARE:
                        fresh.append(pts)
                pending = pending + 1 if fresh else 0
                if pending >= 2:
                    cut, new_people = fi, fresh
                    break
        del session
        windows += 1
        if new_people:
            back_fill(cut, new_people)
        if cut >= n:
            break
        if not new_people and end < n and end == shot_end(begin):
            # a new shot: its own people, as new objects, from the first frame of it (or of a later shot) where
            # someone is found
            nxt = next((i for i in sorted(checked) if i >= end and checked[i]), None)
            if nxt is None:
                break
            begin = nxt
            prompts = with_supports(nxt, {k + 1: ("points", pts) for k, pts in enumerate(checked[nxt])})
            back_fill(nxt, checked[nxt])
            continue
        # the next window starts on the last frame this one reached, with everyone followed so far
        begin = cut if new_people else end - 1
        prompts = {oid: ("mask", mask) for oid, mask in last_masks.items() if mask.sum() > 16}
        top = max(list(prompts) + [0])
        for k, pts in enumerate(new_people):
            prompts[top + k + 1] = ("points", pts)
        if not new_people and end >= n:
            break
    del model
    if device.type == "cuda":
        torch.cuda.empty_cache()
    report("prepare", 0.6, note=f"people followed in {windows} tracking window{'s' if windows != 1 else ''}")
    return out


# ----------------------------------------------------------------------------------------------- 3. the background

def draw_background(job, plate, bounds, keyframes, device, dtype, report):
    """Wan 2.2 I2V first+last clips between keyframes, each started from its stretch of the plate noised to the
    job's strength. Returns uint8 [len(plate), H, W, 3]."""
    height, width = plate.shape[1:3]
    lh, lw = height // 8, width // 8
    # the parts either side of a shot cut and the short ends of shots are not Wan's: the prepared plate (the
    # keyframes carried with the camera) stands there
    parts = [j for j in range(len(bounds) - 1) if wan_part(bounds[j], bounds[j + 1])]
    out = plate.copy()
    if not parts:
        return out
    count = len(parts)
    keys = {int(k["index"]): k["path"] for k in keyframes}
    contexts = encode_prompts(job, device, report)
    vae = WanVAE.load(job["vae"], device, dtype)
    conds, inits = [], []
    tile = auto_tile(width, height, ENCODE_BYTES_PER_PIXEL, max(0, torch.cuda.mem_get_info(device)[0] - 512 * 2**20))
    for jj, j in enumerate(parts):
        a, b = bounds[j], bounds[j + 1]
        report("condition", jj / count, note=f"reading part {jj + 1} of {count}")
        conds.append(build_condition(job, vae, width, height, b - a + 1, device, dtype, report,
                                     keys.get(a), keys.get(b)).cpu())
        clip = torch.from_numpy(np.ascontiguousarray(plate[a:b + 1])).float().div_(127.5).sub_(1.0).permute(3, 0, 1, 2).unsqueeze(0)
        inits.append(vae.encode(clip.to(device, dtype), tile=tile).float().cpu())
        del clip
    vae.to("cpu")
    free_memory()
    report("condition", 1.0)

    steps = int(job["steps"])
    sigmas = sigmas_for(steps, float(job["shift"]))[int(job.get("denoise_start_step", 1)):]
    seed = int(job["seed"])
    xs = []
    for jj, j in enumerate(parts):
        gen = torch.Generator("cpu").manual_seed(seed + j)
        noise = torch.randn(inits[jj].shape, generator=gen, dtype=torch.float32)
        xs.append((1 - float(sigmas[0])) * inits[jj] + float(sigmas[0]) * noise)
    del inits
    ctx = contexts[0].to(device, dtype).unsqueeze(0)
    longest = max(bounds[j + 1] - bounds[j] for j in parts)
    tokens = ((longest // 4) + 1) * (lh // 2) * (lw // 2)
    preview_path = os.path.join(job.get("work_dir") or job["output_dir"], "preview.png")
    todo_all = list(range(len(sigmas) - 1))
    done, pos = [0], 0
    total = len(todo_all) * count * 40
    for ei, expert in enumerate(job["experts"]):
        boundary = float(expert.get("until_sigma", 0.0))
        last = ei == len(job["experts"]) - 1
        # the high-noise expert takes the steps above its boundary, the low-noise one the rest; starting part of
        # the way down (the plate) may leave the high one nothing to do, and then it is never loaded
        todo = [i for i in range(pos, len(sigmas) - 1) if float(sigmas[i]) >= boundary or last]
        if not todo:
            continue
        pos = todo[-1] + 1
        label = expert.get("label", f"expert {ei + 1}")
        model, mcfg = load_expert(expert["path"], device, report, label)
        total = len(todo_all) * count * len(model.blocks)
        reserve = activation_reserve_gb(tokens, mcfg["dim"], ffn_dim=mcfg["ffn_dim"])
        resident = plan_resident(model, device, reserve)
        streamer = BlockStreamer(model.blocks, device, resident=resident)
        report("sampling", done[0] / total, note=f"{label}: {resident}/{len(model.blocks)} blocks resident")

        def on_block(i):
            done[0] += 1
            report("sampling", min(done[0] / total, 0.999), note=note[0])

        note = [""]
        for j in range(count):  # j: index among Wan's parts
            note[0] = f"part {j + 1} of {count}" if count > 1 else ""
            x = xs[j].to(device)
            cond = conds[j].to(device)
            for i in todo:
                sigma, sigma_next = float(sigmas[i]), float(sigmas[i + 1])
                t = torch.tensor([sigma * 1000.0], device=device)
                for attempt in range(4):
                    mark = done[0]
                    try:
                        v = model(torch.cat([x, cond], dim=1), t, ctx, streamer, on_block).float()
                        if not torch.isfinite(v).all():
                            raise FloatingPointError()
                        break
                    except FloatingPointError:
                        if attempt == 3:
                            raise RuntimeError("The model produced invalid numbers (NaN) even with exact attention.")
                        attn.choose("sdpa", device)
                        INT8["on"] = False
                        done[0] = mark
                    except torch.cuda.OutOfMemoryError:
                        if attempt == 3:
                            raise
                        done[0] = mark
                        streamer.close()
                        free_memory()
                        resident = resident // 3 if attempt == 0 else 0
                        wan_mod.FFN_SLICE = max(2048, wan_mod.FFN_SLICE // 2)
                        INT8["rows"] = max(2048, INT8["rows"] // 2)
                        attn.CHUNK["max_bytes"] = max(32 * 1024 ** 2, attn.CHUNK["max_bytes"] // 2)
                        streamer = BlockStreamer(model.blocks, device, resident=resident)
                        report("sampling", done[0] / total, note=f"memory full: retrying with {resident} blocks resident")
                x = x + (sigma_next - sigma) * v
                preview_png(x - sigma_next * v if sigma_next > 0 else x, preview_path)
                report("sampling", min(done[0] / total, 0.999), step=i + 1, steps=steps, preview=preview_path,
                       note=note[0])
                del v
            xs[j] = x.cpu()
            del x, cond
        streamer.close()
        del streamer, model
        free_memory()
    del ctx, conds

    report("decode", 0.0)
    vae.to(device)
    tile = auto_tile(width, height, DECODE_BYTES_PER_PIXEL, torch.cuda.mem_get_info(device)[0])
    for jj, x in enumerate(xs):
        j = parts[jj]
        def on_frame(i, n, jj=jj):
            report("decode", (jj + i / n) / count, note=f"part {jj + 1} of {count}" if count > 1 else "")
        try:
            video = vae.decode(x.to(device, dtype), tile=tile, on_frame=on_frame)
        except torch.cuda.OutOfMemoryError:
            free_memory()
            tile = max(32, (tile or min(lh, lw)) // 2)
            video = vae.decode(x.to(device, dtype), tile=tile, on_frame=on_frame)
        piece = ((video[0].permute(1, 2, 3, 0).float() + 1) * 127.5).round().clamp(0, 255).byte().numpy()
        del video
        a, b = bounds[j], bounds[j + 1]
        out[a:b + 1] = piece[:b - a + 1]
        xs[jj] = None
    del vae
    free_memory()
    return out


# ----------------------------------------------------------------------------------------------- the job

def write_rgb(path, frames, fps):
    import subprocess
    from .animate_prep import ffmpeg_exe
    h, w = frames.shape[1:3]
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-r", f"{fps}", "-i", "-", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", path]
    subprocess.run(cmd, input=frames.tobytes(), capture_output=True, check=True)


def film_people(job, frames, starts, every, device, report):
    """Everyone in the video with what they wear and carry: the soft matte [N, H, W] float 0..1, the feet per frame
    read by DWPose, the hard-edged mattes of things held in a hand, and everyone's keypoints on the frames read."""
    from . import animate_prep
    n, held_a = len(frames), {}
    pose = animate_prep.Pose(job["pose_detector"], job["pose_model"], gpu=device.type == "cuda")
    kps = {}
    hard = people_matte(frames, pose, job["sam_model"], device, report, every=every, found_kps=kps, cuts=starts)
    del pose
    free_memory()
    rvm_path = job.get("rvm_model")
    if rvm_path and os.path.isfile(rvm_path):
        report("prepare", 0.62, note="RVM: what the people carry and wear")
        rvm = comp.RVM(rvm_path, gpu=device.type == "cuda")
        checked = sorted(kps)

        def hands_at(i):  # the hands of the last frame DWPose read (every `every`-th frame)
            k = checked[max(0, int(np.searchsorted(checked, i, side="right")) - 1)] if checked else None
            return comp.hands(kps[k]) if k is not None else []

        held, plain = {}, {}
        for i in range(n):
            if i in starts:
                rvm.state = [np.zeros((1, 1, 1, 1), np.float32)] * 4  # a new shot: RVM's memory is the last one's
            held[i] = []
            soft_i = rvm(frames[i])
            joined = comp.join_mattes(hard[i], soft_i, frame=frames[i], held=hands_at(i), found=held[i])
            if held[i]:
                plain[i] = comp.join_mattes(hard[i], soft_i)  # in case the held part does not last
            hard[i] = joined
            if i % 32 == 0:
                report("prepare", 0.62 + 0.03 * i / n, note=f"RVM: frame {i + 1}/{n}")
        del rvm
        steady = comp.steady_held(held)
        for i in plain:
            if i not in steady:
                hard[i], held[i] = plain[i], []
        del plain
        got = sum(1 for v in held.values() if v)
        if got:
            filled = comp.fill_held(hard, frames, held, hands_at, starts)
            print(f"[Video Studio] held in a hand: {got} frames, {filled} more found again", flush=True)
            # what hands hold keeps its own hard edge and colour in the comp
            held_a = {i: comp.held_alpha(v, hard.shape[1:]) for i, v in held.items() if v}
        del held
    feet = {i: look.foot_points(k, hard[i]) for i, k in kps.items()}
    alpha = np.empty(hard.shape, np.float32)
    for i in range(n):
        alpha[i] = comp.soft(hard[i], edge=float(job.get("matte_edge", 1.2)), grow=int(job.get("matte_grow", -1)))
        if i in held_a:
            np.maximum(alpha[i], held_a[i], out=alpha[i])
    del hard
    return alpha, feet, held_a, kps


@torch.inference_mode()
def generate_environment(job, emit):
    from . import animate_prep
    from .animate import mux_sound
    from .pipeline import swap_sound
    report, device, dtype = start(job, emit)
    width, height = int(job["width"]), int(job["height"])
    every = int(job.get("every", 2))
    src_fps = float(job["source_fps"])
    work = job.get("work_dir") or job["output_dir"]
    os.makedirs(work, exist_ok=True)

    # the video at its own frame rate, cut to what the plan uses (the plate is every `every`-th of these frames)
    report("prepare", 0.0, note="reading the video")
    frames = animate_prep.read_frames(job["source_video"], width, height, src_fps, job.get("start", 0.0),
                                      job.get("seconds"))
    cuts = [int(c) for c in job.get("cuts") or []]  # plate frames where a new shot starts (found in Forge)
    plate_n, bounds = plan_parts(-(-len(frames) // every), int(job.get("part_frames", 40)), cuts=cuts)
    if job.get("plate_frames"):
        # the keyframes and the camera track were made in Forge for this many plate frames: keep them in step
        want = int(job["plate_frames"])
        if want > plate_n:
            if (want - 1) * every + 1 > len(frames) + every:
                raise RuntimeError(f"The video has fewer frames than planned ({len(frames)}): preview and generate again.")
            last = frames[-1:]
            frames = np.concatenate([frames] + [last] * ((want - 1) * every + 1 - len(frames)))
        plate_n, bounds = plan_parts(want, int(job.get("part_frames", 40)), cuts=cuts)
    if [k["index"] for k in job["keyframes"]] != list(bounds):
        raise RuntimeError("The keyframes do not match the video's parts: preview and generate again.")
    frames = frames[:(plate_n - 1) * every + 1]
    plate = frames[::every]
    n = len(frames)
    cuts = [c for c in cuts if c < plate_n]
    starts = shot_starts(frames, cuts, every)  # the same cuts at the video's own rate
    report("prepare", 0.02, note=f"{n} frames at {src_fps:g} fps, a plate of {len(plate)}, {len(bounds) - 1} parts"
           + (f", {len(starts) + 1} shots" if starts else ""))

    # 2. the people
    alpha, feet, held_a = None, None, {}
    if job.get("keep_people", True):
        alpha, feet, held_a, _ = film_people(job, frames, starts, every, device, report)
        try:
            tint = frames.copy()
            m = alpha > 0.5
            tint[m] = (tint[m] * 0.5 + np.array([255, 80, 40]) * 0.5).astype(np.uint8)
            path = os.path.join(work, "people.mp4")
            write_rgb(path, tint, src_fps)
            del tint
            report("prepare", 0.65, note="people matte ready", prepared=path)
        except Exception as e:  # noqa: BLE001 - only the check video
            report("prepare", 0.65, note=f"people matte ready (no check video: {e})")

    # the prepared plate: the clean keyframes carried along the camera track (made in Forge with the keyframes)
    from PIL import Image
    keys = []
    for k in job["keyframes"]:
        with Image.open(k["path"]) as im:
            keys.append(np.asarray(im.convert("RGB").resize((width, height), Image.LANCZOS)))
    track = np.load(job["track"])["H"] if job.get("track") else camera.track(plate)
    track = track[:len(plate)].copy()
    for c in cuts:
        track[c] = np.eye(3)  # no camera motion across a cut
    if len(track) < len(plate):
        raise RuntimeError("The camera track is shorter than the video: preview and generate again.")
    prepared = camera.plate(keys, bounds, track, (height, width))
    try:
        write_rgb(os.path.join(work, "plate.mp4"), prepared, src_fps / every)
    except Exception:  # noqa: BLE001 - only the check video
        pass

    # 3. the place
    bg = draw_background(job, prepared, bounds, job["keyframes"], device, dtype, report)
    del prepared
    if every == 2:
        from . import post
        if job.get("film_model") and os.path.isfile(job["film_model"]):
            report("interpolate", 0.0, note="the frames between the drawn ones")
            bg = post.film_double(bg, job["film_model"], device, lambda p: report("interpolate", p))
            free_memory()
        else:
            bg = np.repeat(bg, 2, axis=0)[:2 * len(bg) - 1]
    elif every > 2:
        bg = np.repeat(bg, every, axis=0)[:n]
    bg = bg[:n]
    for s0, c in zip(starts, cuts):
        # the frames between the last plate frame of a shot and the first of the next (FILM drew a blend of the two
        # places there): each takes its own shot's plate frame
        lo, hi = (c - 1) * every, c * every
        for i in range(lo + 1, min(hi, n)):
            bg[i] = bg[lo] if i < s0 else bg[min(hi, n - 1)]
    try:
        write_rgb(os.path.join(work, "background.mp4"), bg, src_fps)
    except Exception:  # noqa: BLE001 - only the check video
        pass

    # 4. the comp, with the finishing passes around it
    options = job.get("finish", ["stones", "lava", "heat", "grade"])
    from .post import can_enlarge
    up = job.get("upscale") or {}
    enlarge = can_enlarge(up.get("model")) and float(up.get("scale", 1)) > 1
    cams = look.full_rate(track, every, n)
    for s0 in starts:
        cams[s0] = np.eye(3)  # no camera motion across a cut
    put = comp.Comp(height, relight=float(job.get("relight", 1.0)), wrap=float(job.get("light_wrap", 0.35)),
                    contact=float(job.get("contact", 0.35))) if alpha is not None else None
    out = np.empty_like(frames)
    # each shot is finished on its own: stones, crust, embers and the people's light measured in one shot do not
    # carry into the next
    far_info = job.get("far") or {}  # plate frame of a shot's first keyframe -> its far distance (Forge)
    for s0, e0, c0 in zip([0] + starts, starts + [n], [0] + cuts):
        fin = None
        if options:
            shot_cams = cams[s0:e0].copy()
            shot_cams[0] = np.eye(3)
            shot_feet = {i - s0: v for i, v in (feet or {}).items() if s0 <= i < e0} if feet is not None else None
            fin = look.Finish((height, width), src_fps, shot_cams, shot_feet, options,
                              job.get("words", job.get("prompt", "")), int(job["seed"]) + s0,
                              far=far_info.get(str(c0)))
            if not fin.glowing(bg[s0:e0]):
                fin.opts &= {"grade"}  # no lava or fire in this place: only the shared grade
        if put:
            put.state = None
        for i in range(s0, e0):
            a_i = alpha[i] if alpha is not None else None
            plate_i = fin.plate(bg[i], i - s0, people=a_i) if fin else bg[i]
            frame = put(frames[i], a_i, plate_i, light=fin.light if fin else None, held=held_a.get(i)) if put else plate_i
            out[i] = fin.final(frame, i - s0, people=a_i, grain=not enlarge) if fin else frame
            if i % 16 == 0:
                report("compose", i / n, note=f"frame {i + 1}/{n}" + (f", {len(fin.stones)} stones" if fin else ""))
    people_a = None if alpha is None else (alpha * 255 + 0.5).astype(np.uint8)
    del alpha
    del bg, frames
    try:
        write_rgb(os.path.join(work, "comp.mp4"), out, src_fps)
    except Exception:  # noqa: BLE001 - only the check video
        pass
    job = dict(job, interpolate=False, fps=src_fps)
    small = out
    out = finish(job, out, device, report)
    if out.shape[1:3] != small.shape[1:3]:
        from . import post as post_
        post_.smooth_from_plain(out, small)  # no Real-ESRGAN outlines along sky, haze and smoke
    if people_a is not None and out.shape[1:3] != small.shape[1:3]:
        sharp_people(out, small, people_a)
    if enlarge and "grade" in options and out.shape[1:3] != small.shape[1:3]:
        scale = out.shape[2] / small.shape[2]
        for i in range(len(out)):
            out[i] = look.add_grain(out[i], i, scale)
    del small, people_a
    result = write_outputs(dict(job, fps=round(src_fps)), out, report) if abs(src_fps - round(src_fps)) < 1e-3 \
        else _write_exact(job, out, src_fps, report)
    if job.get("keep_sound", True):
        with_sound = result["video"][:-4] + "-sound.mp4"
        if mux_sound(result["video"], job["source_video"], job.get("start", 0.0), len(out) / src_fps, with_sound):
            swap_sound(with_sound, result["video"])
    meta_path = result["video"][:-4] + ".json"
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        meta.update(mode="environment", keyframes=job["keyframes"], parts=len(bounds) - 1,
                    denoise_start_step=job.get("denoise_start_step"), source_video=job["source_video"])
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    except (OSError, ValueError):
        pass
    report("done", 1.0, **result)
    return result


def shot_starts(frames, cuts, every):
    """The frames (at the video's own rate) where the shots found on the plate start: between the plate frame before
    a cut and the one after it, the frame where the picture changes the most."""
    starts = []
    for c in cuts:
        lo, hi = (c - 1) * every, min(c * every, len(frames) - 1)
        if hi - lo <= 1:
            starts.append(hi)
            continue
        small = [frames[i][::8, ::8].astype(np.float32) for i in range(lo, hi + 1)]
        jumps = [float(np.abs(small[k] - small[k - 1]).mean()) for k in range(1, len(small))]
        starts.append(lo + 1 + int(np.argmax(jumps)))
    return starts


def sharp_people(big, small, alpha):
    """The filmed people put back over the enlarged video from a plain Lanczos enlargement of the comp (lightly
    sharpened), in place. Real-ESRGAN made small, soft filmed people smeary and painted; the place it enlarges
    well. big: uint8 [T, H2, W2, 3], small: uint8 [T, H, W, 3], alpha: uint8 [T, H, W]."""
    import cv2
    h2, w2 = big.shape[1:3]
    for i in range(len(big)):
        if not alpha[i].any():
            continue
        a = cv2.resize(alpha[i], (w2, h2), interpolation=cv2.INTER_LINEAR).astype(np.float32)[..., None] / 255
        p = cv2.resize(small[i], (w2, h2), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
        p = p + 0.45 * (p - cv2.GaussianBlur(p, (0, 0), 1.3))
        big[i] = np.clip(big[i] * (1 - a) + p * a + 0.5, 0, 255).astype(np.uint8)


def _write_exact(job, frames, fps, report):
    """write_outputs with a fractional frame rate (a phone's 29.97): the people must stay in time with the sound."""
    from . import pipeline
    real = pipeline.write_outputs(dict(job, fps=30), frames, report)
    fixed = real["video"][:-4] + "-rate.mp4"
    from .animate_prep import ffmpeg_exe
    import subprocess
    r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-itsscale", f"{30 / fps:.9f}", "-i", real["video"],
                        "-c", "copy", "-movflags", "+faststart", fixed], capture_output=True)
    if r.returncode == 0 and os.path.isfile(fixed):
        pipeline.swap_file(fixed, real["video"])
        real["fps"] = fps
    return real

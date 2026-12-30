"""Character replacement with Wan 2.2 Animate 14B: the person in a video becomes the character in a picture, with
the video's motion, face, camera and background kept.

Follows the official replacement mode (Wan-Video/Wan2.2 wan/animate.py, Apache-2.0) and ComfyUI's
WanAnimateToVideo:
  1. prepare  -> skeleton video, face crops, person mask, background (animate_prep)
  2. prompt   -> UMT5; reference picture -> CLIP ViT-H penultimate features (257 x 1280)
  3. chunks of 77 frames (20 latent frames + the reference frame in front), each one:
       condition = [reference latent | VAE(background, with the last frames of the previous chunk in front)]
                   with a mask that marks the reference, the carried-over frames and the background as known;
       the skeleton latent is added to the patch embedding, the face motion goes through the face adapter;
       Euler over shifted sigmas (the lightx2v distill LoRA makes 4-8 steps enough), decode, drop the overlap
  4. the original sound is put back, FILM / enlargement as for the other modes
One model is loaded once for all chunks; between chunks the blocks leave the card for the VAE.
"""

import os
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from . import attention as attn
from . import wan as wan_mod
from .animate_model import AnimateWanModel
from .gguf_load import read_model, strip_prefix
from .ops import INT8, BlockStreamer
from .pipeline import (ENCODE_BYTES_PER_PIXEL, DECODE_BYTES_PER_PIXEL, activation_reserve_gb, auto_tile,
                       encode_prompts, finish, free_memory, mux_sound, plan_resident, preview_png, sigmas_for,
                       start, swap_sound, usable_free, write_outputs)
from .vae import WanVAE
from .wan import attach_weights, config_from_shapes

CLIP_LEN = 77
SAMPLE_PROMPT = "视频中的人在做动作"  # the official default: "the person in the video is moving"
CLIP_MEAN = (0.48145466, 0.4578275, 0.40821073)
CLIP_STD = (0.26862954, 0.26130258, 0.27577711)


def pad_resize(path, width, height):
    """The character picture fitted inside width x height on black (the official padding_resize), [3, H, W] in
    [-1, 1]. Transparent pictures go on black too."""
    im = Image.open(path)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), im)
    im = im.convert("RGB")
    scale = min(width / im.width, height / im.height)
    nw, nh = max(1, int(im.width * scale)), max(1, int(im.height * scale))
    canvas = Image.new("RGB", (width, height))
    canvas.paste(im.resize((nw, nh), Image.LANCZOS), ((width - nw) // 2, (height - nh) // 2))
    a = torch.from_numpy(np.asarray(canvas).astype(np.float32) / 127.5 - 1.0)
    return a.permute(2, 0, 1)


def clip_features(path, ref, device):
    """CLIP ViT-H/14 (laion2b; the image tower of Wan's xlm-roberta CLIP) output of the 31st of 32 layers."""
    return clip_features_many(path, [ref], device)[0]


def clip_features_many(path, refs, device):
    """clip_features() of several pictures, the model loaded once."""
    from safetensors.torch import load_file
    from transformers import CLIPVisionConfig, CLIPVisionModel
    cfg = CLIPVisionConfig(hidden_size=1280, intermediate_size=5120, num_hidden_layers=32, num_attention_heads=16,
                           image_size=224, patch_size=14, hidden_act="gelu", layer_norm_eps=1e-5, projection_dim=1024)
    model = CLIPVisionModel(cfg)
    sd = {k: v for k, v in load_file(path).items() if k.startswith("vision_model.") and "position_ids" not in k}
    missing, _ = model.load_state_dict(sd, strict=False)
    if [m for m in missing if "position_ids" not in m]:
        raise RuntimeError(f"CLIP vision: missing {missing[:3]}")
    model = model.to(device, torch.float16).eval()
    mean = torch.tensor(CLIP_MEAN).view(1, 3, 1, 1)
    std = torch.tensor(CLIP_STD).view(1, 3, 1, 1)
    outs = []
    for ref in refs:
        img = F.interpolate(ref[None].float(), size=(224, 224), mode="bicubic", align_corners=False)
        img = (img * 0.5 + 0.5)
        img = ((img - mean) / std).to(device, torch.float16)
        with torch.no_grad():
            outs.append(model(pixel_values=img, output_hidden_states=True).hidden_states[-2].to(torch.bfloat16).cpu())
    del model
    free_memory()
    return outs


def load_animate(path, device, report):
    t0 = time.time()
    weights, shapes = read_model(path, pinned=True, on_progress=lambda n, t: report("loading", n / t,
                                                                                     note="loading Wan Animate"))
    weights, shapes = strip_prefix(weights, shapes)
    cfg = config_from_shapes(shapes)
    model = AnimateWanModel(**cfg)
    unused, missing = attach_weights(model, weights)
    if missing:
        raise RuntimeError(f"{os.path.basename(path)}: missing weights {missing[:5]}")
    model.set_dense(weights, device)
    for w in (model.patch_embedding.weight, model.patch_bias.weight, model.pose_patch_embedding.weight,
              model.pose_patch_bias.weight):
        w.gpu = w.cpu.to(device)
    report("loading", 1.0, note=f"Wan Animate loaded in {time.time() - t0:.0f}s")
    return model, cfg, weights


def parts(n, clip_len, overlap):
    """(first frame, length) of each part. Parts are `clip_len` frames, each starting `overlap` frames before the
    previous one ends; the last (or only) one is cut to the 4k + 1 frames it needs (the official code pads the video
    to whole parts instead, which made 72 frames for a 3-frame tail)."""
    plan, s0 = [], 0
    while True:
        need = n - s0
        length = min(clip_len, max(9, 1 + 4 * -(-(need - 1) // 4)))
        plan.append((s0, length))
        if s0 + length >= n:
            return plan
        s0 += length - overlap


def _pad(a, n):
    return a if len(a) >= n else np.concatenate([a, np.repeat(a[-1:], n - len(a), axis=0)])


def _video(a, device, dtype):
    """uint8 [T, H, W, 3] -> [1, 3, T, H, W] in [-1, 1]."""
    t = torch.from_numpy(np.ascontiguousarray(a)).to(device).permute(3, 0, 1, 2).unsqueeze(0)
    return t.to(dtype).div_(127.5).sub_(1.0)


def _encode(vae, video, device, report):
    h, w = video.shape[-2:]
    tile = auto_tile(w, h, ENCODE_BYTES_PER_PIXEL, usable_free(device))
    try:
        return vae.encode(video, tile=tile).float()
    except torch.cuda.OutOfMemoryError:
        free_memory()
        tile = max(32, (tile or min(h, w) // 8) // 2)
        report("condition", None, note=f"retrying in tiles of {tile * 8}px")
        return vae.encode(video, tile=tile).float()


def _decode(vae, x, device, report, label):
    lh, lw = x.shape[-2:]
    tile = auto_tile(lw * 8, lh * 8, DECODE_BYTES_PER_PIXEL, usable_free(device))
    on_frame = lambda i, n: report("decode", i / n, note=label)  # noqa: E731
    try:
        return vae.decode(x, tile=tile, on_frame=on_frame)
    except torch.cuda.OutOfMemoryError:
        free_memory()
        tile = max(32, (tile or min(lh, lw)) // 2)
        report("decode", 0.0, note=f"retrying in tiles of {tile * 8}px")
        return vae.decode(x, tile=tile, on_frame=on_frame)


def i2v_mask(known, lt, lh, lw):
    """[T, h, w] (1 = known) -> [1, 4, lt, h, w]: the first frame counted four times, as Wan's VAE packs it."""
    m = torch.cat([known[:1].repeat(4, 1, 1), known[1:]], dim=0)
    return m.view(lt, 4, lh, lw).transpose(0, 1).unsqueeze(0)


def prepare_edit(job, emit):
    """The preparation on its own, for a model that runs in another environment (MiniMax-H3), in `prepared_out`:
    the video's frames and where the people are. `edit` "swap": the area of everyone who is replaced (`swaps`: [{person,
    character_image, character_person}]), and each character's picture (one person, cut out) beside it. `edit`
    "place": everyone and what they carry, as a soft matte, and their faces. `edit` "object": the thing painted over in
    `marks` (a black and white picture of the first frame), or the painted place for a new one (`action` "add")."""
    import shutil
    from . import animate_prep
    report, device, _ = start(job, emit)
    target = job["prepared_out"]
    if job.get("edit") == "place":
        from .environment import film_people
        report("prepare", 0.0, note="reading the video")
        frames = animate_prep.read_frames(job["driving_video"], int(job["width"]), int(job["height"]),
                                          int(job["fps"]), job.get("start", 0.0), job.get("seconds"))
        person, cuts = np.zeros(frames.shape[:3], np.uint8), shot_starts(frames)
        face = person
        sharp = {}
        if job.get("keep_people", True):
            alpha, _, _, kps = film_people(job, frames, cuts, 2, device, report)
            person = (alpha * 255 + 0.5).astype(np.uint8)
            face = animate_prep.face_area(kps, frames.shape[:3])
            if job.get("matte_size") and person.any():
                sharp["matte"] = full_matte(job, alpha, cuts, report)
        saved(target, frames=frames, person=person, face=face, cuts=np.array(cuts, int), **sharp)
        result = dict(prepared=target, frames=len(frames))
    elif job.get("edit") == "object":
        frames = animate_prep.read_frames(job["driving_video"], int(job["width"]), int(job["height"]),
                                          int(job["fps"]), job.get("start", 0.0), job.get("seconds"))
        with Image.open(job["marks"]) as im:
            paint = np.asarray(im.convert("L").resize((int(job["width"]), int(job["height"])), Image.NEAREST)) > 127
        area = animate_prep.object_area(frames, paint, job.get("action", "replace"), job["sam_model"], device, report,
                                        str(job.get("take", "auto")))
        hidden = dict(watch=animate_prep.without(frames, area)) if job.get("action") == "remove" else {}
        pose = animate_prep.Pose(job["pose_detector"], job["pose_model"], gpu=device.type == "cuda")
        kps = {}
        for n in range(0, len(frames), 2):
            kps[n] = [k for k in pose(frames[n])[1]]
            report("prepare", 0.85 + 0.15 * n / len(frames), note="finding the faces, which stay as filmed")
        face = animate_prep.other_faces(animate_prep.face_area(kps, frames.shape[:3]), paint)
        np.savez(target, frames=frames, person=area, face=face, **hidden)
        result = dict(prepared=target, frames=len(frames))
    else:
        threshold, folder = float(job.get("pose_threshold", 0.4)), os.path.dirname(target)
        characters = []
        for i, swap in enumerate(job["swaps"]):
            picture = animate_prep.character_picture(dict(job, **swap), device, report)
            # "shown": the job's own copies, character1.png and on, can be in the same folder
            characters.append(dict(pictures=[os.path.join(folder, f"shown{i + 1}" + os.path.splitext(picture)[1])],
                                   views=[]))
            shutil.copyfile(picture, characters[-1]["pictures"][0])
        frames = animate_prep.read_frames(job["driving_video"], int(job["width"]), int(job["height"]),
                                          int(job["fps"]), job.get("start", 0.0), job.get("seconds"))
        pose = animate_prep.Pose(job["pose_detector"], job["pose_model"], gpu=device.type == "cuda")
        found = animate_prep.detect_all(pose, frames, report)
        del pose
        area, lost = np.zeros(frames.shape[:3], np.uint8), 0
        for i, swap in enumerate(job["swaps"]):
            first, others = animate_prep.first_choice(found, int(swap["person"]))
            raw = animate_prep.masks(frames, first, others, job["sam_model"], device, threshold, report)
            kps, _, gone = animate_prep.follow(found, raw, first, threshold)
            lost = max(lost, gone)
            area |= animate_prep.edit_outline(raw, kps, threshold)
            # the character from the side or the back, only when the person is filmed so, and turned the same way: shown
            # a side view it did not need, the model turned the character's head to where that picture looks
            views, cache, half = swap.get("views") or {}, {}, int(job["fps"]) // 2
            ways = animate_prep.facings(kps, [(a, half) for a in range(0, len(frames), half)], threshold) if views else []
            for way in sorted(set(ways) - {"front"}, key=ways.index):
                shown = animate_prep.view_for(way, views, job, device, folder, cache)
                if ways.count(way) > 1 and shown and shown not in characters[i]["pictures"] and shown != views.get("front"):
                    kept = os.path.join(folder, f"shown{i + 1}-{way}" + os.path.splitext(shown)[1])
                    shutil.copyfile(shown, kept)
                    characters[i]["pictures"].append(kept)
                    characters[i]["views"].append("back" if way == "back" else "side")
        np.savez(target, frames=frames, person=area)
        # how many people the shot starts with: the model is told "the person on the left" out of these
        result = dict(prepared=target, characters=characters, people=len(found[0][0]), frames=len(frames), lost=lost)
    report("done", 1.0, **result)
    return result


def full_matte(job, alpha, cuts, report):
    """The people's matte at the size of the finished video ([N, H, W] uint8, `matte_size` W x H), for the comp that
    puts the film itself over the new place (place_comp.py). The model's matte is 480p, a filled outline with a blurred
    edge: enlarged, hair and shoulders took a band of the old street along (2026-12-21). RVM read at full size gives the
    real edge, hair included; the people's outline (`alpha`, SAM and RVM at the model's size) says where: RVM alone
    also takes posts and bushes. Inside the outline the matte is solid, so a dark coat on a dark street stays whole;
    only a gap that BiRefNet (`second_matte`) sees too is opened: between an arm and a coat, between legs."""
    import cv2
    from . import animate_prep
    from .. import comp, sheets
    width, height = (int(v) for v in job["matte_size"])
    path = job.get("rvm_model")
    frames = animate_prep.read_frames(job["driving_video"], width, height, int(job["fps"]), job.get("start", 0.0),
                                      job.get("seconds"))
    n = min(len(frames), len(alpha))
    out = np.zeros((len(alpha), height, width), np.uint8)
    rvm = comp.RVM(path, gpu=torch.cuda.is_available()) if path and os.path.isfile(path) else None
    reach, inner = max(3, round(0.02 * min(width, height))), max(2, round(0.006 * min(width, height)))  # 19, 6 at 960
    near_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * reach + 1,) * 2)
    inner_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * inner + 1,) * 2)
    starts = set(int(c) for c in cuts)
    second, second_file, looks = None, job.get("second_matte"), {}

    def behind(i):
        """Where BiRefNet sees no person round frame i: every fourth frame is looked at, and the one before and the one
        after count together, a little wider, so that a gap does not open late."""
        before = max([i // 4 * 4] + [c for c in starts if c <= i])
        after = min([i // 4 * 4 + 4, n] + [c for c in starts if c > i])
        both = [before] + ([after] if after < n and after not in starts else [])
        for k in [k for k in looks if k < before]:
            del looks[k]
        for k in both:
            if k not in looks:
                looks[k] = cv2.dilate((second(frames[k]) < 0.5).astype(np.uint8), inner_k)
        return np.maximum.reduce([looks[k] for k in both])

    for i in range(n):
        outline = cv2.resize(alpha[i], (width, height), interpolation=cv2.INTER_LINEAR)
        hard = (outline > 0.5).astype(np.uint8)
        if not hard.any():
            continue
        if rvm is None:
            out[i] = np.clip(outline * 255 + 0.5, 0, 255).astype(np.uint8)
            continue
        if i in starts:
            rvm.state = [np.zeros((1, 1, 1, 1), np.float32)] * 4    # a new shot: RVM's memory is of the last one
        soft = rvm(frames[i])
        near = cv2.GaussianBlur(cv2.dilate(hard, near_k).astype(np.float32), (0, 0), reach / 3)
        core = cv2.GaussianBlur(cv2.erode(hard, inner_k).astype(np.float32), (0, 0), 1.0)
        holes = comp.gaps(core, soft)
        if holes.any() and second_file:
            if second is None:
                second = sheets.Cutout(second_file)
                if not second.ready:
                    second = second_file = None
            if second:
                core, soft = comp.open_gaps(core, soft, holes, behind(i))
        out[i] = np.clip(np.maximum(soft * near, core) * 255 + 0.5, 0, 255).astype(np.uint8)
        if i % 32 == 0:
            report("prepare", 0.95 + 0.05 * i / n, note=f"the people's edge at {width}x{height}: frame {i + 1}/{n}")
    if second_file:        # gaps were opened
        comp.close_blinks(out[:n], alpha[:n], cuts)
    return out


def saved(target, packed=("matte", "person", "face"), **arrays):
    """np.savez, with the arrays named in `packed` compressed: the people's edge at the finished size is black and
    white almost everywhere (202 MB of a 5 s shot in 10, in 2 s), the frames hardly shrink and would take long."""
    import zipfile
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for name, value in arrays.items():
            info = zipfile.ZipInfo(name + ".npy", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED if name in packed else zipfile.ZIP_STORED
            with z.open(info, "w", force_zip64=True) as f:
                np.lib.format.write_array(f, np.asanyarray(value), allow_pickle=False)


def shot_starts(frames):
    """The frames where a new shot of an edited video starts."""
    from ..camera import find_cuts
    return [int(c) for c in find_cuts(frames)]


def generate_replace(job, emit):
    from . import animate_prep
    report, device, dtype = start(job, emit)
    width, height = int(job["width"]), int(job["height"])
    lh, lw = height // 8, width // 8
    overlap = int(job.get("overlap", 5))
    steps = int(job["steps"])
    seed = int(job["seed"])

    # 1. the character (one person) and the driving video
    job = dict(job, character_image=animate_prep.character_picture(job, device, report))
    prep = animate_prep.prepare(job, device, report)
    n = len(prep["frames"])
    free_memory()

    # 2. prompt and reference: one picture, or (the character's views from Characters) the view that matches the
    # way the person faces in each part of the video
    job = dict(job, prompt=(job.get("prompt") or "").strip() or SAMPLE_PROMPT)
    contexts = encode_prompts(job, device, report)
    plan = parts(n, CLIP_LEN, overlap)
    picks = [job["character_image"]] * len(plan)
    views = {k: v for k, v in (job.get("character_views") or {}).items() if v and os.path.isfile(v)}
    if views:
        ways = animate_prep.facings(prep["kps"], plan, float(job.get("pose_threshold", 0.4)))
        cache, folder = {}, job.get("work_dir") or job["output_dir"]
        picks = [animate_prep.view_for(w, views, job, device, folder, cache) for w in ways]
        names = {views.get("front"): "front", views.get("side"): "side", views.get("back"): "back",
                 cache.get("side_mirrored"): "side (mirrored)"}
        report("condition", 0.05, note="the character's view per part: " + ", ".join(
            f"{i + 1} {w} -> {names.get(p, 'front')}" for i, (w, p) in enumerate(zip(ways, picks))))
    unique = list(dict.fromkeys(picks))
    refs = [pad_resize(p, width, height) for p in unique]
    report("condition", 0.1, note="reading the character picture (CLIP)" if len(unique) == 1 else
           f"reading the character's {len(unique)} views (CLIP)")
    clips = clip_features_many(job["clip_vision"], refs, device)

    # 3. model, once
    model, mcfg, weights = load_animate(job["model"], device, report)
    if job.get("loras"):
        from . import lora
        lora.apply(model, job["loras"], "animate", device,
                   lambda name, hit: report("loading", 1.0, note=f"LoRA {name}: {hit} layers"), weights=weights)
    ctx = [c.to(device, dtype).unsqueeze(0) for c in contexts]
    cfg_scale = float(job.get("cfg", 1.0))
    sigmas = sigmas_for(steps, float(job["shift"]))
    gen = torch.Generator("cpu").manual_seed(seed)

    vae = WanVAE.load(job["vae"], device, dtype)
    ref_latents = [_encode(vae, r[None, :, None].to(device, dtype), device, report) for r in refs]
    end = plan[-1][0] + plan[-1][1]
    pose_all, face_all = _pad(prep["pose"], end), _pad(prep["face"], end)
    bg_all, mask_all = _pad(prep["bg"], end), _pad(prep["mask"], end)
    chunks = len(plan)
    tokens = ((max(length for _, length in plan) - 1) // 4 + 2) * (lh // 2) * (lw // 2)
    preview_path = os.path.join(job.get("work_dir") or job["output_dir"], "preview.png")
    nblocks = mcfg["num_layers"]
    passes = 2 if cfg_scale > 1 else 1
    total = chunks * steps * nblocks * passes
    done = [0]
    resident = None
    out, prev = [], None

    for ci, (s0, length) in enumerate(plan):
        s1 = s0 + length
        lt = (length - 1) // 4 + 1
        label = f"part {ci + 1}/{chunks}"
        # condition: skeleton latent, background latent with the carried-over frames, mask, face motion
        vae.to(device)
        report("condition", 0.3, note=f"{label}: encoding the skeleton and the background")
        pose_latent = _encode(vae, _video(pose_all[s0:s1], device, dtype), device, report)
        bg = _video(bg_all[s0:s1], device, dtype)
        known = 1.0 - torch.from_numpy(mask_all[s0:s1].astype(np.float32))
        known = F.interpolate(known[:, None], size=(lh, lw), mode="nearest")[:, 0]
        if prev is not None:
            bg[:, :, :overlap] = prev.to(device, dtype)
            known[:overlap] = 1.0
        bg_latent = _encode(vae, bg, device, report)
        del bg
        which = unique.index(picks[ci])
        ref_latent, clip_fea = ref_latents[which], clips[which]
        y = torch.cat([
            torch.cat([torch.ones(1, 4, 1, lh, lw, device=device), ref_latent], dim=1),
            torch.cat([i2v_mask(known, lt, lh, lw).to(device), bg_latent], dim=1),
        ], dim=2)
        del bg_latent
        faces = torch.from_numpy(face_all[s0:s1]).to(device).permute(0, 3, 1, 2).float().div_(127.5).sub_(1.0)
        motion = model.face_motion(faces, lt + 1)
        motion_neg = model.face_motion(faces * 0 - 1, lt + 1) if cfg_scale > 1 else None
        del faces
        vae.to("cpu")
        free_memory()

        # sampling
        if resident is None:
            # + the face adapter's slices, the 769-token image+text context and LoRA layers in transit: 10 resident
            # blocks with 0.3 GB more ran out of memory at 480p (2026-10-25)
            reserve = activation_reserve_gb(tokens, mcfg["dim"], ffn_dim=mcfg["ffn_dim"]) + 1.2
            resident = plan_resident(model, device, reserve) if job.get("resident", True) else 0
        streamer = BlockStreamer(model.blocks, device, resident=resident)
        report("sampling", done[0] / total, note=f"{label}: {resident}/{nblocks} blocks resident")

        def on_block(i):
            done[0] += 1
            report("sampling", min(done[0] / total, 0.999), note=label)

        def predict(inp, t):
            nonlocal streamer, resident
            for attempt in range(4):
                mark = done[0]
                try:
                    v = model(inp, t, ctx[0], streamer, on_block, clip_fea, pose_latent, motion).float()
                    if cfg_scale > 1:
                        v_neg = model(inp, t, ctx[1], streamer, on_block, clip_fea, pose_latent, motion_neg).float()
                        v = v_neg + cfg_scale * (v - v_neg)
                    if not torch.isfinite(v).all():
                        if attempt == 3 or (attn.name() == "sdpa" and not INT8["on"]):
                            raise RuntimeError("The model produced invalid numbers (NaN) even with exact attention.")
                        attn.choose("sdpa", device)
                        INT8["on"] = False
                        done[0] = mark
                        report("sampling", done[0] / total, note="invalid numbers: redoing the step with exact attention")
                        continue
                    return v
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

        x = torch.randn(1, 16, lt + 1, lh, lw, generator=gen, dtype=torch.float32).to(device)
        for i in range(steps):
            sigma, sigma_next = float(sigmas[i]), float(sigmas[i + 1])
            t = torch.tensor([sigma * 1000.0], device=device)
            v = predict(torch.cat([x, y], dim=1), t)
            x = x + (sigma_next - sigma) * v
            preview_png(x - sigma_next * v if sigma_next > 0 else x, preview_path)
            report("sampling", done[0] / total, step=i + 1, steps=steps, preview=preview_path, note=label)
            del v
        streamer.close()
        del streamer, y, pose_latent, motion, motion_neg
        free_memory()

        # decode, without the reference frame
        vae.to(device)
        video = _decode(vae, x[:, :, 1:].to(dtype), device, report, label)
        del x
        prev = video[:, :, -overlap:].float().cpu()
        frames = ((video[0].permute(1, 2, 3, 0).float() + 1) * 127.5).round().clamp(0, 255).byte().cpu().numpy()
        del video
        out.append(frames if ci == 0 else frames[overlap:])
        vae.to("cpu")
        free_memory()

    del model, vae
    free_memory()
    frames_u8 = np.concatenate(out)[:n]
    if job.get("layer_out"):
        # one character of several: its frames, the area it redrew and the person's outline, for compose()
        np.savez(job["layer_out"], frames=frames_u8, region=prep["mask"][:n] > 0, person=prep["person"][:n] > 0)
    frames_u8 = finish(job, frames_u8, device, report)
    job = dict(job, frames=int(frames_u8.shape[0]), fps=int(job.get("fps", 16)))
    result = write_outputs(job, frames_u8, report)
    # the picture the character was drawn from (cut out of a group picture), for the face pass after
    Image.open(job["character_image"]).convert("RGB").save(result["video"][:-4] + ".character.png")
    if job.get("character_face"):
        Image.open(job["character_face"]).convert("RGB").save(result["video"][:-4] + ".character-face.png")
    if job.get("keep_sound", True):
        with_sound = result["video"][:-4] + "-sound.mp4"
        if mux_sound(result["video"], job["driving_video"], job.get("start", 0.0), n / prep["fps"], with_sound):
            swap_sound(with_sound, result["video"])
    report("done", 1.0, **result)
    return result


def _soft(mask, px):
    """A mask [N, H, W] bool -> float with a soft edge of about `px` pixels (each frame blurred on its own)."""
    import cv2
    k = max(3, (int(px) // 2) * 2 + 1)
    return np.stack([cv2.GaussianBlur(m.astype(np.float32), (k, k), 0) for m in mask])


def _dilate(mask, px):
    import cv2
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1, 2 * px + 1))
    return np.stack([cv2.dilate(m.astype(np.uint8), kernel) > 0 for m in mask])


@torch.inference_mode()
def compose(job, emit):
    """Several characters in one video (2026-11-17). Every pass replaced its own person in the ORIGINAL video: chained
    passes drew from the previous pass's picture, and a wizard became a second copy of the girl drawn one pass
    before (the model copies a character it sees in the frame). Each pass's redrawn area goes over the original
    here, except where another person's body is, so neighbours do not erase each other; then FILM, enlargement and
    the sound, once."""
    from . import animate_prep
    report, device, _ = start(job, emit)
    width, height, fps = int(job["width"]), int(job["height"]), int(job.get("fps", 16))
    report("writing", 0.0, note="putting the characters together")
    base = animate_prep.read_frames(job["driving_video"], width, height, fps, job.get("start", 0.0), job.get("seconds"))
    layers = [np.load(path) for path in job["layers"]]
    n = min([len(base)] + [len(l["frames"]) for l in layers])
    out = base[:n].astype(np.float32)
    bodies = [_dilate(l["person"][:n], max(4, width // 48)) for l in layers]
    for i, layer in enumerate(layers):
        alpha = _soft(layer["region"][:n], max(5, width // 40))
        others = np.zeros_like(bodies[i])
        for j, body in enumerate(bodies):
            if j != i:
                others |= body
        keep_out = others & ~bodies[i]  # another person's body, not this one's
        alpha *= 1.0 - _soft(keep_out, max(3, width // 80))
        out = out * (1.0 - alpha[..., None]) + layer["frames"][:n].astype(np.float32) * alpha[..., None]
        report("writing", 0.1 + 0.3 * (i + 1) / len(layers), note=f"character {i + 1} of {len(layers)} in place")
    del layers
    frames_u8 = np.clip(out + 0.5, 0, 255).astype(np.uint8)
    del out
    frames_u8 = finish(job, frames_u8, device, report)
    job = dict(job, frames=int(frames_u8.shape[0]), fps=int(job.get("fps", fps)))
    result = write_outputs(job, frames_u8, report)
    if job.get("keep_sound", True):
        with_sound = result["video"][:-4] + "-sound.mp4"
        if mux_sound(result["video"], job["driving_video"], job.get("start", 0.0), n / fps, with_sound):
            swap_sound(with_sound, result["video"])
    report("done", 1.0, **result)
    return result

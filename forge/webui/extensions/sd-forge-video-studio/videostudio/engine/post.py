"""Finishing passes on the decoded frames: FILM in-between frames (16 -> 32 fps) and enlargement, by NVIDIA's RTX Video
Super Resolution or by Real-ESRGAN.

Both reuse files Forge already has: Deforum's TorchScript FILM model (models/Deforum/film_interpolation/
film_net_fp16.pt, the one AnimateDiff calls) and the Real-ESRGAN weights in models/RealESRGAN, loaded once
through Spandrel. Interpolation runs first, at the small size, where it is four times cheaper.
"""

import os
import subprocess
import threading

import numpy as np
import torch
import torch.nn.functional as F


def film_room(height, width):
    """FILM's memory for one new frame of height x width (fp16): measured 0.64 GB at 480x864, 1.14 at 672x1216 and
    2.14 at 960x1728 (2026-12-21), with a margin."""
    return int((0.2 + 2.2 * height * width / (960 * 1728)) * 2**30)


def film_strips(height, width, free):
    """How many strips, across the frame's height, FILM works on at a time so that one fits in `free` bytes: in a job
    that drew with MiniMax-H3, ComfyUI's dynamic memory still held most of the card, and FILM at 960x1728 spilled into
    the computer's memory: over 7 s a frame instead of 0.7 (2026-12-21)."""
    strips = 1
    while strips < 8 and film_room(height // strips + 2 * FILM_OVERLAP, width) > free:
        strips *= 2
    return strips


FILM_OVERLAP = 64        # pixels each strip reaches into its neighbours: more than a frame's motion at this size


def card_free(device):
    """Bytes free on the card, counting what torch keeps for itself but does not use."""
    try:
        free, _ = torch.cuda.mem_get_info(device)
        return free + torch.cuda.memory_reserved(device) - torch.cuda.memory_allocated(device)
    except Exception:
        return 2**40


@torch.inference_mode()
def film_double(frames, model_path, device, report=None):
    """frames: uint8 [T, H, W, 3] -> [2T - 1, H, W, 3] with a FILM frame between every pair. In strips across the
    height when the card has no room for a whole frame (film_strips)."""
    torch.cuda.empty_cache()
    model = torch.jit.load(model_path, map_location="cpu").half().to(device).eval()
    t, h, w, _ = frames.shape
    strips = film_strips(h, w, card_free(device))
    step = -(-h // strips)
    parts = [(max(0, i * step - FILM_OVERLAP), min(h, (i + 1) * step + FILM_OVERLAP)) for i in range(strips)]
    if strips > 1:
        print(f"FILM in {strips} strips of {w}x{parts[0][1] - parts[0][0]}: "
              f"{card_free(device) / 2**30:.2f} GB free on the card", flush=True)
    # each strip's share of the rows it covers: 1 in its own part, falling off over the overlap toward a neighbour
    weights = []
    for top, bottom in parts:
        y = np.arange(top, bottom, dtype=np.float32)
        rise = np.clip((y - top + 1) / FILM_OVERLAP, 0, 1) if top > 0 else np.ones_like(y)
        fall = np.clip((bottom - y) / FILM_OVERLAP, 0, 1) if bottom < h else np.ones_like(y)
        weights.append(torch.from_numpy(np.minimum(rise, fall)).to(device).view(1, 1, -1, 1))

    def prep(f):
        x = torch.from_numpy(f).to(device).permute(2, 0, 1).unsqueeze(0).half() / 255.0
        ph, pw = (64 - x.shape[2] % 64) % 64, (64 - x.shape[3] % 64) % 64
        return F.pad(x, (pw // 2, pw - pw // 2, ph // 2, ph - ph // 2), mode="replicate"), ph, pw

    out = np.empty((2 * t - 1, h, w, 3), dtype=np.uint8)
    out[0] = frames[0]
    prev = [prep(frames[0][top:bottom]) for top, bottom in parts]
    dt = torch.full((1, 1), 0.5, device=device, dtype=torch.float16)
    for i in range(1, t):
        cur = [prep(frames[i][top:bottom]) for top, bottom in parts]
        total = torch.zeros(1, 3, h, w, device=device)
        share = torch.zeros(1, 1, h, w, device=device)
        for (top, bottom), weight, (a, ph, pw), (b, _, _) in zip(parts, weights, prev, cur):
            mid = model(a, b, dt).clamp(0, 1)[:, :, ph // 2:ph // 2 + bottom - top, pw // 2:pw // 2 + w].float()
            total[:, :, top:bottom] += mid * weight
            share[:, :, top:bottom] += weight
        mid = total / share.clamp_min(1e-6)
        out[2 * i - 1] = (mid[0].permute(1, 2, 0) * 255).round().byte().cpu().numpy()
        out[2 * i] = frames[i]
        prev = cur
        if report and i % 8 == 0:
            report(i / (t - 1))
    del model
    torch.cuda.empty_cache()
    return out


@torch.inference_mode()
def smooth_from_plain(big, small, threshold=2.0, grow=3):
    """Over smooth areas (sky, haze, smoke, snow: little detail in the small frame) and a few pixels around them,
    the enlarged frame is a plain Lanczos enlargement of the small one. Real-ESRGAN adds nothing there, and along
    their edges it drew an outline: a dark line along a distant ridge against the sky, measured 3.2 levels deep
    (18 at worst) where the plain enlargement has 0.7. Textured areas keep Real-ESRGAN. big, small: uint8 [T, H, W, 3],
    changed in place."""
    import cv2  # here, not at the top: the MiniMax-H3 and LTX engines run finish() without OpenCV

    th, tw = big.shape[1:3]
    k5 = np.ones((5, 5), np.uint8)
    kg = np.ones((2 * grow + 1,) * 2, np.uint8)
    for i in range(len(big)):
        L = small[i].astype(np.float32).mean(axis=2)
        t = cv2.GaussianBlur(np.abs(L - cv2.GaussianBlur(L, (0, 0), 1.0)), (0, 0), 2.0)
        sm = cv2.morphologyEx((t < threshold).astype(np.uint8), cv2.MORPH_OPEN, k5)  # areas, not lone pixels
        if not sm.any():
            continue
        w = cv2.GaussianBlur(cv2.dilate(sm, kg).astype(np.float32), (0, 0), 1.0)
        w = cv2.resize(w, (tw, th), interpolation=cv2.INTER_LINEAR)[..., None]
        plain = cv2.resize(small[i], (tw, th), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
        big[i] = np.clip(big[i] * (1 - w) + plain * w + 0.5, 0, 255).astype(np.uint8)
    return big


def rtx_parts(model):
    """("the Python that has nvidia-vfx", "a Real-ESRGAN file for when it fails") of "rtx|python|file", else None."""
    parts = str(model or "").split("|")
    return (parts[1], parts[2] if len(parts) > 2 else "") if parts[0] == "rtx" and len(parts) > 1 else None


def can_enlarge(model):
    rtx = rtx_parts(model)
    return os.path.isfile(rtx[0] if rtx else str(model or ""))


def enlarge_rtx(frames, python, scale, report=None):
    """RTX Video Super Resolution on every frame (rtx_enlarge.py, 12 ms a frame where Real-ESRGAN takes 500 on an RTX
    3070 Laptop; it keeps the weave of a shirt that Real-ESRGAN smooths away). None when it cannot run here."""
    t, h, w, _ = frames.shape
    tw, th = int(round(w * scale / 2)) * 2, int(round(h * scale / 2)) * 2
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rtx_enlarge.py")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    said = []
    try:
        proc = subprocess.Popen([python, script, str(w), str(h), str(tw), str(th)], stdin=subprocess.PIPE, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as error:
        print(f"RTX Video Super Resolution did not start: {error}", flush=True)
        return None

    def feed():
        try:
            for frame in frames:
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
        except OSError:
            pass    # it ended early; its exit code says so

    for job in (feed, lambda: said.append(proc.stderr.read())):
        threading.Thread(target=job, daemon=True).start()
    out, size = np.empty((t, th, tw, 3), dtype=np.uint8), th * tw * 3
    try:
        for i in range(t):
            data = proc.stdout.read(size)
            if len(data) < size:
                proc.wait(30)
                why = (said[0] if said else b"").decode("utf-8", "replace").strip()[-400:]
                print(f"RTX Video Super Resolution stopped at frame {i + 1} of {t}: {why}", flush=True)
                return None
            out[i] = np.frombuffer(data, np.uint8).reshape(th, tw, 3)
            if report and i % 8 == 0:
                report(i / t)
        proc.wait(30)
    finally:
        if proc.poll() is None:
            proc.kill()
    return out


def enlarge(frames, model_path, scale, device, report=None):
    """RTX Video Super Resolution, Real-ESRGAN (or any Spandrel model) on every frame; exactly `scale` x the input."""
    rtx = rtx_parts(model_path)
    if rtx:
        out = enlarge_rtx(frames, rtx[0], scale, report)
        if out is not None:
            return out
        model_path = rtx[1]
        if not os.path.isfile(model_path):
            return frames
    return enlarge_model(frames, model_path, scale, device, report)


@torch.inference_mode()
def enlarge_model(frames, model_path, scale, device, report=None):
    import spandrel
    desc = spandrel.ModelLoader(device="cpu").load_from_file(model_path)
    model = desc.model.to(device).half().eval()
    t, h, w, _ = frames.shape
    tw, th = int(round(w * scale / 2)) * 2, int(round(h * scale / 2)) * 2
    out = np.empty((t, th, tw, 3), dtype=np.uint8)
    for i in range(t):
        x = torch.from_numpy(frames[i]).to(device).permute(2, 0, 1).unsqueeze(0).half() / 255.0
        y = model(x).float()
        if y.shape[-2:] != (th, tw):
            y = F.interpolate(y, size=(th, tw), mode="bicubic", antialias=True, align_corners=False)
        out[i] = (y[0].clamp(0, 1).permute(1, 2, 0) * 255).round().byte().cpu().numpy()
        if report and i % 8 == 0:
            report(i / t)
    del model
    torch.cuda.empty_cache()
    return out

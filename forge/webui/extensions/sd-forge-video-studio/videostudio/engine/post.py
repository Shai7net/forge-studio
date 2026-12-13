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


@torch.inference_mode()
def film_double(frames, model_path, device, report=None):
    """frames: uint8 [T, H, W, 3] -> [2T - 1, H, W, 3] with a FILM frame between every pair."""
    model = torch.jit.load(model_path, map_location="cpu").half().to(device).eval()
    t, h, w, _ = frames.shape
    ph, pw = (64 - h % 64) % 64, (64 - w % 64) % 64

    def prep(f):
        x = torch.from_numpy(f).to(device).permute(2, 0, 1).unsqueeze(0).half() / 255.0
        return F.pad(x, (pw // 2, pw - pw // 2, ph // 2, ph - ph // 2), mode="replicate")

    out = np.empty((2 * t - 1, h, w, 3), dtype=np.uint8)
    out[0] = frames[0]
    prev = prep(frames[0])
    dt = torch.full((1, 1), 0.5, device=device, dtype=torch.float16)
    for i in range(1, t):
        cur = prep(frames[i])
        mid = model(prev, cur, dt).clamp(0, 1)
        mid = mid[:, :, ph // 2:ph // 2 + h, pw // 2:pw // 2 + w]
        out[2 * i - 1] = (mid[0].permute(1, 2, 0).float() * 255).round().byte().cpu().numpy()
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

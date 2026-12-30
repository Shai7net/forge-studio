"""SeedVR2 (ByteDance, Apache-2.0): a video drawn again, sharp, at a larger size, in one step. Run with ComfyUI's own
SeedVR2 nodes (comfy_extras/nodes_seedvr.py), the way its template "Upscale Video (SeedVR2 3B Int8)" wires them:
lanczos to the new size, padded to 16 px and 4n+1 frames, encoded in tiles, cut into stretches of time that fit the
card, one euler step each, joined with a crossfade, decoded in tiles and cropped back; of what it drew, only the fine
detail is kept over the drawing's own light and colour (detail_only). Used for MiniMax-H3's drawn place (Replace the
environment, 2026-12-22): H3 draws it at 480p, and an enlarger only makes the soft drawing bigger; SeedVR2 draws the
leaves, bark and gravel again at the finished size.

Runs inside the H3 worker (fibo2's Python, ComfyUI already on sys.path: h3_pipeline.backend())."""
import time

# The VAE's tiles: at most this many px along a side, and just as many as cover it (tile_of). Smaller ones (the
# template's 512) only add overlap to work through. 960x1728, RTX 3070 Laptop, 2026-12-22: encode 1.0 s a frame, decode
# 2.2, 2.6 GB. Time is the VAE's own (MemoryState slicing).
LARGEST_TILE = 1024
TILE_OVERLAP = 64
# The model sees stretches of this many film frames (4n+1), the next length when one does not fit. ComfyUI's "auto"
# keeps 8.5 GB aside first, so on an 8 GB card it cuts the video into single frames, each drawn without knowing the one
# before it. One step at 960x1728: 49 frames 13 s and 4.1 GB, 33 frames 9 s and 2.9, 17 frames 5 s and 1.6.
STRETCHES = (49, 33, 17)
CHUNK_OVERLAP = 1         # latent frames (4 film frames) shared by two stretches of time, crossfaded
KEEP_ABOVE = 4.0          # px (Gaussian sigma) at the new size: light and colour broader than this stay the drawing's


class fast_conv3d:
    """ComfyUI's SeedVR2 VAE takes comfy_kitchen's fp16 conv3d only when fp16 accumulation is allowed; otherwise it
    calls F.conv3d, and PyTorch 2.9 for Windows runs that without cuDNN: 5 frames at 960x1728 did not encode in five
    minutes and asked for 28 GB (2026-12-22). With the kitchen: 8 s and 1.1 GB. Only around the VAE: the model's own
    sums stay as they are."""

    def __enter__(self):
        import torch
        self.matmul = torch.backends.cuda.matmul
        self.was = getattr(self.matmul, 'allow_fp16_accumulation', False)
        self.matmul.allow_fp16_accumulation = True

    def __exit__(self, *_):
        self.matmul.allow_fp16_accumulation = self.was


def detail_only(drawn, plate, sigma=None, chunk=8):
    """SeedVR2's frames (N x H x W x 3, 0..1, CPU) with the light and colour of `plate` (the lanczos-enlarged drawing,
    same size): only SeedVR2's fine detail is taken. The compositor lights the filmed people by the drawing's light
    around them, so the place must keep it to the level; and ComfyUI's own colour match (SeedVR2PostProcessing) held
    11.9 GB of an 8 GB card for 33 frames after the VAE (2026-12-22). This is 8 frames at a time."""
    import torch
    from . import h3_edit
    sigma = KEEP_ABOVE if sigma is None else sigma
    out = torch.empty(drawn.shape, dtype=torch.uint8)
    for i in range(0, len(drawn), chunk):
        d = drawn[i:i + chunk].cuda().float().movedim(-1, 1)
        p = plate[i:i + chunk].cuda().float().movedim(-1, 1)
        both = h3_edit.blur(torch.cat([p, d]), sigma)
        kept = (d + both[:len(p)] - both[len(p):]).clamp_(0, 1)
        out[i:i + chunk] = kept.mul_(255).round_().to(torch.uint8).movedim(1, -1).cpu()
    return out


def tile_of(length, largest=None, overlap=None):
    """The tile along a side of `length` px: the fewest tiles of at most `largest`, all of one size, that cover it."""
    largest, overlap = largest or LARGEST_TILE, TILE_OVERLAP if overlap is None else overlap
    count = 1 if length <= largest else -(-(length - overlap) // (largest - overlap))
    return -(-(length + (count - 1) * overlap) // count // 8) * 8


def stretches(area, card):
    """STRETCHES that fit a card of `card` bytes for frames of `area` px, longest first; always at least the shortest.
    Chosen beforehand: Windows gives a full card the PC's memory instead of an error, and the step only crawls."""
    fits = STRETCHES[0] * (960 * 1728 / area) * (card / 8e9)
    return [s for s in STRETCHES if s <= fits] or [STRETCHES[-1]]


def files_ready(files):
    import os
    return bool(files) and all(os.path.isfile(files.get(k) or '') for k in ('model', 'vae'))


def enlarge(frames, width, height, files, report=None, seed=0, sample=True):
    """_enlarge() in inference mode, as ComfyUI runs its nodes and the H3 worker its jobs; a script that calls this on
    its own need not remember it. Outside it the VAE keeps what training would need of every frame it has read: a
    five-second video filled an 8 GB card and went on for ever (2026-12-22)."""
    import torch
    torch.cuda.empty_cache()        # what the clean-up of the place left with PyTorch
    with torch.inference_mode():
        return _enlarge(frames, width, height, files, report, seed, sample)


def _enlarge(frames, width, height, files, report, seed, sample):
    """`frames` N x h x w x 3 (uint8, numpy) -> N x height x width x 3 (uint8). `files`: dict(model=, vae=) paths.
    `report(progress 0..1, note)`. sample=False only encodes and decodes (a check of the VAE's way, no model)."""
    import numpy as np
    import torch
    import comfy.model_management as mm
    import comfy.sd
    import comfy.utils
    import nodes
    from comfy_extras.nodes_seedvr import (SeedVR2Conditioning, SeedVR2Preprocess, SeedVR2TemporalChunk,
                                          SeedVR2TemporalMerge)

    def told(progress, note=''):
        if report:
            report(min(1.0, max(0.0, progress)), note)

    peaks = []

    def peak(stage):
        """The most the card held in `stage`, for the worker's log."""
        peaks.append(f"{stage} {torch.cuda.max_memory_allocated() / 2**30:.1f}")
        torch.cuda.reset_peak_memory_stats()

    torch.cuda.reset_peak_memory_stats()
    started, count = time.time(), len(frames)
    images = torch.from_numpy(np.ascontiguousarray(frames)).float().div_(255)
    resized = torch.cat([comfy.utils.common_upscale(images[i:i + 16].movedim(-1, 1), width, height, 'lanczos',
                                                    'disabled').movedim(1, -1) for i in range(0, count, 16)])
    del images
    padded = SeedVR2Preprocess.execute(resized).result[0]
    told(0.02, 'SeedVR2: reading the drawing')
    vae = comfy.sd.VAE(sd=comfy.utils.load_torch_file(files['vae']))
    with fast_conv3d():
        tile_y, tile_x = tile_of(padded.shape[-3]), tile_of(padded.shape[-2])
        latent = {'samples': vae.encode_tiled(padded, tile_x=tile_x, tile_y=tile_y, overlap=TILE_OVERLAP)}
    del padded
    peak('encode')
    encoded = time.time()
    told(0.3, 'SeedVR2: drawing again')
    if sample:
        model = comfy.sd.load_diffusion_model(files['model'])
        mm.soft_empty_cache()
        lengths = stretches(width * height, torch.cuda.get_device_properties(0).total_memory)
        for frames_at_once in lengths:
            chunks, overlap = SeedVR2TemporalChunk.execute(
                latent, CHUNK_OVERLAP, {'chunking_mode': 'manual', 'frames_per_chunk': frames_at_once}).result
            drawn = []
            try:
                for i, chunk in enumerate(chunks):
                    positive, negative = SeedVR2Conditioning.execute(model, chunk).result
                    drawn.append(nodes.common_ksampler(model, seed, 1, 1.0, 'euler', 'simple', positive, negative,
                                                       chunk, denoise=1.0)[0])
                    told(0.3 + 0.08 * (i + 1) / len(chunks), f'SeedVR2: part {i + 1} of {len(chunks)}')
                break
            except torch.OutOfMemoryError:
                if frames_at_once == lengths[-1]:
                    raise
                print(f"SeedVR2: {frames_at_once} frames at once do not fit; fewer", flush=True)
            mm.soft_empty_cache()
        latent = SeedVR2TemporalMerge.execute(drawn, [overlap]).result[0] if len(drawn) > 1 else drawn[0]
        del model, drawn, chunks
        mm.unload_all_models()
        mm.soft_empty_cache()
    peak('draw')
    sampled = time.time()
    told(0.38, 'SeedVR2: turning it into frames')
    with fast_conv3d():
        decoded = vae.decode_tiled(latent['samples'], tile_x=tile_x // 8, tile_y=tile_y // 8, overlap=TILE_OVERLAP // 8)
        decoded = decoded.reshape(-1, *decoded.shape[-3:])
    del vae, latent
    mm.soft_empty_cache()
    peak('decode')
    out = detail_only(decoded[:count, :height, :width].cpu(), resized).numpy()
    peak('colour')
    print(f"SeedVR2 {count} frames to {width}x{height}: encode {encoded - started:.0f} s, draw "
          f"{sampled - encoded:.0f} s, decode {time.time() - sampled:.0f} s; most GB on the card: {', '.join(peaks)}",
          flush=True)
    told(1.0)
    return out

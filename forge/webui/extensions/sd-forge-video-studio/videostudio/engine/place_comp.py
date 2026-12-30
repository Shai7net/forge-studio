"""Replace the environment with MiniMax-H3, the finish: the filmed people over the new place at the size of the
finished video, put there the way a compositor puts a filmed actor into a new background.

The model draws at 480p on 8 GB. Until 2026-12-21 the people were taken from the film at that size too and the whole
picture was enlarged at the end ("blurry, not matched, she brightens and darkens as she walks"): soft faces, a band
of the old street around hair and shoulders, and light measured on the model's redrawn people, which waver, followed
within a third of a second. Here:
  - the place is the model's drawing, enlarged on its own (RTX Video Super Resolution or Real-ESRGAN);
  - the people are the film read again at the finished size, with the matte RVM made at that size (prepare);
  - every edge pixel loses the colour of the filmed street behind it, estimated from the street just outside the
    people, so no light or dark outline of the old place stays on the new one;
  - the new place's light reaches the people as broad light that changes over a second or more, as light in one place
    does while people walk through it, never from one drawn frame to the next;
  - a little of the blurred place over the people's edges (light wrap), and the film's grain over the place, make the
    two layers one picture.
Torch and numpy only: MiniMax-H3's environment has no OpenCV."""
import subprocess

import numpy as np

STEADY_SECONDS = 1.0     # how slowly the people's new light may change (the sigma of its smoothing over time)
WRAP = 0.3               # how much of the place's light falls over the people's edges
BLOCK = 8                # frames on the card at a time (960x1728: about 0.6 GB with everything)
MOST_GRAIN = 0.012       # never more grain than this is added to the place (3 levels of 255)


def finished_size(width, height, scale):
    """The finished video's size for a drawing of width x height enlarged `scale` times, as post.enlarge makes it."""
    return int(round(width * scale / 2)) * 2, int(round(height * scale / 2)) * 2


class Film:
    """The film's frames at width x height, read in order, the same frames prepare read at the model's size (the same
    ffmpeg filter, start and length), a few at a time: thirty seconds at full size would be gigabytes."""

    def __init__(self, path, width, height, fps, start=0.0, seconds=None):
        from .pipeline import ffmpeg_exe
        cmd = [ffmpeg_exe(), "-loglevel", "error"]
        if start:
            cmd += ["-ss", f"{float(start):.9f}"]
        cmd += ["-i", path]
        if seconds:
            cmd += ["-t", f"{float(seconds):.9f}"]
        cmd += ["-vf", f"fps=fps={fps}:round=near,setpts=PTS-STARTPTS,scale={width}:{height}:flags=lanczos",
                "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.shape = (height, width, 3)
        self.last = None
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def take(self, count):
        """The next `count` frames (uint8, count x H x W x 3); past the film's end its last frame again."""
        size, out = int(np.prod(self.shape)), []
        for _ in range(count):
            data = self.proc.stdout.read(size) if self.proc else b""
            if len(data) == size:
                self.last = np.frombuffer(data, np.uint8).reshape(self.shape)
            elif self.last is None:
                raise RuntimeError("The video gave no frames at the finished size.")
            out.append(self.last)
        return np.stack(out)

    def close(self):
        if self.proc:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait()
            self.proc = None


def film_size(path):
    """The video's width and height as its frames come out (a phone's rotation applied), or None."""
    import re
    from .pipeline import ffmpeg_exe
    try:
        said = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path, "-frames:v", "1", "-vf", "showinfo",
                               "-f", "null", "-"], capture_output=True, text=True, errors="replace", timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stderr
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"\bs:(\d+)x(\d+)", said)
    return (int(found.group(1)), int(found.group(2))) if found else None


class Enlarged:
    """A Film read at the size of the filmed video itself and enlarged to width x height by `enlarge(frames, scale)`
    (the job's enlarger, RTX Video Super Resolution by default): a video smaller than the finished one, stretched by
    ffmpeg, left the people softer than their new place. Enlarges `ahead` frames at a time (the enlarger is a process
    of its own)."""

    def __init__(self, path, width, height, fps, start, seconds, small, enlarge, ahead=48):
        self.film = Film(path, small[0], small[1], fps, start, seconds)
        self.size, self.small, self.enlarge, self.ahead = (width, height), small, enlarge, ahead
        self.ready = np.empty((0, height, width, 3), np.uint8)

    def take(self, count):
        while len(self.ready) < count:
            frames = self.film.take(self.ahead)
            big = self.enlarge(frames, self.size[1] / self.small[1])
            if big is None or big.shape[1:3] != (self.size[1], self.size[0]):
                big = stretched(frames if big is None else big, *self.size)
            self.ready = np.concatenate([self.ready, big])
        out, self.ready = self.ready[:count], self.ready[count:]
        return out

    def close(self):
        self.film.close()


def stretched(frames, width, height):
    """uint8 frames to width x height (bicubic, with antialiasing when smaller)."""
    import torch
    import torch.nn.functional as F
    x = torch.from_numpy(frames).movedim(-1, 1).float()
    x = F.interpolate(x, (height, width), mode="bicubic", align_corners=False, antialias=True)
    return x.clamp(0, 255).round().byte().movedim(1, -1).numpy()


def people_source(job, width, height, enlarge_by):
    """Where the filmed people come from at width x height: the video read at that size, or, when the video itself is
    smaller (by more than a twentieth), read at its own size and enlarged as the place is."""
    fps, start, seconds = int(job.get("fps", 24)), job.get("start", 0.0), job.get("seconds")
    own = film_size(job["driving_video"]) if enlarge_by else None
    if own and own[0] < 0.95 * width and own[1] < 0.95 * height:
        k = min(own[0] / width, own[1] / height)
        small = (max(2, int(round(width * k / 2)) * 2), max(2, int(round(height * k / 2)) * 2))
        return Enlarged(job["driving_video"], width, height, fps, start, seconds, small, enlarge_by)
    return Film(job["driving_video"], width, height, fps, start, seconds)


def soft(x, sigma):
    """Gaussian blur of N x C x H x W; a wide one is made at a smaller size, where it costs the same and looks the same."""
    import torch.nn.functional as F
    from .h3_edit import blur
    if sigma <= 0.3:
        return x
    if sigma <= 6:
        return blur(x, sigma)
    step = int(sigma // 3)
    small = F.avg_pool2d(x, step, ceil_mode=True)
    return F.interpolate(blur(small, sigma / step), size=x.shape[-2:], mode="bilinear", align_corners=False)


def fill(values, known):
    """values (N x C x H x W) spread from where `known` (N x 1 x H x W, 0..1) says they are into everywhere else: each
    pixel takes the known ones nearest to it (averaged down a pyramid, filled back up)."""
    import torch.nn.functional as F
    levels, v, w = [], values * known, known
    while max(w.shape[-2:]) > 1:       # up to one pixel: every part of the frame then has something to take
        levels.append((v, w))
        v, w = F.avg_pool2d(v, 2, ceil_mode=True), F.avg_pool2d(w, 2, ceil_mode=True)
    out = v / w.clamp_min(1e-6)
    for i, (v, w) in enumerate(reversed(levels)):
        up = F.interpolate(out, size=v.shape[-2:], mode="bilinear", align_corners=False)
        sure = w if i == len(levels) - 1 else (w * 4).clamp(max=1)
        out = v / w.clamp_min(1e-6) * sure + up * (1 - sure)
    return out


def distances(people, reach):
    """How far (pixels, up to `reach`) each pixel is from the people (N x H x W bool): 0 on them. Grown a pixel at a
    time, a cross and a square in turn, which is close to round."""
    import torch
    import torch.nn.functional as F
    far = torch.full(people.shape, float(reach), device=people.device)
    grown = people.float()[:, None]
    far[people] = 0
    cross = torch.tensor([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=grown.dtype, device=grown.device)[None, None]
    for d in range(1, reach):
        grown = (F.conv2d(grown, cross, padding=1) > 0).float() if d % 2 else F.max_pool2d(grown, 3, 1, 1)
        far = torch.where((grown[:, 0] > 0) & (far == reach), torch.full_like(far, float(d)), far)
    return far


GLOW_REACH = 0.085       # how far out from the people a glow is looked for, as a share of the frame's short side
GLOW_TILES = (6, 4)      # rows, columns: the glow is measured in each part of the frame on its own
GLOW_SECONDS = 0.5       # and smoothed over time this much (it moves with the people)


def glow(place, people, cuts=(), fps=24):
    """How much lighter (log, the same for the three colours; never below 0) the model drew the new place next to the people than a little
    further out: N x 3 x h x w. MiniMax-H3 draws a soft light outline around people it leaves as filmed (2026-12-21:
    +20 levels 6 px out at 480p, gone by 30); a true place does not care how far it is from them. Measured per part of
    the frame and per distance, smoothed over time, so the leaves and trunks in the band keep their own light.
    `place` N x 3 x h x w (0..1), `people` N x h x w (0..1) at the model's size."""
    import torch
    n, _, h, w = place.shape
    reach = max(8, round(GLOW_REACH * min(h, w)))
    ty, tx = GLOW_TILES
    log = (place + 0.03).log()
    dist = distances(people > 0.5, reach + 1).round().long().clamp(0, reach)
    tile = ((torch.arange(h, device=place.device) * ty // h)[:, None] * tx
            + (torch.arange(w, device=place.device) * tx // w)[None]).expand(n, h, w)
    key = (tile * (reach + 1) + dist).reshape(n, -1)
    bins = ty * tx * (reach + 1)
    sums = torch.zeros(n, 3, bins, device=place.device).scatter_add_(2, key[:, None].expand(n, 3, -1), log.reshape(n, 3, -1))
    counts = torch.zeros(n, bins, device=place.device).scatter_add_(1, key, torch.ones_like(key, dtype=log.dtype))
    sums, counts = sums.view(n, 3, ty * tx, reach + 1), counts.view(n, 1, ty * tx, reach + 1)
    # over time first (the glow follows the people), within each shot
    t = torch.arange(n, device=place.device)
    shot = sum(((t >= int(c)).long() for c in cuts), torch.zeros_like(t))
    sigma = max(1.0, GLOW_SECONDS * fps)
    near = torch.exp(-(t[:, None] - t[None]).float() ** 2 / (2 * sigma ** 2)) * (shot[:, None] == shot[None])
    near = near / near.sum(1, keepdim=True)
    sums, counts = (torch.einsum('ts,s...->t...', near, x) for x in (sums, counts))
    mean = sums / counts.clamp_min(1e-3)
    outer = slice(round(0.75 * reach), reach + 1)
    base = (sums[..., outer].sum(-1) / counts[..., outer].sum(-1).clamp_min(1e-3))[..., None]
    # a ring in a part of the frame needs some pixels to be measured, and the part some place beyond it to compare with
    sure = (counts / 20).clamp(0, 1) * (counts[..., outer].sum(-1, keepdim=True) > 200)
    lift = ((mean - base) * sure)
    lift[..., outer] = 0
    lift[..., 0] = lift[..., 1]                    # under the people's own edge: as just outside it
    # only light is taken off: darker near the people is the shadow the model drew at their feet, and lifting it
    # drew a golden line round the shoes (2026-12-21, x1.4 at the back shoe)
    # and the same of every colour, what all three have: taken colour by colour, grey asphalt between red leaves and a
    # trouser leg lost its green and came out pink (2026-12-22)
    lift = lift.clamp(0, 0.6).amin(1, keepdim=True).expand(-1, 3, -1, -1)
    # and only what looks like a glow: the model draws it all round the people, so no part of the frame has much more of
    # it than the middle one of them all (a sunny lawn beside a coat was dimmed by 0.6), it only weakens outwards, and
    # it ends softly (the dimmed lawn ended at a line, which SeedVR2 drew sharp; 2026-12-22)
    measured = torch.where(sure > 0.5, lift, torch.full_like(lift, float('nan')))
    middle = torch.nanmedian(measured, dim=2, keepdim=True).values.nan_to_num(0)
    lift = torch.minimum(lift, 1.3 * middle + 0.05)
    lift = torch.cummin(lift, dim=-1).values
    ring = torch.arange(reach + 1, device=place.device) / (0.75 * reach)
    lift = lift * ((1 - ring) / 0.5).clamp(0, 1)
    # per pixel: its distance's lift, between the nearest parts' centres
    fy = ((torch.arange(h, device=place.device) + 0.5) * ty / h - 0.5).clamp(0, ty - 1)
    fx = ((torch.arange(w, device=place.device) + 0.5) * tx / w - 0.5).clamp(0, tx - 1)
    y0, x0 = fy.floor().long(), fx.floor().long()
    y1, x1 = (y0 + 1).clamp(max=ty - 1), (x0 + 1).clamp(max=tx - 1)
    wy, wx = (fy - y0)[:, None], (fx - x0)[None]
    out = torch.zeros_like(place)
    for yy, xx, wgt in ((y0, x0, (1 - wy) * (1 - wx)), (y0, x1, (1 - wy) * wx), (y1, x0, wy * (1 - wx)), (y1, x1, wy * wx)):
        idx = ((yy[:, None] * tx + xx[None]) * (reach + 1)).expand(n, h, w) + dist
        out += torch.gather(lift.reshape(n, 3, -1), 2, idx.reshape(n, 1, -1).expand(n, 3, -1)).view(n, 3, h, w) * wgt
    return out


def filler(path):
    """LaMa (Suvorov et al., Apache-2.0; big-lama.safetensors, the one the Cleaner extension uses) as
    fill(place N x 3 x h x w 0..1, hole N x 1 x h x w 0/1) -> the place with the holes painted from what is round them.
    None without the file, or when it does not load: copies_in_place() then has its own simpler way."""
    import os
    import torch
    if not path or not os.path.isfile(path):
        return None
    try:
        import spandrel
        from safetensors import safe_open
        with safe_open(path, framework="pt") as f:      # the file also has the weights of its training's test
            state = {k: f.get_tensor(k) for k in f.keys() if k.startswith("generator.")}
        # eval(): spandrel leaves it training, and its batch norms then shift every fill by 70 to 120 levels
        model = spandrel.ModelLoader(device="cuda").load_from_state_dict(state).eval()
    except Exception as error:  # noqa: BLE001 - the plate is made without it, as before
        print(f"LaMa could not be loaded ({type(error).__name__}: {str(error)[:200]})", flush=True)
        return None

    @torch.no_grad()
    def fill_in(place, hole):
        return torch.cat([model(place[i:i + 1].float(), hole[i:i + 1].float()) for i in range(len(place))]).clamp(0, 1)

    return fill_in


def grown(mask, by):
    import torch.nn.functional as F
    return F.max_pool2d(mask, 2 * by + 1, 1, by)


PAINTED = 0.023          # how far round the people and their copies the place is painted anew, share of the short side


def shifted(picture, flow, mode="bilinear"):
    """`picture` (1 x C x h x w) read at each pixel + `flow` (1 x 2 x h x w: x, y in px)."""
    import torch
    import torch.nn.functional as F
    h, w = picture.shape[-2:]
    y, x = torch.meshgrid(torch.arange(h, device=picture.device), torch.arange(w, device=picture.device), indexing="ij")
    at = torch.stack([(x + flow[0, 0]) * 2 / (w - 1) - 1, (y + flow[0, 1]) * 2 / (h - 1) - 1], -1)[None]
    return F.grid_sample(picture, at.float(), mode=mode, padding_mode="border", align_corners=True)


def moved_by(before, now, seen_before, seen_now, levels=(8, 4, 2, 1), rounds=4):
    """How the place moved between two frames (the camera walks): flow so that shifted(before, flow) looks like `now`
    (both 1 x 1 x h x w, grey). Lucas and Kanade's least squares over a wide window, coarse to fine, only from where the
    place is seen in both; under the people the motion of what is round them goes on."""
    import torch
    import torch.nn.functional as F
    from . import h3_edit
    h, w = now.shape[-2:]
    flow = torch.zeros(1, 2, h // levels[0], w // levels[0], device=now.device)
    for level in levels:
        size = (h // level, w // level)
        a, b, ma, mb = (F.interpolate(x, size, mode="area") for x in (before, now, seen_before, seen_now))
        ma, mb = (ma > 0.99).float(), (mb > 0.99).float()
        if flow.shape[-2:] != size:
            grow = torch.tensor([size[1] / flow.shape[-1], size[0] / flow.shape[-2]], device=now.device)[None, :, None, None]
            flow = F.interpolate(flow, size, mode="bilinear", align_corners=False) * grow
        for _ in range(rounds):
            there = shifted(a, flow)
            gx = F.pad(there[..., 2:] - there[..., :-2], (1, 1)) / 2
            gy = F.pad(there[..., 2:, :] - there[..., :-2, :], (0, 0, 1, 1)) / 2
            off = b - there
            m = mb * (shifted(ma, flow) > 0.99) / (1 + (off / 0.06) ** 2)
            xx, xy, yy, xt, yt = h3_edit.blur(torch.cat([gx * gx, gx * gy, gy * gy, gx * off, gy * off], 1) * m, 10.0).split(1, 1)
            xx, yy = xx + 2e-5, yy + 2e-5               # nothing seen near here: what the coarser picture said stays
            det = xx * yy - xy * xy
            flow = flow + torch.cat([yy * xt - xy * yt, xx * yt - xy * xt], 1).div(det).clamp(-2, 2)
    return flow


class Steady:
    """The painted part of the place, steady from frame to frame. LaMa paints every frame on its own, and now and then it
    sees a hole of sky where the frame before had leaves: a white flash beside a face for five frames (2026-12-22). So
    a second, slow painting is kept: what stood there in the last frame, moved as the place moved, with a little of this
    frame's LaMa in it, and most of all what the drawing itself showed there a moment ago. Its broad light is what is
    used; the texture is this frame's LaMa, for the slow painting is smooth from being moved and averaged (its texture
    carried on as it was grew into black and white stripes within a second)."""
    BEND = 0.12             # the weight of one frame of LaMa; what is carried weighs up to 1
    FORGET = 0.95           # and loses this much a frame
    BROAD = 4.0             # px (Gaussian sigma, at 480p): light broader than this is steadied
    FLASH = 0.1             # where LaMa is this far off the slow painting, the slow painting itself is shown
    DOUBT = 0.8             # and that LaMa counts this much less in it: a flash is over before it is believed

    def __init__(self):
        self.last = None

    def flash(self, off, sigma):
        """0..1: where the broad light of two paintings is too far apart to be the same place."""
        from .h3_edit import blur
        return blur(((off.abs().amax(1, keepdim=True) - self.FLASH / 2) / (self.FLASH / 2)).clamp(0, 1), sigma / 2)

    def __call__(self, place, painted, hole):
        """One frame: the place as drawn, LaMa's, and the hole (1 x C x h x w). The place with the hole filled."""
        from .h3_edit import blur
        grey, seen, trust = place.mean(1, keepdim=True), 1 - hole, hole * self.BEND
        painted = place * seen + painted * hole
        slow = shown = painted
        if self.last is not None:
            before, grey_before, seen_before, trust_before = self.last
            sigma = self.BROAD * min(place.shape[-2:]) / 480
            flow = moved_by(grey_before, grey, seen_before, seen)
            carried = shifted(before, flow)
            # held to the drawing at the border of the hole: where the two can be compared, their difference goes on in
            near = blur(seen, 1.5 * sigma)
            carried = carried + blur((place - carried) * seen, 1.5 * sigma) / near.clamp_min(1e-3) * (near / 0.25).clamp(0, 1)
            weight = shifted(trust_before, flow).clamp(0, 1) * self.FORGET * hole
            trust = trust * (1 - self.DOUBT * self.flash(blur(carried - painted, sigma), sigma) * (weight > 0.05))
            slow = ((carried * weight + painted * trust) / (weight + trust).clamp_min(1e-6)).clamp(0, 1)
            slow = place * seen + slow * hole
            trust = (weight + trust).clamp(max=1)
            off = blur(slow - painted, sigma)
            flash = self.flash(off, sigma)
            shown = ((painted + off) * (1 - flash) + slow * flash).clamp(0, 1)
        self.last = (slow, grey, seen, trust * hole + seen)
        return place * seen + shown * hole


GROUND = 0.008           # and right under their feet only this far
FEET = 0.1               # how high up from a frame's lowest foot that goes, share of the frame's height


def under_feet(copies, reach):
    """1 on the ground up to `reach` px under the people (copies: N x 1 x h x w, 0 or 1), near the lowest of them."""
    import torch
    import torch.nn.functional as F
    height = copies.shape[-2]
    rows = torch.arange(height, device=copies.device).view(1, 1, height, 1)
    lowest = ((copies > 0.5).any(3, keepdim=True) * rows).amax(2, keepdim=True)
    below = F.max_pool2d(F.pad(copies, (0, 0, reach, 0)), (reach + 1, 1), 1)
    return below * (rows > lowest - FEET * height)


def like_the_shoe(place, copies, hole, reach):
    """1 where the drawing just outside the model's copies has their colour and not the ground's: the edge of a black
    sole that the outline missed. Kept as ground it lay under the lifted shoe as a dark smear (2026-12-23)."""
    shoe = peeled(place, 1 - grown(1 - copies, 1), reach + 6)
    ground = peeled(place, 1 - hole, reach + 6)
    way = shoe - ground
    size = (way * way).sum(1, keepdim=True)
    share = ((place - ground) * way).sum(1, keepdim=True) / size.clamp_min(1e-4)
    return ((share > 0.35) & (size > 0.03)).float()


SPLASH = (0.07, 0.16)    # how far from a sole a splash is looked for: up and down (share of the height), sideways (width)


def splashes(place, copies, hole, paint):
    """1 on the light patches the model draws on the ground round every step (N x 1 x h x w): on a wet street a pale ring
    in the water, which without the model's own shoe in it was a grey smear beside the filmed one (2026-12-23). Such a
    patch is much lighter than the ground LaMa (`paint`) sees there when all of it round the feet is hidden (2 to 6 times;
    sun beside shade is under 1.8), lighter than the legs above it (else it may be their reflection), and it ends near
    the shoe: the reflection of a neon sign or a strip of sun goes on beyond."""
    import torch
    import torch.nn.functional as F
    from .h3_edit import blur
    height, width = place.shape[-2:]
    rows = torch.arange(height, device=place.device).view(1, 1, height, 1)
    body = (copies > 0.5).float()
    low = (body * rows).amax((1, 2, 3), keepdim=True)
    up = max(1, round(0.03 * height))
    soles = body * (1 - F.pad(body, (0, 0, 0, up))[..., up:, :]) * (rows > low - FEET * height) * (low < height - 2)
    if not soles.any():
        return torch.zeros_like(body)
    tall, wide = round(SPLASH[0] * height), round(SPLASH[1] * width)
    zone = F.max_pool2d(soles, (2 * tall + 1, 2 * wide + 1), 1, (tall, wide))
    ground = paint(place, zone.maximum(hole))
    seen, sigma = 1 - hole, 3 * width / 480
    share = blur(seen, sigma).clamp_min(1e-3)
    light = blur(place.mean(1, keepdim=True) * seen, sigma) / share
    plain = blur(ground.mean(1, keepdim=True) * seen, sigma) / share
    legs = body * (rows > low - FEET * height)
    along = blur(torch.stack([(place.mean(1, keepdim=True) * legs).sum(2), legs.sum(2)], 1)[:, :, 0].reshape(-1, 2, 1, width),
                 0.05 * width)
    own = (along[:, :1] / along[:, 1:].clamp_min(1e-3)) * (along[:, 1:] > 1e-2)
    colour = blur(place * seen, sigma) / share
    grey = (colour.amax(1, keepdim=True) - colour.amin(1, keepdim=True)) < 0.72 * colour.amax(1, keepdim=True)
    pale = ((light - plain > 0.04) & (light > 1.8 * plain) & (light > 1.2 * own) & grey).float() * zone * seen
    least = max(1, round(5 * width / 480))

    def broad(mask, by=least):
        """Without what is thinner than twice `by`: leaves, drops, the lines on a road."""
        return grown(1 - grown(1 - mask, by), by) * mask

    # as light as that, in the whole frame, against the darkest ground near by: what of it lies outside the zone, and
    # all that hangs together with it in the same hue, is part of the place
    floor = blur(-F.max_pool2d(-F.avg_pool2d(light + hole, 4, ceil_mode=True), 2 * (wide // 4) + 1, 1, wide // 4), 2.0)
    floor = F.interpolate(floor, (height, width), mode="bilinear")
    alike = broad(((light > 1.6 * floor + 0.03) & grey).float() * seen)
    hue = colour / colour.sum(1, keepdim=True).clamp_min(1e-3)
    goes_on = alike * (1 - zone)
    carried = hue * goes_on                     # the hue it had out there, taken along
    for _ in range(2 * wide):
        near = F.avg_pool2d(goes_on, 5, 1, 2)
        its = F.avg_pool2d(carried, 5, 1, 2) / near.clamp_min(1e-6)
        same = (hue - its).abs().amax(1, keepdim=True) < 0.08
        more = alike * same * (near > 1e-6) * (1 - goes_on)
        if not more.any():
            break
        carried, goes_on = carried + its * more, goes_on + more
    pale = broad(broad(pale) * (1 - goes_on), round(1.4 * least))
    if len(pale) > 1:       # also two frames before and after, so that none comes and goes
        pale = F.max_pool3d(pale.movedim(0, 1)[None], (5, 1, 1), 1, (2, 0, 0))[0].movedim(1, 0)
    return pale


def painted_over(place, there, people, paint, steady=None, cuts=()):
    """The place (N x 3 x h x w, as drawn) with the people gone: the filmed ones, the model's copies of them (`there`,
    where they stand in the drawing) and the light outline round the copies are painted over by `paint` (filler()) from
    the place round them. The filmed people come on top; their soft edge then shows the place that goes on behind them.
    At 480p the outline is gone 11 px out: with 5 or 8 it stayed in sight and was painted on, a white line beside the
    legs (2026-12-22). Right under the feet the drawing itself is kept: it has their shadow there, and on a wet street
    their reflection. Painted over, the reflection of a sole was cut off and lay under the foot like a hoof
    (2026-12-23); what looks like the shoe itself is painted over there too. `steady`: a Steady() for frames in order; `cuts`: which of these frames start a new shot."""
    import torch
    from . import h3_edit
    around = max(3, round(PAINTED * min(place.shape[-2:])))
    copies = there[:, None].float().maximum((people[:, None] > 0.02).float())
    hole = grown(copies, around)
    under = under_feet(copies, around)
    if under.any():
        close = grown(copies, max(1, round(GROUND * min(place.shape[-2:]))))
        hole = hole * (1 - under * (1 - close.maximum(grown(like_the_shoe(place, copies, hole, around) * under, 2))))
        hole = hole.maximum(grown(splashes(place, copies, hole, paint), max(2, around - 2)))
    take = h3_edit.blur(hole, 1.0) * hole
    painted = paint(place, hole)
    if steady is not None:
        filled = []
        for i in range(len(place)):
            if i in cuts:
                steady.last = None
            filled.append(steady(place[i:i + 1], painted[i:i + 1], hole[i:i + 1]))
        painted = torch.cat(filled)
    return place * (1 - take) + painted * take


COPY_REACH = 0.08        # how far from the filmed people a part of the model's copy is looked for, share of the short side


def spread_points(mask, count=10):
    """`count` points (x, y) well inside a mask (h x w, bool), as far from each other as they go: a head, both hands,
    both shoes."""
    import torch
    m = mask.float()[None, None]
    short = min(mask.shape)
    for share in (0.03, 0.018, 0.008, 0):
        inner = (1 - grown(1 - m, max(1, round(share * short)))) if share else m
        if int(inner.sum()) >= 60:
            break
    ys, xs = (inner[0, 0] > 0.5).nonzero(as_tuple=True)
    if not len(xs):
        return []
    p = torch.stack([xs, ys], 1).float()
    chosen = [p[p[:, 1].argmin()]]
    away = torch.cdist(p, chosen[0][None])[:, 0]
    for _ in range(count - 1):
        chosen.append(p[away.argmax()])
        away = torch.minimum(away, torch.cdist(p, chosen[-1][None])[:, 0])
    return torch.stack(chosen).tolist()


def copies_seen(drawn, people, sam_dir, batch=8):
    """Where the model's own copies of the people stand in its drawing (N x h x w, 0 or 1), as SAM 2.1 sees them from
    points inside the filmed people. The motion between the two (h3_edit.brought_over) finds a copy that is moved, not
    one that is drawn bigger: its shoes reached 25 px lower than the filmed ones and a second black sole lay on the
    white sand under them (2026-12-23). None without SAM's files, or if it fails: the motion alone is used then."""
    import os
    import torch
    if not sam_dir or not os.path.isfile(os.path.join(sam_dir, "model.safetensors")):
        return None
    try:
        from PIL import Image
        from transformers import Sam2Model, Sam2Processor
        from transformers.utils import logging
        logging.set_verbosity_error()   # "a model of type sam2_video": the picture part of the same weights
        processor = Sam2Processor.from_pretrained(sam_dir)
        model = Sam2Model.from_pretrained(sam_dir).to("cuda").eval()
        out = torch.zeros(len(drawn), *drawn.shape[1:3])
        points = [spread_points(m.cuda() > 0.5) for m in people]
        some = [i for i, p in enumerate(points) if p]
        for k in range(0, len(some), batch):
            these = some[k:k + batch]
            pictures = [Image.fromarray((drawn[i].clamp(0, 1) * 255).round().byte().cpu().numpy()) for i in these]
            inputs = processor(images=pictures, input_points=[[points[i]] for i in these],
                               input_labels=[[[1] * len(points[i])] for i in these], return_tensors="pt").to("cuda")
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
                found = model(**inputs, multimask_output=False).pred_masks
            found = torch.nn.functional.interpolate(found.float()[:, 0], drawn.shape[1:3], mode="bilinear")[:, 0] > 0
            near = grown((people[these][:, None].cuda() > 0.5).float(), round(COPY_REACH * min(drawn.shape[1:3])))[:, 0]
            out[these] = (found * near).float().cpu()
        del model
        torch.cuda.empty_cache()
        return out
    except Exception as error:  # noqa: BLE001 - any failure: the place is still made, as before
        print(f"SAM 2.1 could not look for the copies ({type(error).__name__}: {error})", flush=True)
        torch.cuda.empty_cache()
        return None


MOST_STEP = 0.03         # the most the ground at a sole is moved up or down, share of the frame's height


def _along(values, sigma):
    """N x w smoothed along the row."""
    import torch
    r = max(1, round(3 * sigma))
    k = torch.exp(-torch.arange(-r, r + 1, device=values.device).float() ** 2 / (2 * sigma ** 2))
    return torch.nn.functional.conv1d(torch.nn.functional.pad(values[:, None], (r, r), mode="replicate"),
                                      (k / k.sum())[None, None])[:, 0]


def soles_met(drawn, people, seen, cuts=(), fps=24, chunk=16):
    """(the drawing, the copies) with the ground at every sole moved up or down so that the model's copy stands where
    the filmed person does. The copy is often drawn bigger: its soles stood up to 22 px (at 480p) under the filmed ones,
    and so did their shadow, the ring they make in water and the start of their reflection, with a painted smear between
    those and the shoe (2026-12-23). `drawn` N x h x w x 3, `people` and `seen` (copies_seen()) N x h x w. The move is
    whole at the sole and gone a tenth of the height below, a little less above, and a shoe's width beside it."""
    import math
    import torch
    count, height, width = people.shape
    rows = torch.arange(height).view(1, height, 1)
    body, copy = people.cpu() > 0.5, seen.cpu() > 0.5
    zone = (body.any(2) * rows[..., 0]).amax(1, keepdim=True) - FEET * height

    def soles(mask):
        """In every column the lowest row of the mask, and 1 where that is a sole and not the edge of the frame."""
        low = (mask * rows).amax(1)
        return low.float(), (mask.any(1) & (low > zone) & (low < height - 2)).float()

    (own, there), (its, too) = soles(body), soles(copy)
    apart = its - own
    known = there * too * (apart.abs() < MOST_STEP * height)
    if not known.any():
        return drawn, seen
    fine, broad, far_off = (v * width / 480 for v in (6, 22, 80))

    def along(values, use):
        """`values` where `use` is 1, carried on beside it: near by as it is, further out ever smoother, with no step."""
        near, wide = _along(use, fine), _along(use, broad)
        out = _along(values * use, far_off) / _along(use, far_off).clamp_min(1e-4)
        for sigma, share in ((broad, wide), (fine, near)):
            here = _along(values * use, sigma) / share.clamp_min(1e-4)
            out = out + (here - out) * (share / 0.25).clamp(0, 1)
        return _along(out, fine)

    step = along(apart, known) * _along((_along(known, broad) / 0.3).clamp(0, 1), fine)
    step = over_time(step, cuts, fps, 0.06)
    some = there.amax(1, keepdim=True)      # a frame without feet has no level of its own
    level = (over_time(along(own, there) * some, cuts, fps, 0.06)
             / over_time(some, cuts, fps, 0.06).clamp_min(1e-4))
    out, moved = torch.empty_like(drawn), torch.empty_like(seen)
    x = ((torch.arange(width) + 0.5) * 2 / width - 1).view(1, 1, width)
    for i in range(0, count, chunk):
        s = np.s_[i:i + chunk]
        under = (rows - level[s][:, None]) / height
        far = torch.where(under > 0, under / 0.1, (-under - 0.01) / 0.06).clamp(0, 1)
        y = rows + step[s][:, None] * (0.5 + 0.5 * torch.cos(math.pi * far))
        grid = torch.stack([x.expand_as(y), (y + 0.5) * 2 / height - 1], -1).float().cuda()

        def taken(values):
            return torch.nn.functional.grid_sample(values.float().cuda(), grid, padding_mode="border",
                                                   align_corners=False).cpu()
        out[s] = taken(drawn[s].movedim(-1, 1)).movedim(1, -1)
        moved[s] = (taken(seen[s][:, None])[:, 0] > 0.5).to(moved)
    return out, moved


def copies_in_place(drawn, film, people, chunk=16, paint=None, cuts=(), seen=None):
    """The drawing (N x h x w x 3, 0..1, float) with the model's copies of the people moved onto the filmed people
    (h3_edit.brought_over). A copy stands up to ten pixels from the filmed person (2026-12-12): the strip of it that the
    filmed one did not cover showed beside them, a bright line down a trouser leg where the copy kept the old wet
    street's shine, and a second shoe (2026-12-21). Taken out and filled from the place instead, the filmed people's
    soft edge at their feet let a smeared ground through: moved, the copy lies under them where they are. With `paint`
    (LaMa) none of this is needed: the people and their copies are painted over (painted_over). `film`: the
    filmed frames at the drawing's size (bytes), `people` N x h x w (0..1); `paint`: filler(), if it is here; `seen`:
    copies_seen(), painted over as well."""
    import torch
    from . import h3_edit
    height, width = drawn.shape[1:3]
    scale = min(height, width) / 768
    out = torch.empty_like(drawn)
    steady = Steady()
    for i in range(0, len(drawn), chunk):
        d = drawn[i:i + chunk].cuda()
        f = h3_edit.floats(torch.as_tensor(film[i:i + chunk]).cuda())
        p = people[i:i + chunk].cuda()
        # the light outline round the model's own copy, where the copy stands in its drawing, before it is moved
        moved, there = h3_edit.brought_over(f, d, p > 0.5, scale, cleaned=without_rim)
        moved, d = moved.movedim(-1, 1), d.movedim(-1, 1)
        if paint is not None:
            if seen is not None:
                there = there.maximum(seen[i:i + chunk].to(there))
            out[i:i + chunk] = painted_over(d, there, p, paint, steady, [int(c) - i for c in cuts]).movedim(1, -1).cpu()
            continue
        place = better_of(moved, without_rim(d, there), p)
        out[i:i + chunk] = without_band(without_overhang(without_rim(place, p), p), p).movedim(1, -1).cpu()
    return out


TONE_POINTS = 1200       # how many places of the drawing and of the picture are compared
MOST_TONE = 0.45         # the most the place's light is moved, in log (x1.57)


def _tone_points(x, use, count, generator):
    """At most `count` points of x (N x 3 x h x w, 0..1) where `use` (N x 1 x h x w) is 1: their colours in log, and how
    high in the frame they are (0..1)."""
    import torch
    h = x.shape[-2]
    where = (use[:, 0] > 0.99).nonzero()
    if len(where) < 200:                          # people fill (nearly) the whole frame
        return None
    where = where[torch.randperm(len(where), generator=generator)[:count].to(where.device)]
    k, y, c = where.unbind(1)
    return (x[k, :, y, c] + 0.03).log(), y.float() / h


def _coupled(a, b, ya, yb, width):
    """How much each point of `a` (A x 3, log) belongs to each of `b`: a transport between the two sets of colours in
    which either may have something the other has not (the camera sees less sky than the picture). The hue and the height
    in the frame count more than the lightness, which is what may differ. Rows add up to 1; also how sure each row is."""
    import math
    import torch

    def seen(v, y):
        light = v.mean(1, keepdim=True)
        return torch.cat([0.7 * light, 2.0 * (v - light), 0.8 * y[:, None]], 1)
    cost = torch.cdist(seen(a, ya), seen(b, yb)) ** 2
    kernel = -cost / width
    f, g = torch.zeros(len(a), device=a.device), torch.zeros(len(b), device=a.device)
    give = 0.3 / (0.3 + width)            # below 1: a point may stay (almost) without a partner
    for _ in range(60):
        f = -give * (torch.logsumexp(kernel + g[None], 1) - math.log(len(b)))
        g = -give * (torch.logsumexp(kernel + f[:, None], 0) - math.log(len(a)))
    plan = (kernel + f[:, None] + g[None]).exp()
    mass = plan.sum(1)
    return plan / mass.clamp_min(1e-12)[:, None], mass / mass.max().clamp_min(1e-12)


def tone_to(place, people, picture, seed=0):
    """The change of light and colour that brings the drawn place to the chosen picture of it, as (matrix 3 x 3, offset
    3, mean change 3) on log colours, or None when there is too little to tell. In a few steps the model draws a place
    darker, flatter and warmer than its picture: a beach at noon came out as brown sand, 25% darker, and the people, lit
    as the drawing is, stayed in the evening (2026-12-23). One change for the whole film, so nothing flickers.
    `place`: N x h x w x 3, 0..1; `people`: N x h x w, 0..1; `picture`: H x W x 3, 0..1."""
    import torch
    import torch.nn.functional as F
    generator = torch.Generator().manual_seed(seed)
    every = max(1, len(place) // 8)
    x, m = place[::every].float().movedim(-1, 1), people[::every].float()[:, None]
    h, w = x.shape[-2:]
    clear = 1 - grown((m > 0.02).float(), max(3, round(0.05 * min(h, w))))
    r = picture.float().movedim(-1, 0)[None].to(x)
    by = max(w / r.shape[-1], h / r.shape[-2])
    r = F.interpolate(r, (max(h, round(r.shape[-2] * by)), max(w, round(r.shape[-1] * by))), mode="area")
    top, left = (r.shape[-2] - h) // 2, (r.shape[-1] - w) // 2
    r = r[..., top:top + h, left:left + w]
    small = lambda v: F.avg_pool2d(v, 4)          # areas, not grains of sand
    a = _tone_points(small(x), small(clear), TONE_POINTS, generator)
    b = _tone_points(small(r), torch.ones_like(small(r[:, :1])), TONE_POINTS, generator)
    if a is None:
        return None
    (a, ya), (b, yb) = a, b
    one = torch.eye(3, device=a.device)
    matrix, offset = one.clone(), torch.zeros(3, device=a.device)
    for width in (0.3, 0.1, 0.05, 0.05):          # the partners are found again after each better guess
        now = a @ matrix.T + offset
        there, sure = _coupled(now, b, ya, yb, width)
        same, _ = _coupled(now, now, ya, ya, width)
        goal, own = there @ b, same @ a           # both blurred alike: the contrast is not lost to the blur
        weight = sure / sure.sum()
        ca, cb = weight @ own, weight @ goal
        u, v = own - ca, goal - cb
        # How light a thing is may change with its hue (the sky a little down, the sand up); the hues themselves get one
        # shift for the whole place: with a free matrix the shadows on the sand and the faces came out yellow. And the
        # slope is never below 1: the park came out flatter than it was drawn.
        lu, lv = u.mean(1, keepdim=True), v.mean(1, keepdim=True)
        cu, share = u - lu, weight[:, None]
        slope = float(((share * lu * lv).sum() + 0.02) / ((share * lu * lu).sum() + 0.02))
        slope = min(max(slope, 1.0), 1.3)
        by_hue = torch.linalg.solve((cu * share).T @ cu + 0.01 * one, (cu * share).T @ (lv - slope * lu))[:, 0]
        third = torch.full((3, 3), 1 / 3, device=a.device)
        hue = one - third
        matrix = slope * third + hue + (by_hue @ hue).expand(3, 3)
        offset = cb - matrix @ ca
    return matrix, offset, cb - ca


def toned(frames, tone):
    """frames (N x h x w x 3, 0..1) with tone_to()'s change; what gets lighter than white rolls off softly."""
    import torch
    matrix, offset = (t.to(frames) for t in tone[:2])
    v = (frames + 0.03).log()
    change = v @ matrix.T + offset - v
    middle = change.mean(-1, keepdim=True)
    change = middle.clamp(-MOST_TONE, MOST_TONE) + (change - middle).clamp(-0.15, 0.15)
    out = (v + change).exp() - 0.03
    return torch.where(out > 0.9, 0.9 + 0.1 * torch.tanh((out - 0.9) / 0.1), out).clamp(0, 1)


RIM = 0.008              # how far out from the people the model's light outline reaches, as a share of the short side


def peeled(values, known, steps):
    """`values` (N x C x H x W) filled in where `known` (N x 1 x H x W) is 0, a ring of pixels at a time from the known
    ones next to them: over a few pixels it keeps more of the place's own pattern than fill() does."""
    import torch
    import torch.nn.functional as F
    v, w = values * known, known.clone()
    for _ in range(steps):
        total, count = F.avg_pool2d(v, 3, 1, 1) * 9, F.avg_pool2d(w, 3, 1, 1) * 9
        new = (w == 0) & (count > 0)
        v = torch.where(new, total / count.clamp_min(1e-6), v)
        w = torch.where(new, torch.ones_like(w), w)
    return torch.where(w > 0, v, fill(values, known))


def in_reach(known, steps):
    """1 where peeled() came to a pixel from a known one within `steps`, 0 where it had to guess from far away (a small
    gap between two legs, all of it inside the band: the guess there was a flat brown patch, 2026-12-22)."""
    import torch.nn.functional as F
    return F.max_pool2d(known, 2 * steps + 1, 1, steps)


def without_rim(place, people):
    """The drawing (N x 3 x h x w, 0..1) without the thin light outline the model draws round the people it keeps
    (2026-12-21: a bright line 2 to 4 pixels wide at 480p along a coat and over the hair, outside its own copy; a broad
    glow is unglowed()'s). In a band that wide beside the filmed people, a pixel lighter than the place just beyond the
    band takes that place instead; a darker one (a shadow at their feet, a dark leaf) stays."""
    import torch
    n, _, h, w = place.shape
    band = max(2, round(RIM * min(h, w)))
    near = distances(people > 0.5, band + 1)
    hole = ((near > 0) & (near <= band)).float()[:, None]
    beyond = peeled(place, (near > band).float()[:, None], band + 1)
    hole = hole * in_reach((near > band).float()[:, None], band + 1)
    light = lambda x: (x * torch.tensor([0.299, 0.587, 0.114], device=x.device).view(1, 3, 1, 1)).sum(1, keepdim=True)
    lighter = ((light(place) - light(beyond)) / 0.06).clamp(0, 1)
    return place + hole * lighter * (beyond - place)


NEAR_GLOW = 0.025        # how far out a light band beside the people is looked for, as a share of the short side


def without_band(place, people):
    """The drawing (N x 3 x h x w, 0..1) without the light band the model draws on the place right beside the people
    (2026-12-21: about 10 pixels at 480p along trouser legs on a road; it sees them with a ring of the old wet street,
    `without_place`). Here, not per part of the frame as glow() does: the band is light along one leg and not along the
    other. A pixel within the band is compared with the place just beyond it; only the smooth brightening is taken
    off (over a quarter of the band's width, and no more than the pixel's own surroundings are lifted, so the band's
    far end does not turn into a dark line), the pattern of the place in it stays."""
    import torch
    from . import h3_edit
    reach = max(3, round(NEAR_GLOW * min(place.shape[-2:])))
    near = distances(people > 0.02, reach + 2)     # from where the people end: their soft edge is dark in log
    band = ((near > 0) & (near <= reach)).float()[:, None]
    beyond = peeled(place, (near > reach).float()[:, None], reach + 1)
    band = band * in_reach((near > reach).float()[:, None], reach + 1)
    lifted = (place + 0.03).log() - (beyond + 0.03).log()
    lift = lifted.mean(1, keepdim=True)
    smooth = h3_edit.low(lift, band, reach / 4)
    local = h3_edit.low(lift, band, 1.5)        # never more than this pixel's own neighbourhood is lifted: no dark dip
    excess = torch.minimum(smooth, local).clamp(0, 0.6) * band
    return (((place + 0.03).log() - excess).exp() - 0.03).clamp(0, 1)


def copy_likeness(place, people, beyond=None):
    """0..1 per pixel next to the people (N x 1 x h x w): how much it looks like the model's copy of them at the nearest
    edge, and not like the place beyond (`beyond`: the place filled in from further out; by default from `place`).
    What is only darker than the place, in its own colour, is a shadow the model drew at their feet: 0. Also returns
    the distances, the reach and the place filled from beyond, for the caller."""
    import torch
    reach = max(3, round(NEAR_GLOW * min(place.shape[-2:])))
    near = distances(people > 0.02, reach + 6)
    band = ((near > 0) & (near <= reach)).float()[:, None]
    log = (place + 0.03).log()
    copy = fill(log, (people > 0.9).float()[:, None])                 # the copy's colour at the nearest edge
    if beyond is None:
        beyond = peeled(place, (near > reach).float()[:, None], reach + 1)
    there = (beyond + 0.03).log()
    to_copy, to_place = ((log - x).abs().mean(1, keepdim=True) for x in (copy, there))
    like_copy = ((to_place - to_copy) / 0.15).clamp(0, 1)
    change = log - there
    darker = change.mean(1, keepdim=True)
    tint = (change - darker).abs().mean(1, keepdim=True)
    shadow = ((-darker - 0.1) / 0.2).clamp(0, 1) * (1 - (tint / 0.15).clamp(0, 1))
    return like_copy * (1 - shadow) * band, near, reach, beyond


def without_overhang(place, people):
    """The drawing (N x 3 x h x w, 0..1) without the part of the model's copy that the filmed people do not cover: it
    draws a coat a little wider than the filmed one, and a grey strip of coat stood beside the hem (2026-12-21). Next
    to the people (as far as a copy stands off, NEAR_GLOW), what looks like the copy takes the place from beyond, with
    the place's own texture (mirrored). So does what is lighter than the place beyond: the light outline goes round the
    model's copy, up to ten pixels from the filmed person (a white line beside a coat, 2026-12-22)."""
    import torch
    from . import h3_edit
    likeness, near, reach, beyond = copy_likeness(place, people)
    band = ((near > 0) & (near <= reach)).float()[:, None] * in_reach((near > reach).float()[:, None], reach + 1)
    grey = torch.tensor([0.299, 0.587, 0.114], device=place.device).view(1, 3, 1, 1)
    lighter = ((((place - beyond) * grey).sum(1, keepdim=True) - 0.03) / 0.08).clamp(0, 1)
    take = h3_edit.blur(likeness.maximum(lighter * band), 1.0) * band
    return place * (1 - take) + mirrored(place, near, reach, beyond) * take


def better_of(moved, drawn, people):
    """The moved copies under the people, and beside them the drawing as it was. The move is a stretch of the whole
    drawing round the people: outside them it bent the lines of a path, smeared a trunk and stopped at a line some 30
    pixels out (2026-12-22; SeedVR2 drew that line sharp). So beside the people the moved drawing is taken only where
    the drawing as it was shows more of the model's copy than the moved one does (a shoe drawn 10 px off). Both
    N x 3 x h x w."""
    from . import h3_edit
    reach = max(3, round(NEAR_GLOW * min(drawn.shape[-2:])))
    # the place to compare with: from the drawing as it was, a little further out than a copy reaches
    far = distances(people > 0.02, reach + 6) > reach + 4
    beyond = peeled(drawn, far.float()[:, None], reach + 5)
    a, near, reach, _ = copy_likeness(moved, people, beyond)
    b = copy_likeness(drawn, people, beyond)[0]
    band = ((near > 0) & (near <= reach)).float()[:, None]
    take = h3_edit.blur(((b - a - 0.1) / 0.3).clamp(0, 1), 1.0) * band
    under = ((people[:, None] - 0.02) / 0.3).clamp(0, 1)
    take = take.maximum(under)
    return moved * take + drawn * (1 - take)


def mirrored(place, near, reach, smooth):
    """The place's own texture for a strip beside the people: what lies as far beyond the strip as the pixel is inside
    it, along the way away from them, its detail on `smooth` (the strip's filled colour) so the light stays even. Where
    the mirror lands next to other people (between two legs), only `smooth`."""
    import torch
    from . import h3_edit
    n, _, h, w = place.shape
    d = h3_edit.blur(near.float()[:, None], 2.0)
    gy = torch.nn.functional.pad(d[..., 2:, :] - d[..., :-2, :], (0, 0, 1, 1)) / 2
    gx = torch.nn.functional.pad(d[..., :, 2:] - d[..., :, :-2], (1, 1, 0, 0)) / 2
    size = (gx * gx + gy * gy).sqrt().clamp_min(1e-3)
    step = (2 * (reach + 1) - 2 * near.float()[:, None]).clamp_min(0)
    y, x = torch.meshgrid(torch.arange(h, device=place.device), torch.arange(w, device=place.device), indexing='ij')
    sx, sy = x + gx[:, 0] / size[:, 0] * step[:, 0], y + gy[:, 0] / size[:, 0] * step[:, 0]
    grid = torch.stack([(sx + 0.5) * 2 / w - 1, (sy + 0.5) * 2 / h - 1], -1)
    sample = lambda v: torch.nn.functional.grid_sample(v, grid, padding_mode='border', align_corners=False)
    far = (sample(near.float()[:, None]) > reach).float()
    look = sample(place)
    detail = look - h3_edit.blur(look, 3.0)
    return (smooth + detail * far).clamp(0, 1)


def unglowed(place, people, cuts=(), fps=24, chunk=32):
    """The model's drawing (N x h x w x 3, 0..1, float) without the light outline it drew around the people."""
    import torch
    out = torch.empty_like(place)
    lift = glow(place.movedim(-1, 1).cuda(), people.cuda(), cuts, fps) if len(place) <= chunk else None
    for i in range(0, len(place), chunk):
        p = place[i:i + chunk].movedim(-1, 1).cuda()
        g = lift[i:i + chunk] if lift is not None else None
        if g is None:   # a long shot: measured with a second of frames on both sides, for the smoothing over time
            a, b = max(0, i - fps), min(len(place), i + chunk + fps)
            g = glow(place[a:b].movedim(-1, 1).cuda(), people[a:b].cuda(), [c - a for c in cuts if a < c < b], fps)
            g = g[i - a:i - a + len(p)]
        out[i:i + chunk] = (((p + 0.03).log() - g).exp() - 0.03).clamp(0, 1).movedim(1, -1).cpu()
    return out


VEIL_CELL, VEIL_STEP = 24, 8     # the grey light over the ground is measured on areas of this many pixels of the drawing


def smooth(x, low, high):
    """0 below `low`, 1 above `high`, an even way between them."""
    t = ((x - low) / (high - low)).clamp(0, 1)
    return t * t * (3 - 2 * t)


def night(light):
    """1 in a place as dark as a street at night (mean lightness under 0.24), 0 in a lighter one."""
    return 1 - smooth(light, 0.24, 0.32)


def greyness(place):
    """The grey light over each part of N x 3 x h x w (N x 1 x rows x columns, one for every VEIL_STEP pixels): the
    weakest of the three colours, as a neon reflection has almost none of it, and the low quarter of each
    neighbourhood, as wet grains and painted lines are not it either."""
    import torch.nn.functional as F
    cell, step = VEIL_CELL // 2, VEIL_STEP // 2
    y = F.pad(F.avg_pool2d(place.amin(1, keepdim=True), 2), (cell // 2,) * 4, mode="replicate")
    return y.unfold(2, cell, step).unfold(3, cell, step).flatten(-2).quantile(0.25, -1)


def unveiled(place, people, picture, cuts=(), fps=24, chunk=32):
    """The drawing (N x h x w x 3, 0..1) without the grey light the model lays over a dark street's ground around the
    people's legs, brightest next to them: asked for wet asphalt at night it drew a lit floor, five times lighter than
    the picture's (2026-12-30). Only in the dark, only the ground (from the people's hips down), and only down to what
    the place's `picture` (H x W x 3, 0..1) has at that height; the coloured and bright reflections keep their light."""
    import torch
    import torch.nn.functional as F
    n, h, w = people.shape
    if min(h, w) < 2 * VEIL_CELL:
        return place
    r = picture.movedim(-1, 0)[None].float().cuda()
    by = max(w / r.shape[-1], h / r.shape[-2])
    r = F.interpolate(r, (max(h, round(r.shape[-2] * by)), max(w, round(r.shape[-1] * by))), mode="area")
    top, left = (r.shape[-2] - h) // 2, (r.shape[-1] - w) // 2
    most = torch.quantile(greyness(r[..., top:top + h, left:left + w])[0, 0], 0.75, dim=1)
    most = 1.2 * F.max_pool1d(F.pad(most[None, None], (3, 3), mode="replicate"), 7, 1)[0, 0] + 0.02     # of each height
    lower = []
    for i in range(0, n, chunk):
        p, m = place[i:i + chunk].cuda().movedim(-1, 1), people[i:i + chunk, None].cuda()
        own = greyness(p)
        rows, columns = own.shape[-2:]
        clear = 1 - grown((m > 0.02).float(), 6)
        dark = night((p.mean(1, keepdim=True) * clear).sum((1, 2, 3)) / clear.sum((1, 2, 3)).clamp_min(1))
        apart = F.max_pool2d((m > 0.02).float(), VEIL_CELL + 1, VEIL_STEP, VEIL_CELL // 2)
        apart = (F.adaptive_avg_pool2d(apart, (rows, columns)) < 0.01).float()         # no person within the area
        change = (torch.minimum(own, most[None, None, :rows, None]) + 0.03).log() - (own + 0.03).log()
        y = torch.arange(h, device=p.device).float()
        body = (m[:, 0] > 0.5).any(2)
        head, foot = torch.where(body, y, y + h).amin(1), torch.where(body, y, y - h).amax(1)
        middle = (torch.arange(rows, device=p.device).float() + 0.5) * VEIL_STEP
        ground = ((middle[None] - 0.5 * (head + foot)[:, None]) / (0.12 * h)).clamp(0, 1)
        change = change * (ground * dark[:, None])[:, None, :, None]
        near, far = 1.6, 4.0                                                           # and under the people: from beside them
        lower.append((soft(change * apart, near) + 0.05 * soft(change * apart, far))
                     / (soft(apart, near) + 0.05 * soft(apart, far)).clamp_min(1e-4))
    lower = over_time(torch.cat(lower), cuts, fps, 0.5)
    if float(lower.min()) > -0.02:
        return place
    out = torch.empty_like(place)
    for i in range(0, n, chunk):
        p = place[i:i + chunk].cuda().movedim(-1, 1)
        change = F.interpolate(lower[i:i + chunk], (h, w), mode="bicubic", align_corners=False).clamp(-1.2, 0)
        best = p.amax(1, keepdim=True)
        lamp = torch.maximum(smooth(soft((best - p.amin(1, keepdim=True)) / (best + 0.08), 2.0), 0.28, 0.52),
                             smooth(soft(best, 2.0), 0.45, 0.7))
        change = change * (1 - 0.75 * lamp)
        out[i:i + chunk] = (((p + 0.03).log() + change).exp() - 0.03).clamp(0, 1).movedim(1, -1).cpu()
    return out


AMBIENT = 0.5            # how much of the change of light around the people they take on (exposure and tint)
STILL_LIT = 0.48         # and the light parts of them, a face or a light coat, are not made darker than this


def over_time(values, cuts, fps, seconds):
    """values (N x ...) smoothed over time (a Gaussian of `seconds`), each shot on its own."""
    import torch
    n = len(values)
    t = torch.arange(n, device=values.device)
    shot = sum(((t >= int(c)).long() for c in cuts), torch.zeros_like(t))
    sigma = max(1.0, seconds * fps)
    near = torch.exp(-(t[:, None] - t[None]).float() ** 2 / (2 * sigma ** 2)) * (shot[:, None] == shot[None])
    return torch.einsum('ts,s...->t...', near / near.sum(1, keepdim=True), values)


def ambient(film, place, people, cuts=(), fps=24, chunk=32):
    """How the light around the people changed from the film to the new place: N x 3, log, smoothed over time. Their
    surroundings a few pixels to 6% of the frame away, without the place's brightest tenth (a sky, the sun, a lamp
    are not the light that falls on them). All N x 3 x h x w / N x h x w at the model's size, 0..1 (the film may be
    bytes)."""
    import torch
    out = []
    for i in range(0, len(film), chunk):
        f, p, m = (x[i:i + chunk].cuda().float() for x in (film, place, people))
        if not film.is_floating_point():
            f = f / 255
        h, w = f.shape[-2:]
        reach = max(6, round(0.06 * min(h, w)))
        dist = distances(m > 0.5, reach + 1)
        ring = (dist > 2) & (dist <= reach)
        lf, lp = (f + 0.03).log(), (p + 0.03).log()
        for k in range(len(f)):
            r = ring[k]
            if int(r.sum()) < 200:
                out.append(torch.zeros(3, device=f.device))
                continue
            y = lp[k].mean(0)[r]
            dull = r.clone()
            dull[r] = y <= torch.quantile(y[::max(1, len(y) // 100000)], 0.9)
            out.append(lp[k][:, dull].mean(1) - lf[k][:, r].mean(1))
    return over_time(torch.stack(out), cuts, fps, STEADY_SECONDS).clamp(-0.8, 0.8)


LAMP_RIM = 1.4           # how strongly the lamps of a night street light the people's sides
LAMP_SHEEN = 0.24        # and the light they leave on the edge of dark cloth, which has little of its own to light
LAMP_DIM = 0.45          # and how much what is light on them (white clothes) is dimmed there
LAMP_CELL = 8            # the lamps are measured on areas of this many pixels of the drawing


def lamps(place, people, cuts=(), fps=24, chunk=32):
    """The lamps on the left and on the right of the people, for each height in the frame: (colour N x 3 x rows x 2 with
    its strongest channel 1, amount N x 1 x rows x 2, 0..1), smoothed over time. Neon signs and lit windows are small
    and much brighter than the rest of a dark frame; a beach, a park in the sun or a grey street are bright all over,
    and their amount is 0: there a coloured edge would only be an outline. `place`: N x h x w x 3, 0..1; `people`:
    N x h x w."""
    import torch
    import torch.nn.functional as F
    rise = lambda v, low, high: ((v - low) / (high - low)).clamp(0, 1)
    colours, amounts = [], []
    for i in range(0, len(place), chunk):
        p, m = place[i:i + chunk].cuda().movedim(-1, 1).clamp(0, 1), people[i:i + chunk, None].cuda()
        clear = 1 - grown((m > 0.02).float(), max(2, round(0.02 * min(p.shape[-2:]))))
        seen = F.avg_pool2d(clear, LAMP_CELL)
        linear = F.avg_pool2d(p ** 2.2 * clear, LAMP_CELL) / seen.clamp_min(1e-3)
        # by day the brightest things are not lamps: in a dark place only
        dark = 1 - rise((p.mean(1) * clear[:, 0]).sum((1, 2)) / clear[:, 0].sum((1, 2)).clamp_min(1), 0.24, 0.32)
        rows, cols = linear.shape[-2:]
        body = F.avg_pool2d((m > 0.5).float(), LAMP_CELL).sum((1, 2))
        x = (torch.arange(cols, device=p.device) + 0.5) / cols
        middle = torch.where(body.sum(1) > 0, (body * x).sum(1) / body.sum(1).clamp_min(1e-3), torch.full_like(dark, 0.5))
        away = x[None] - middle[:, None]
        y = torch.arange(rows, device=p.device).float()
        level = torch.exp(-(y[:, None] - y[None]) ** 2 / (2 * (0.12 * rows) ** 2))
        light, sides = linear.mean(1), []
        for way in (-1, 1):
            near = seen[:, 0] * ((away * way) > 0)[:, None] * torch.exp(-away ** 2 / (2 * 0.35 ** 2))[:, None]
            over = lambda v: torch.einsum('yr,nr->ny', level, (v * near).sum(2))      # this height and those around it
            count, first, second = over(torch.ones_like(light)).clamp_min(1e-3), over(light), over(light * light)
            # 1 when it is as bright everywhere, high when little of it is bright
            few = (second / count) / (first / count).clamp_min(1e-4) ** 2
            colour = torch.stack([over(linear[:, c] * light) for c in range(3)], 1)     # the bright ones count most
            # a power: the lamp's own colour, not the grey street's with it
            sides.append(((colour / colour.amax(1, keepdim=True).clamp_min(1e-6)) ** 1.5,
                          rise(few.log(), 0.26, 1.1)[:, None] * dark[:, None, None]))
        colours.append(torch.stack([c for c, _ in sides], -1))
        amounts.append(torch.stack([a for _, a in sides], -1))
    return tuple(over_time(torch.cat(v), cuts, fps, STEADY_SECONDS) for v in (colours, amounts))


def lamp_lit(people, alpha, colour, amount, strength=1.0):
    """The people (N x 3 x H x W, 0..1) with the lamps() of these frames on their sides: a narrow edge and a broad part
    that falls off, both only where the body turns towards the lamp, in its colour. A woman filmed by day kept an even
    daylight in a street of neon signs, however dark she was made (2026-12-23). What is light on them is dimmed first:
    between lamps nothing lights white trousers from the front as the sky did; a face, darker, hardly changes. A narrow
    part, a bare shin, gets less from each side and some of both all over: with an orange and a pink half and a grey
    line between them it looked painted."""
    import torch
    import torch.nn.functional as F
    h, w = people.shape[-2:]
    parts = []
    for share in (0.012, 0.05):
        size = max(1.0, share * min(h, w))
        s = soft(alpha, size)
        slope = F.pad(s[..., :, 2:] - s[..., :, :-2], (1, 1, 0, 0), mode="replicate") / 2
        # smoothed again: soft() is made small and stretched back, and its slope showed as fine upright stripes
        parts.append((soft(slope, 0.6 * size) * size * 2.9).clamp(-1, 1))               # 1: a straight side edge
    # s, the wide one, is 0.84 and more somewhere near every edge of a body, about 0.5 at most on a shin
    wide = F.interpolate(grown(F.interpolate(s, scale_factor=0.125, mode="area"), max(1, round(size / 8))), (h, w),
                         mode="bilinear", align_corners=False)
    narrow = soft(((0.8 - wide) / 0.25).clamp(0, 1), 0.4 * size)
    own = people.mean(1, keepdim=True)

    def light_of(size):
        """The people's lightness, blurred, without what is behind them."""
        return soft(own * alpha, size) / soft(alpha, size).clamp_min(1e-3)

    light = light_of(max(1.0, 0.01 * min(h, w)))
    pale, dark = smooth(light, 0.3, 0.6), 1 - smooth(light, 0.06, 0.28)
    # strands and threads: what stands out catches the light, what lies deeper does not; without it white hair became a
    # smooth violet cap (2026-12-30). On the very outline what stands out is the filmed street, not a thread.
    fine, around = light_of(0.7), light_of(max(1.5, 0.004 * min(h, w)))
    inside = smooth(soft(alpha, max(1.0, 0.003 * min(h, w))), 0.85, 0.99)

    def woven(floor):
        """How much each thread stands out, 1: not at all; under `floor` it is the film's noise."""
        out = ((fine + floor) / (around + floor)).clamp(0.4, 1.6)
        return torch.where(out > 1, 1 + (out - 1) * inside, out)

    weave, folds = woven(0.02), woven(0.08)
    outline = ((soft(alpha, max(1.0, 0.0015 * min(h, w))) - 0.35) / 0.4).clamp(0, 1)
    out = people * (1 - LAMP_DIM * strength * amount.to(people).mean((1, 2, 3))[:, None, None, None] * light)
    for side, way in ((0, 1), (1, -1)):                          # the matte rises to the right at their left edge
        c, a = (F.interpolate(v[..., side][..., None].to(people), (h, 1), mode="bilinear", align_corners=False)
                for v in (colour, amount))
        c = c + (1 - c) * (0.18 + 0.3 * pale)                    # white hair in pink light is pale pink
        edge, broad = ((part * way).clamp(0, 1) for part in parts)
        gain = LAMP_RIM * strength * ((0.6 * edge + 0.4 * broad) * (1 - 0.6 * narrow) + 0.15 * narrow) * a
        gain = gain * (1 - 0.6 * pale) * weave ** (1 + pale)
        out = out * (1 + gain * (1.6 * c - 0.3)) + 0.08 * gain * c * (1 - dark)
        sheen = LAMP_SHEEN * strength * a * dark * outline * folds ** 1.5
        out = out + sheen * (0.8 * edge + 0.3 * broad) * (1 - 0.4 * narrow) * (0.75 * c + 0.25)
    return out.clamp(0, 1)


def their_light(around, copies):
    """The change of light over all of the people (N x 3, log): between what the model gave its copies of them and how
    the light around them changed (ambient()). Where it got darker around them than on the copies, their lightness goes
    all the way there: the model left a woman filmed by day in daylight, in the middle of a night street (2026-12-23)."""
    middle = AMBIENT * around + (1 - AMBIENT) * copies
    darker = (middle - around).mean(1, keepdim=True).clamp_min(0)
    return (middle - darker).clamp(-0.8, 0.8)


def still_lit(shift, film, people, cuts=()):
    """their_light(), but never darker than people at night are filmed: their light parts (of `film`, bytes, N x h x w
    x 3, where `people`, N x h x w, is them) stay at STILL_LIT, or as they were when they were darker already. A
    couple filmed on a street at night was made dark a second time: grey faces, a coat like a hole (2026-12-30)."""
    import torch
    shift = shift.clone()
    edges = [0, *(int(c) for c in cuts if 0 < int(c) < len(film)), len(film)]
    for a, b in zip(edges, edges[1:]):
        every = max(1, (b - a) // 8)
        own = film[a:b:every].float().mean(-1)[people[a:b:every] > 0.95] / 255
        if len(own) < 500:
            continue
        light = torch.quantile(own[::max(1, len(own) // 200000)], 0.95)
        least = float(torch.log((STILL_LIT + 0.03) / (light + 0.03)).clamp(max=0))
        shift[a:b] += (least - shift[a:b].mean(1, keepdim=True)).clamp_min(0)
    return shift


def without_street(film, alpha):
    """The people's own colours on their edge (N x 3 x H x W, 0..1). An edge pixel is part person, part the filmed
    street behind them (film = alpha person + (1 - alpha) street); the street there is the street just outside them,
    the person the person just inside, and the street's share is swapped for the person's. Exact where the two
    guesses are right, and never a division by a small alpha."""
    person = fill(film, (alpha > 0.98).float())
    street = fill(film, (alpha < 0.02).float())
    return (film + (1 - alpha) * (person - street)).clamp(0, 1)


def without_old_light(people, alpha):
    """Dark clothes without the thin light line the filmed street left on their outline (a pixel of the matte that is
    more street than it says): there never much lighter than the cloth just inside. On a dark new place it shone."""
    import torch
    inside = (soft(alpha, max(1.0, 0.003 * min(people.shape[-2:]))) > 0.985).float()
    cloth = fill(people, inside).mean(1, keepdim=True)
    dark = (1 - smooth(cloth, 0.08, 0.25)) * (1 - inside) * inside.amax((1, 2, 3), keepdim=True)
    most = ((1.6 * cloth + 0.02) / people.mean(1, keepdim=True).clamp_min(1e-3)).clamp(max=1)
    return people * (1 - dark + dark * most)


def in_light(film, light=None, shift=None, strength=1.0):
    """The people (N x 3 x H x W, 0..1) in the new place's light: `light` (N x 3 x h x w, log) how it changed over
    them part by part, `shift` (N x 3, log) over all of them; both smoothed over time already. Dark cloth is darkened
    only a quarter as much as the rest: it has nothing to lose but its folds."""
    import torch
    import torch.nn.functional as F
    change = torch.zeros_like(film)
    if light is not None:
        change = change + F.interpolate(light.to(film), size=film.shape[-2:], mode="bilinear", align_corners=False)
    if shift is not None:
        change = change + shift.to(film)[..., None, None]
    lightness = soft(film.mean(1, keepdim=True), max(1.0, 0.006 * min(film.shape[-2:])))
    middle = change.mean(1, keepdim=True)
    change = change - middle.clamp(max=0) * 0.75 * (1 - smooth(lightness, 0.04, 0.3))
    return ((torch.log(film + 0.03) + strength * change.clamp(-1.2, 1.8)).exp() - 0.03).clamp(0, 1)


def wrapped(people, alpha, place, radius, amount=WRAP):
    """A little of the blurred place over the people's edges, fading inwards over `radius` pixels (light wrap): the
    light around them reaches round their outline, as it does round anything filmed in that place. Half as much in the
    dark, where lamp_lit() lights them: a black coat's edge dissolved in it."""
    amount = amount * (1 - 0.55 * night(place.mean((1, 2, 3))))[:, None, None, None]
    rim = (alpha * (1 - soft(alpha, radius)) * 2).clamp(0, 1) * amount
    return people * (1 - rim) + soft(place, radius) * rim


def grain(x, where):
    """How much fine grain x (N x 3 x H x W, 0..1) has where `where` (N x 1 x H x W) is 1: the median size of its
    finest detail on the plainest third of it (a herringbone coat or leaves are detail, not grain). None where there
    is too little to tell."""
    import torch
    y = x.mean(1, keepdim=True)
    fine = (y - soft(y, 1.0)).abs()
    busy = soft(fine, 3.0)
    inside = where > 0.5
    if int(inside.sum()) < 12000:
        return None
    plain = busy <= torch.quantile(busy[inside][::max(1, int(inside.sum()) // 200000)].float(), 0.33)
    return float(fine[inside & plain].median())


def grain_noise(shape, level, generator, device):
    """Film grain of the given level (as grain() measures it): N x 1 x H x W, slightly soft as real grain is."""
    import torch
    n = torch.randn(shape, generator=generator, device=device)
    n = soft(n, 0.6)
    own = (n - soft(n, 1.0)).abs().median()
    return n * (level / float(own.clamp_min(1e-6)))


def comp(film, alpha, place, light=None, strength=1.0, wrap_radius=12.0, extra_grain=0.0, generator=None, shift=None,
         lamp=None):
    """One block of frames, all N x C x H x W on the card, 0..1: the people's own edge, their new light, the light wrap,
    the grain, and the two layers together."""
    people = without_old_light(without_street(film, alpha), alpha)
    if light is not None or shift is not None:
        people = in_light(people, light, shift, strength)
    if lamp is not None:
        people = lamp_lit(people, alpha, *lamp, strength)
    people = wrapped(people, alpha, place, wrap_radius)
    if extra_grain > 0:
        place = (place + grain_noise((len(place), 1, *place.shape[-2:]), extra_grain, generator, place.device)).clamp(0, 1)
    return people * alpha + place * (1 - alpha)


def finish(job, data, drawn, report, enlarge, light=None, enlarge_by=None, picture=None):
    """The finished frames (uint8, N x H x W x 3). `data`: the prepared shot (frames, person, matte when prepare made
    one at the finished size); `drawn`: the model's frames (float, N x h x w x 3, 0..1); `enlarge(frames uint8)`: the
    chosen enlargement of the drawing to the finished size, or None for none; `light`: new_light() of the people, or
    None to keep them as filmed; `enlarge_by(frames uint8, scale)`: the same enlarger for any scale, for a filmed video
    smaller than the finished one; `picture` (H x W x 3, 0..1): the place's own picture, if one was given."""
    import torch
    import torch.nn.functional as F
    count, height, width = drawn.shape[:3]
    # each data[...] of an .npz reads (and unpacks) the array again: once each
    person = data["person"]
    filmed = data["frames"] if "frames" in data else None
    if filmed is not None and filmed.shape[1:3] != drawn.shape[1:3]:
        filmed = None
    people = torch.from_numpy(person).float() / 255
    cuts, fps = (data["cuts"] if "cuts" in data else ()), int(job.get("fps", 24))
    drawn = drawn.float()
    if filmed is not None:
        report("clean", 0.0, note="the people painted out of the new place")
        paint = filler(job.get("lama"))
        seen = copies_seen(drawn, people, job.get("sam")) if paint is not None else None
        if seen is not None:
            drawn, seen = soles_met(drawn, people, seen, cuts, fps)
        drawn = copies_in_place(drawn, filmed, people, paint=paint, cuts=cuts, seen=seen)
        del paint
        torch.cuda.empty_cache()    # LaMa and its buffers: SeedVR2 needs the card (2026-12-22)
    drawn = unglowed(drawn, people, cuts, fps)
    if picture is not None:
        drawn = unveiled(drawn, people, picture, cuts, fps)
    shift, lamp = None, lamps(drawn, people, cuts, fps) if light is not None else None
    if light is not None and filmed is not None:
        # the light the model gave its copies of the people, over all of them, and the light around them: each half
        around = ambient(torch.from_numpy(filmed).movedim(-1, 1), drawn.movedim(-1, 1), people, cuts, fps)
        small = F.adaptive_avg_pool2d((people > 0.5).float()[:, None], light.shape[-2:]).to(light)
        copies = (light * small).sum((2, 3)) / small.sum((2, 3)).clamp_min(1e-3)
        shift = still_lit(their_light(around, copies.to(around)), torch.from_numpy(filmed), people, cuts)
        light = light - copies[..., None, None]
    place = (drawn.clamp(0, 1) * 255).round().byte().numpy()
    big = enlarge(place) if enlarge else None
    if big is not None:
        place = big
    out_h, out_w = place.shape[1:3]
    matte = data["matte"] if "matte" in data else None
    if matte is not None and tuple(matte.shape[1:]) != (out_h, out_w):
        matte = None
    film = people_source(job, out_w, out_h, enlarge_by)
    device = torch.device("cuda")
    generator = torch.Generator(device=device).manual_seed(int(job.get("seed", 0)))
    radius = max(2.0, 0.008 * min(out_w, out_h) * float(job.get("wrap", 1.0)) * 1.5)
    strength = float(job.get("relight", 1.0))
    added = None
    try:
        for i in range(0, count, BLOCK):
            n = min(BLOCK, count - i)
            f = torch.from_numpy(film.take(n)).to(device).movedim(-1, 1).float() / 255
            p = torch.from_numpy(place[i:i + n]).to(device).movedim(-1, 1).float() / 255
            if matte is not None:
                a = torch.from_numpy(matte[i:i + n]).to(device)[:, None].float() / 255
            else:
                a = F.interpolate(torch.from_numpy(person[i:i + n]).to(device)[:, None].float() / 255, (out_h, out_w),
                                  mode="bilinear", align_corners=False)
            if added is None:   # the film's grain, measured once: on the people; the place's away from them
                own, there = grain(f, (a > 0.98).float()), grain(p, (a < 0.02).float())
                added = min(MOST_GRAIN, max(0.0, own ** 2 - there ** 2) ** 0.5) if own and there is not None else 0.0
            lit = light[i:i + n] if light is not None else None
            done = comp(f, a, p, lit, strength, radius, added, generator, shift[i:i + n] if shift is not None else None,
                        [v[i:i + n] for v in lamp] if lamp is not None else None)
            place[i:i + n] = (done.clamp(0, 1) * 255).round().byte().movedim(1, -1).cpu().numpy()
            report("finish", (i + n) / count, note=f"the filmed people over the new place: frame {i + n}/{count}")
    finally:
        film.close()
    return place

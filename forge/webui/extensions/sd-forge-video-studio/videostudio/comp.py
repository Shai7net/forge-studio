"""The comp of Replace the environment: the filmed people over the drawn place, lit by it. numpy and OpenCV only,
so the same code makes the preview in Forge and every frame in the engine."""

import os

import cv2
import numpy as np


def glow_map(bg, sigma):
    """Where the drawn place gives off light (lava, fire, neon, a low sun): bright and saturated pixels, blurred
    into a light field. Returns (strength [H, W] 0..1, colour [3] 0..1 of that light)."""
    f = bg.astype(np.float32) / 255
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = (mx - mn) / (mx + 1e-4)
    emissive = np.clip((mx - 0.55) / 0.4, 0, 1) * np.clip((sat - 0.35) / 0.4, 0, 1)
    if emissive.sum() < 1:
        return np.zeros(bg.shape[:2], np.float32), np.array([1.0, 0.55, 0.2], np.float32)
    colour = (f * emissive[..., None]).reshape(-1, 3).sum(axis=0) / emissive.sum()
    colour = colour / max(1e-4, colour.max())
    field = cv2.GaussianBlur(emissive, (0, 0), sigma)
    return field / max(1e-4, float(field.max())) * min(1.0, float(emissive.mean()) * 25), colour


def glow_colour(bg):
    """The colour of the place's glow (glow_map's colour without its light field)."""
    f = bg[::4, ::4].astype(np.float32) / 255
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = (mx - mn) / (mx + 1e-4)
    emissive = np.clip((mx - 0.55) / 0.4, 0, 1) * np.clip((sat - 0.35) / 0.4, 0, 1)
    if emissive.sum() < 1:
        return np.array([1.0, 0.55, 0.2], np.float32)
    colour = (f * emissive[..., None]).reshape(-1, 3).sum(axis=0) / emissive.sum()
    return (colour / max(1e-4, colour.max())).astype(np.float32)


class Comp:
    """Puts the filmed people over the drawn place frame by frame. The scene's measurements are smoothed over time,
    so the people's light does not flicker with the drawn frames.
      - grade: the people take part of the difference between the light level and tint around them in the drawn
        place and in the filmed frame (the new place's mood) without losing their own colours
      - glow: light from the place's glowing areas, in its colour, stronger on the edges (a rim)
      - wrap: a little of the blurred place over the people's edges (light wrap)
      - contact: the place darkened softly around and under the people, so they stand on it"""

    def __init__(self, height, relight=1.0, wrap=0.35, contact=0.35):
        self.relight = float(relight)
        self.wrap = float(wrap)
        self.contact = float(contact)
        self.sigma = max(8.0, height * 0.06)
        self.height = height
        self.state = None
        self.amb = None

    def __call__(self, frame, alpha, bg, light=None, held=None):
        """light: the place's light field from look.Finish ([H, W], how much glow reaches each pixel), or None to
        measure it here. held: held_alpha() of the frame or None - a small thing in a hand (a flower) is not lit and
        wrapped like a body: it keeps its own colour as skin does (a quarter of the changes), with no light wrap."""
        if not alpha.any():
            return bg
        f = frame.astype(np.float32) / 255
        b = bg.astype(np.float32) / 255
        a = alpha[..., None]
        if light is not None:
            field, colour = np.clip(light, 0, 1.5), glow_colour(bg)
        else:
            field, colour = glow_map(bg, self.sigma)
        solid = alpha > 0.5
        f = despill(f, solid)
        f0 = f
        ring = cv2.dilate(solid.astype(np.uint8), np.ones((61, 61), np.uint8)).astype(bool) & ~solid
        if not ring.any():
            ring = ~solid if (~solid).any() else np.ones(alpha.shape, bool)
        L = f[..., 0] * 0.299 + f[..., 1] * 0.587 + f[..., 2] * 0.114
        Lb = b[..., 0] * 0.299 + b[..., 1] * 0.587 + b[..., 2] * 0.114
        inside = solid if solid.sum() > 64 else alpha > 0
        dull = ring & (Lb < np.percentile(Lb[ring][::3], 85))  # the ground around them, not the glow itself
        if not dull.any():
            dull = ring
        pi, pd = L[inside][::3], Lb[dull][::3]
        levels = [*np.percentile(pi, [2, 98]), *np.percentile(pd, [5, 90])]
        # the filmed key light's colour: the people's brightest parts against their mid tones (a low sun on the
        # hair and shoulders is warmer than the rest of them)
        lo, mid, hi = np.percentile(pi, [30, 70, 88])
        mids = inside & (L > lo) & (L < mid)
        highs = inside & (L > hi)
        key = (f[highs].mean(axis=0) if highs.sum() > 32 else f[inside].mean(axis=0)) + 1e-3
        body = (f[mids].mean(axis=0) if mids.sum() > 32 else f[inside].mean(axis=0)) + 1e-3
        fire = [min(1.0, float(field.mean()) * 12)]
        now = np.concatenate([b[ring].mean(axis=0), f[ring].mean(axis=0), colour, levels, key / key.mean(),
                              body / body.mean(), fire])
        self.state = now if self.state is None else self.state * 0.85 + now * 0.15
        scene, filmed, colour = self.state[:3], self.state[3:6], self.state[6:9]
        p_black, p_white, g_black, g_white = self.state[9:13]
        key, body, fire = self.state[13:16], self.state[16:19], float(self.state[19])
        # a place lit by no fire of its own (snow, a forest, a night street): the people take its ambient light -
        # its colour, more in their shadows (a cool fill from the sky), the warm filmed key light taken off their
        # highlights, and less exposure where the new place is darker than the filmed one
        cool = 1.0 - fire
        # the people's blacks and light level matched to the place: the filmed daylight is flatter and brighter
        # than a dark place, and that alone makes them look pasted in
        # blacks exactly the ground's; whites half a stop under what the ground's light alone would give, so the
        # place's own warm light (below) is what lifts them
        # (up to 0.92: in a bright place - snow, a lit street - the cap of a dark lava field made people far too dark)
        t_white = float(np.clip((g_white * 1.5 + 0.08) * 0.71, 0.22, 0.92))
        darker = float(np.clip(scene.mean() / max(1e-3, filmed.mean()), 0.55, 1.0))
        t_white *= darker ** (0.4 * cool)
        # but never lifted above their own blacks taken down with the light: a hazy drawn ground has grey blacks,
        # and matching them squeezed the people to half their contrast with raised blacks (measured: 0.5 x + 19),
        # which read as a pale, see-through figure in a fog. Someone near the camera has deeper blacks than the
        # haze-greyed ground far behind them
        t_black = float(np.clip(min(g_black, p_black * t_white / max(p_white, 0.05)), 0.0, 0.12))
        span = max(0.05, p_white - p_black)
        Ln = np.clip((L - p_black) / span, 0.0, 1.2)
        Ln = Ln ** 1.12  # a little more contrast in the mids, toward the place's hard light
        target = t_black + Ln * (t_white - t_black)
        # mostly a gain, but never more than 2.5x: in near-black pixels a big gain blew their colour noise up into
        # bright blue specks; what is left of the lift is added evenly
        r = np.clip(target / np.maximum(L, 1e-3), 0, 2.5)
        f = f * r[..., None] + (target - L * r)[..., None]
        # their local detail kept at more of its filmed strength than the tone match's gain: matched to a dark place
        # the people's contrast is halved (measured 0.45x on the man at 9 s: no blur, no layer over him, alpha 1 on
        # his legs) and their texture went with it, so beside the sharp drawn place they read soft and flat
        sig = max(1.0, 1.5 * self.height / 848.0)
        gain = np.clip(r, 0.2, 1.0)[..., None]
        f = f + (f0 - cv2.GaussianBlur(f0, (0, 0), sig)) * (np.sqrt(gain) - gain)
        # and at a middle scale (to 4x that), where a soft, low-bitrate source keeps most of its texture (coat folds,
        # jeans: measured +25% there on a man filmed close at 17 s, whose fine detail was little above the noise);
        # only well inside them, since across their edge this band holds the filmed background
        sm = 4 * sig
        inner = np.clip((cv2.GaussianBlur(solid.astype(np.float32), (0, 0), sm) - 0.5) * 2, 0, 1)[..., None]
        f = f + (cv2.GaussianBlur(f0, (0, 0), sig) - cv2.GaussianBlur(f0, (0, 0), sm)) * (np.sqrt(gain) - gain) * inner
        f = np.clip(f, 0, 1.2)
        # how far each pixel is inside the people (pixels at 848 high): rim light and light wrap reach only a few
        # pixels in, so a thin leg keeps its own colour instead of turning pale and see-through
        k = max(1.0, self.height / 848.0)
        depth = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_L2, 3) / k
        ratio = np.clip((scene / max(1e-4, scene.mean())) / (filmed / max(1e-4, filmed.mean())), 0.7, 1.35)
        shadow = np.clip(1 - Ln, 0, 1)[..., None]
        lit = f * ratio ** (0.45 + cool * (0.2 + 0.25 * shadow))
        if cool > 0.05:
            # the filmed sun as a rim: pixels warm and much brighter than the person right around them (backlit
            # hair, the edge of a shoulder) - not a bright yellow vest, which is as bright as itself all over.
            # Taken down to that surrounding level and to the place's colour
            sig = max(3.0, self.height * 0.035)
            wsum = cv2.GaussianBlur(solid.astype(np.float32), (0, 0), sig)
            Lloc = cv2.GaussianBlur(L * solid, (0, 0), sig) / np.maximum(wsum, 1e-3)
            mxf, mnf = f.max(axis=2), f.min(axis=2)
            # orange (red over green: a yellow vest is not) and saturated (skin is less)
            warmth = np.clip(((f[..., 0] - f[..., 1]) / (mxf + 1e-3) - 0.12) * 5, 0, 1) *                 np.clip(((mxf - mnf) / (mxf + 1e-3) - 0.32) * 4, 0, 1)
            excess = np.clip((L / np.maximum(Lloc, 1e-3) - 1.05) * 2.5, 0, 1)
            sun = cv2.GaussianBlur(excess * warmth * alpha, (0, 0), 1.0)[..., None] * cool
            if held is not None:
                sun = sun * (1 - held[..., None])  # a red flower is warm and bright, not the low sun
            level = (np.minimum(L, Lloc * 1.12) / np.maximum(L, 1e-3))[..., None]
            grey = L[..., None] * ratio / max(1e-3, float((ratio * [0.299, 0.587, 0.114]).sum()))
            calm = (lit * 0.45 + grey * 0.55) * level
            lit = lit * (1 - 0.75 * sun) + calm * 0.75 * sun
            self.sun = sun[..., 0]
            # the rest of the filmed key light's warmth, off the highlights
            light = np.clip(body / key, 0.85, 1.18) ** 0.6
            top = (np.clip((Ln - 0.55) / 0.4, 0, 1) ** 1.5)[..., None] * cool
            lit = lit * (1 + (light - 1) * top)
            lit = self._ambient(lit, f0, b, solid, ring, cool, held)
        if self.relight > 0:
            # warm light from below and from the glowing side: strongest on legs and hems near the lava
            low = np.zeros(alpha.shape, np.float32)
            count, labels, stats, _ = cv2.connectedComponentsWithStats(solid.astype(np.uint8))
            ys = np.arange(alpha.shape[0], dtype=np.float32)[:, None]
            for c in range(1, count):
                top, hgt = stats[c, cv2.CC_STAT_TOP], max(8, stats[c, cv2.CC_STAT_HEIGHT])
                m = labels == c
                low[m] = np.broadcast_to(np.clip((ys - top) / hgt, 0, 1), alpha.shape)[m]
            low = cv2.GaussianBlur(low, (0, 0), 2)
            warm = field * (0.4 + 0.75 * low ** 1.4)
            near = warm[..., None] * colour
            if held is not None:
                near = near * (1 - 0.75 * held[..., None])
            rim = (np.clip(1 - depth / 2.5, 0, 1) * alpha)[..., None]
            lit = lit * (1 + self.relight * 1.1 * near) + self.relight * (0.05 * near + 0.5 * rim * near)
        if self.wrap > 0:
            soft = cv2.GaussianBlur(b, (0, 0), 6)
            edge = np.clip(1 - depth / 2.0, 0, 1)[..., None] * a
            if held is not None:
                edge = edge * (1 - held[..., None])  # a thin stem is all edge: the wrap turned it to snow
            lit = lit * (1 - self.wrap * edge) + soft * self.wrap * edge
        if self.contact > 0:
            # a soft shadow around the people, longer downwards (light from above and from the glowing ground)
            k = max(3, int(self.height * 0.012))
            shade = cv2.GaussianBlur(alpha, (0, 0), k * 2)
            down = np.zeros_like(shade)
            down[k:] = shade[:-k]
            occ = np.clip(np.maximum(shade, down) * 1.4, 0, 1)[..., None]
            b = b * (1 - self.contact * occ * (1 - 0.6 * field[..., None]))
        out = lit * a + b * (1 - a)
        return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)

    def _ambient(self, lit, f0, b, solid, ring, cool, held=None):
        """A place lit by no fire (snow, a forest, a night street): the people take its light, measured in LAB
        against the drawn place right around them. Done by eye, the warm street sun stayed on the hair and a
        bright vest stayed street-bright, so each step is measured:
          - colour spread: the people's colours spread around their own cast no more than the place's do around
            its cast (a dim forest is grey-blue, a sunlit street is not);
          - highlights: warm ones (the low sun on hair, a shoulder) are pulled to the colour of the place's own
            highlights; neutral and cool ones and a coloured garment's (a green-yellow vest) are not;
          - exposure: their near-whites (gloves, a white collar) no brighter than the place's diffuse white (the
            snow in its own shade), at most 0.65x.
        Skin hues get a quarter of the colour changes, so faces stay natural; so does what hands hold."""
        pl = cv2.cvtColor(np.clip(b, 0, 1).astype(np.float32), cv2.COLOR_RGB2LAB)
        sl = cv2.cvtColor(np.clip(f0, 0, 1).astype(np.float32), cv2.COLOR_RGB2LAB)
        rp, rs = pl[ring][::2], sl[ring][::2]

        def spread(x):
            return float(np.hypot(x[:, 1] - x[:, 1].mean(), x[:, 2] - x[:, 2].mean()).mean())

        hi = rp[rp[:, 0] > np.percentile(rp[:, 0], 90)]
        cast = rp[:, 1:].mean(axis=0)
        # the place's diffuse white: its near-neutral (around its own cast) bright pixels, the middle of them
        neutral = rp[np.hypot(rp[:, 1] - cast[0], rp[:, 2] - cast[1]) < 8]
        white = float(np.percentile(neutral[:, 0], 40)) if len(neutral) > 200 and             np.percentile(neutral[:, 0], 40) > 35 else 100.0
        now = np.array([*hi[:, 1:].mean(axis=0), spread(rp), spread(rs), white, *cast], np.float32)
        self.amb = now if self.amb is None else self.amb * 0.85 + now * 0.15
        hab, p_spread, s_spread, white = self.amb[:2], self.amb[2], self.amb[3], float(self.amb[4])
        lab = cv2.cvtColor(np.clip(lit, 0, 1).astype(np.float32), cv2.COLOR_RGB2LAB)
        Lc, A, B = lab[..., 0], lab[..., 1], lab[..., 2]
        C = np.hypot(A, B)
        hue = np.degrees(np.arctan2(B, A))
        band = lambda x, a0, a1, b0, b1: np.clip((x - a0) / (a1 - a0), 0, 1) * np.clip((b1 - x) / (b1 - b0), 0, 1)
        skin = band(hue, 25, 38, 68, 80) * band(C, 6, 12, 35, 48) * band(Lc, 20, 35, 85, 95)
        keep = 1 - 0.75 * (skin if held is None else np.maximum(skin, held))
        # 1. colour spread, toward the place's own cast (toward theirs, a warm cast, it warmed white gloves)
        inside = solid if solid.sum() > 64 else np.ones_like(solid)
        cA, cB = float(self.amb[5]), float(self.amb[6])
        k = 1 - (1 - float(np.clip(p_spread / max(s_spread, 1e-3), 0.45, 1.0))) * cool * keep
        A = cA + (A - cA) * k
        B = cB + (B - cB) * k
        # 2. warm highlights to the place's highlight colour (a and b both warm: orange to gold, not a green vest)
        top = np.clip((Lc - 40) / 30, 0, 1) ** 1.5
        warm = np.clip((B - hab[1]) / 20, 0, 1) * np.clip((A + 2) / 6, 0, 1)
        w = (0.75 * top * warm * cool * keep)
        A = A + (hab[0] - A) * w
        B = B + (hab[1] - B) * w
        # 3. exposure
        # their near-whites: bright and near-neutral (a vest's fluorescent yellow is not a white)
        near = inside & (C < 14)
        p97 = float(np.percentile(Lc[near], 99.5)) if near.sum() > 64 else float(np.percentile(Lc[inside], 97))
        g = float(np.clip(white / max(p97, 1e-3), 0.65, 1.0)) ** cool
        self.dbg = (round(float(np.mean(k)), 3), round(g, 3), np.round(self.amb, 1))
        lab = np.dstack([Lc * g, A * g, B * g])
        out = cv2.cvtColor(lab.astype(np.float32), cv2.COLOR_LAB2RGB)
        return out


class RVM:
    """Robust Video Matting (onnx, the copy Time Strata downloads): a soft matte of people that keeps what they
    carry (a backpack SAM's body points left out). Recurrent: call it on the frames in order."""

    def __init__(self, path, gpu=True):
        import onnxruntime as ort
        providers = ["CPUExecutionProvider"]
        if gpu and "CUDAExecutionProvider" in ort.get_available_providers():
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        self.session = ort.InferenceSession(path, opts, providers=providers)
        self.state = [np.zeros((1, 1, 1, 1), np.float32)] * 4

    def __call__(self, rgb):
        h, w = rgb.shape[:2]
        ratio = np.array([min(1.0, max(0.1, 512.0 / max(h, w)))], np.float32)
        src = np.ascontiguousarray(rgb[..., :3].transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
        _fgr, pha, *self.state = self.session.run(None, {"src": src, "r1i": self.state[0], "r2i": self.state[1],
                                                          "r3i": self.state[2], "r4i": self.state[3],
                                                          "downsample_ratio": ratio})
        return np.clip(pha[0, 0], 0.0, 1.0)


def rvm_file(webui_dir):
    for name in ("rvm_resnet50_fp32.onnx", "rvm_mobilenetv3_fp32.onnx"):
        path = os.path.join(webui_dir, "models", "time-strata", name)
        if os.path.isfile(path):
            return path
    return None


def hands(kps, threshold=0.3):
    """The hands seen on a frame, from DWPose's whole-body keypoints [n, 133, 3]: [(points [k, 2], size in px)].
    The list's `.bodies` holds every body keypoint seen ([m, 2]): a part with one in it is a person, not held."""
    out = HandList()
    if kps is not None and len(kps):
        b = np.asarray(kps)[:, :17]
        out.bodies = b[b[..., 2] >= threshold][:, :2].astype(np.float32)
    for k in kps if kps is not None else ():
        for lo in (91, 112):
            pts = k[lo:lo + 21]
            ok = pts[:, 2] >= threshold
            if ok.sum() >= 5:
                xy = pts[ok, :2].astype(np.float32)
                out.append((xy, max(8.0, float(np.hypot(*(xy.max(0) - xy.min(0)))))))
    return out


class HandList(list):
    bodies = np.zeros((0, 2), np.float32)


def gaps(core, soft, least=40):
    """Where RVM (`soft`, 0..1) sees the street inside the people's outline (`core`, 0..1): between an arm and a coat, two
    legs. Uint8 mask of the places of at least `least` px; SAM's outline goes straight over them."""
    import cv2
    holes = ((soft < 0.5) & (core > 0.5)).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(holes, connectivity=8)
    keep = np.flatnonzero(stats[:, cv2.CC_STAT_AREA] >= least)
    return np.isin(labels, keep[keep > 0]).astype(np.uint8)


def open_gaps(core, soft, holes, behind, grow=4):
    """(core, soft) with the `holes` (gaps()) open where a second look, BiRefNet's (`behind`: 1 where it too sees no
    person), agrees. Both must: RVM alone also misses a dark coat on a dark street, or a bag in a hand. In an open gap
    RVM's edge is made firm, or the old street would show through its thin middle (2026-12-22: a cream line of a wet
    street between a woman's arm and her coat)."""
    import cv2
    if not holes.any():
        return core, soft
    n, labels = cv2.connectedComponents(holes, connectivity=8)
    size = np.bincount(labels.ravel(), minlength=n)
    agree = np.bincount(labels.ravel(), weights=(behind.ravel() > 0), minlength=n) / np.maximum(size, 1)
    agree[0] = 0
    seen = (agree >= 0.6)[labels].astype(np.uint8)
    if not seen.any():
        return core, soft
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1,) * 2)
    there = cv2.GaussianBlur(cv2.dilate(seen, kernel).astype(np.float32), (0, 0), 1.0)
    firm = np.clip((soft - 0.45) / 0.5, 0, 1)
    return core * (1 - there), soft * (1 - there) + firm * there


def close_blinks(matte, outlines, cuts=(), least=40):
    """The matte (N x H x W, uint8, changed in place) without the gaps that are open for one frame only. `outlines`: the
    people as SAM has them, 0..1, any size. A real gap is there in the frame before or after too, or the place where it
    is lies open in both. The shine on the toe of a black shoe, as golden as the wet street behind it, was open for one
    frame, and the white sand of the new place looked through the shoe (2026-12-23). Returns how many were closed."""
    import cv2
    count, height, width = matte.shape
    inner = max(2, round(0.006 * min(width, height)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * inner + 1,) * 2)
    starts, seen, closed = {int(c) for c in cuts}, {}, 0

    def look(i):
        """(the open gaps inside the people, all that is open, the inside) of frame i, as it was made."""
        if i not in seen:
            hard = (cv2.resize(outlines[i].astype(np.float32), (width, height), interpolation=cv2.INTER_LINEAR) > 0.5)
            inside = cv2.erode(hard.astype(np.uint8), kernel)
            lies_open = (matte[i] < 128).astype(np.uint8)
            seen[i] = lies_open & inside, lies_open, inside
        return seen[i]

    for i in range(count):
        beside = ([i - 1] if i and i not in starts else []) + ([i + 1] if i + 1 < count and i + 1 not in starts else [])
        around = {j: look(j) for j in [i] + beside}           # before frame i is changed
        for j in [j for j in seen if j < i]:
            del seen[j]
        gap, _, inside = around[i]
        if not gap.any() or not beside:
            continue
        n, labels, stats, _ = cv2.connectedComponentsWithStats(gap, connectivity=8)
        wrong = np.zeros_like(gap)
        near = None
        for k in range(1, n):
            x, y, w, h, area = stats[k]
            if area < least:
                continue
            box = np.s_[y:y + h, x:x + w]
            part = labels[box] == k
            if near is None:
                near = {j: cv2.dilate(around[j][0], kernel) for j in beside}
            if (max(near[j][box][part].mean() for j in beside) < 0.3
                    and min(around[j][1][box][part].mean() for j in beside) < 0.5):
                wrong[box] |= part.astype(np.uint8)
                closed += 1
        if wrong.any():
            over = cv2.GaussianBlur((cv2.dilate(wrong, kernel) & inside).astype(np.float32), (0, 0), 1.0)
            matte[i] = np.maximum(matte[i], np.clip(over * 255 + 0.5, 0, 255).astype(np.uint8))
    return closed


def join_mattes(sam, rvm, reach=21, threshold=0.5, frame=None, held=(), found=None):
    """SAM's people ([H, W] 0/1, who is a person) joined with RVM's solid parts near them (what they hold or wear),
    as a hard mask. RVM alone also takes bushes and posts; near SAM's people it adds only what touches them.
    frame (RGB uint8) and held (hands() of the frame): a small part beside a hand is what the hand holds; each one
    kept that way is added to the list `found` as (the part, the part with its stem) ([H, W] bool), for fill_held
    and held_alpha."""
    if rvm is None:
        return sam
    near = cv2.dilate(sam.astype(np.uint8), np.ones((reach, reach), np.uint8))
    extra = (rvm >= threshold) & (near > 0) & (sam == 0)
    taken = _held_parts(sam, frame, held) if frame is not None and held else []
    if taken:
        # beside a held thing and its stem, RVM's soft cloud is the filmed background (a grey patch of street came
        # along under a held flower): there the thing and its stem come from SAM and the frame's own line only
        zone = np.zeros(sam.shape, bool)
        for island, kept in taken:
            r = max(3, int(np.sqrt(island.sum())))
            zone |= cv2.dilate(kept.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2)) > 0
        extra &= ~(zone & ~(cv2.dilate(sam.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0))
        if found is not None:
            found.extend(taken)
    m = ((sam > 0) | extra).astype(np.uint8)
    for _, kept in taken:
        m[kept] = 1
    count, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if count <= 2 or not sam.any():
        return m
    # a small part of the matte beside someone, not joined to them: the head of a flower held by its thin stem (the
    # stem is too thin for both mattes), or a scrap of the background. Joined back along RVM's soft matte where that
    # runs to them as a thin line (the stem); else left out - alone it floated in the air as a blob. Someone small
    # far away is a part of their own too, but taller than wide or not next to anyone, and stays
    areas = stats[1:, cv2.CC_STAT_AREA]
    big = areas.max()
    bodies = [c for c in range(1, count) if stats[c, cv2.CC_STAT_AREA] >= 0.15 * big]
    body = np.isin(labels, bodies)
    near_body = cv2.dilate(body.astype(np.uint8), np.ones((8 * reach + 1,) * 2, np.uint8)) > 0
    for c in range(1, count):
        x, y, bw, bh, area = stats[c]
        if c in bodies or bh > 1.6 * bw and area > 64 or not near_body[labels == c].any():
            continue
        island = labels == c
        line = _bridge(island, body, rvm, reach) if area >= 24 else None
        if line is None:
            m[island] = 0
        else:
            m[line] = 1
    return m


def _held_parts(sam, frame, held):
    """What the hands hold: [(SAM's small part, the part with its stem)]. RVM often misses a small thing held out
    at arm's length (a carnation moving or small: its matte was empty there until it came closer), but SAM had it as
    a part of the person apart from the body: it is kept when it is right beside a hand and joined to that hand
    along the thin line the frame shows (its stem); see _held."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats((sam > 0).astype(np.uint8), connectivity=8)
    if count <= 2:
        return []
    big = stats[1:, cv2.CC_STAT_AREA].max()
    body = np.isin(labels, [c for c in range(1, count) if stats[c, cv2.CC_STAT_AREA] >= 0.15 * big])
    evidence, out = None, []
    bodies = getattr(held, "bodies", np.zeros((0, 2), np.float32)).astype(int)
    for c in range(1, count):
        x, y, bw, bh, area = stats[c]
        # not a person: someone small far away (a child beside a man's hand) is a part of their own too, but taller
        # than wide, or with a head, shoulder or hip of DWPose's in it
        if not 24 <= area < 0.15 * big or bh > 1.6 * bw and area > 64:
            continue
        island = labels == c
        inside = (bodies[:, 0] >= 0) & (bodies[:, 0] < sam.shape[1]) & (bodies[:, 1] >= 0) & (bodies[:, 1] < sam.shape[0])
        if inside.any() and cv2.dilate(island.astype(np.uint8), np.ones((9, 9), np.uint8))[
                bodies[inside, 1], bodies[inside, 0]].any():
            continue
        if evidence is None:
            evidence = _thin_lines(frame)
        kept = _held(island, body, held, evidence)
        if kept is not None:
            out.append((island, kept))
    return out


def steady_held(found, span=4, need=5):
    """The frames whose held parts (join_mattes' `found`, {frame: list}) last: found on at least `need` of the
    2 x span + 1 frames around. A thing in a hand stays there; a far child's head beside a raised hand for two
    frames is not held."""
    have = np.zeros(max(found) + 1 if found else 0, np.int32)
    for i, v in found.items():
        have[i] = bool(v)
    run = np.convolve(have, np.ones(2 * span + 1, np.int32), mode="same")
    return {i for i, v in found.items() if v and run[i] >= need}


def held_alpha(parts, shape, edge=0.6):
    """Alpha for what hands hold (join_mattes' / fill_held's `found` of a frame): a small thing and its thin stem
    lose most of themselves to the people's 1 px erosion and wide soft edge (a carnation turned pale and its stem
    vanished), so they get no erosion and a hard edge. None when there are none."""
    if not parts:
        return None
    m = np.zeros(shape, np.float32)
    for _, kept in parts:
        m[kept] = 1
    return cv2.GaussianBlur(m, (0, 0), edge)


def fill_held(hard, frames, found, hands_at, starts=(), window=6, ratio=0.5):
    """Frames where SAM lost what a hand holds (a flower's head blinked out for a few frames while it moved): the
    held part (join_mattes' `found`, {frame: [[H, W] bool]}) of a frame within `window` of the same shot that has
    it is looked for in this frame around where it was (colour match over its shape; the best of those frames, and
    only a clear one: its error at most `ratio` x the typical error around it), then joined to the hand
    (hands_at(frame) -> hands()) along the frame's own stem, as join_mattes does. Returns how many frames got one."""
    n, h, w = hard.shape
    bounds = [0] + sorted(int(s) for s in starts if 0 < s < n) + [n]
    shot = np.searchsorted(bounds, np.arange(n), side="right")
    filled, more = 0, {}
    for i in range(n):
        if found.get(i):
            continue
        near = [j for j in found if found[j] and 0 < abs(j - i) <= window and shot[j] == shot[i]]
        if not near:
            continue
        best = None
        for j in near:
            for part, _ in found[j]:
                ys, xs = np.nonzero(part)
                y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
                reach = 4 + 6 * abs(i - j)
                sy0, sy1, sx0, sx1 = max(0, y0 - reach), min(h, y1 + reach), max(0, x0 - reach), min(w, x1 + reach)
                if sy1 - sy0 <= y1 - y0 or sx1 - sx0 <= x1 - x0:
                    continue
                weight = part[y0:y1, x0:x1].astype(np.float32)
                score = cv2.matchTemplate(frames[i][sy0:sy1, sx0:sx1].astype(np.float32),
                                          frames[j][y0:y1, x0:x1].astype(np.float32), cv2.TM_SQDIFF,
                                          mask=np.repeat(weight[..., None], 3, axis=2))
                err = np.sqrt(np.maximum(np.nan_to_num(score, nan=np.inf), 0) / max(1.0, 3 * weight.sum()))
                dy, dx = np.unravel_index(int(np.argmin(err)), err.shape)
                r = float(err[dy, dx] / max(1e-3, np.median(err[np.isfinite(err)])))
                if r <= ratio and (best is None or r < best[0]):
                    spot = np.zeros((h, w), bool)
                    spot[sy0 + dy:sy0 + dy + y1 - y0, sx0 + dx:sx0 + dx + x1 - x0] = part[y0:y1, x0:x1]
                    best = (r, spot)
        if best is None or hard[i][best[1]].mean() > 0.5:
            continue
        line = _held(best[1], hard[i] > 0, hands_at(i), _thin_lines(frames[i]), seen=True)
        if line is not None:
            hard[i][line] = 1
            more[i] = [(best[1], line)]
            filled += 1
    found.update(more)  # after the loop: a part found again is not a source for the next frame
    return filled


def _thin_lines(frame):
    """How much each pixel differs from what lies a few pixels around it (LAB, the largest channel): a thin stem or
    wire stands out, a smooth background does not."""
    lab = cv2.cvtColor(frame[..., :3], cv2.COLOR_RGB2LAB)
    return np.max([np.abs(lab[..., c].astype(np.float32) - cv2.medianBlur(lab[..., c], 7)) for c in range(3)], axis=0)


def _held(island, body, held, evidence, seen=False):
    """The island and the line from it to the hand that holds it ([H, W] bool), or None when no hand is near it
    (within twice the hand's size and no bigger than half the hand's box) or nothing in the frame runs from it to the hand.
    The line follows the frame's thin lines; where none runs there (a blob in the air), the island is not kept,
    unless `seen`: found again from a frame where it was held (fill_held), where a stem blurred by a fast move
    still joins it."""
    from skimage.graph import route_through_array
    h, w = island.shape
    ys, xs = np.nonzero(island)
    best = None
    for xy, size in held:
        d = float(np.min(np.hypot(xs[:, None] - xy[None, :, 0], ys[:, None] - xy[None, :, 1])))
        if d <= 2 * size and len(ys) <= 0.5 * size * size and (best is None or d < best[0]):
            best = (d, xy, size)
    if best is None:
        return None
    _, xy, size = best
    pad = int(size)
    y0 = int(max(0, min(ys.min(), xy[:, 1].min()) - pad))
    y1 = int(min(h, max(ys.max(), xy[:, 1].max()) + pad + 1))
    x0 = int(max(0, min(xs.min(), xy[:, 0].min()) - pad))
    x1 = int(min(w, max(xs.max(), xy[:, 0].max()) + pad + 1))
    e, isl, per = evidence[y0:y1, x0:x1], island[y0:y1, x0:x1], body[y0:y1, x0:x1]
    hand = np.zeros(per.shape, np.uint8)
    for x, y in xy.astype(int):
        if y0 <= y < y1 and x0 <= x < x1:
            hand[y - y0, x - x0] = 1
    hand = cv2.dilate(hand, np.ones((int(size / 3) | 1,) * 2, np.uint8)) > 0
    target = (per & hand) if (per & hand).any() else hand
    if not target.any():
        return None
    iy, ix = np.nonzero(isl)
    ty, tx = np.nonzero(target)
    k = int(np.argmin(cv2.distanceTransform((~target).astype(np.uint8), cv2.DIST_L2, 3)[iy, ix]))
    j = int(np.argmin(cv2.distanceTransform((~isl).astype(np.uint8), cv2.DIST_L2, 3)[ty, tx]))
    cost = 1.0 / (np.minimum(e, 40.0) + 2.0) + 0.15  # + a price per pixel: straight where the stem barely shows
    cost[isl | per] = 0.01
    path, _ = route_through_array(cost, (iy[k], ix[k]), (ty[j], tx[j]), fully_connected=True, geometric=True)
    path = np.asarray(path)
    gap = ~(isl | per)[path[:, 0], path[:, 1]]
    along = e[path[:, 0], path[:, 1]][gap]
    # a stem: short, and standing out all along (its weakest fifth still well above the frame's own texture there)
    if gap.sum() > 1.5 * size or (not seen and len(along)
                                  and np.percentile(along, 20) < max(6.0, 3 * float(np.median(e)))):
        return None
    out = np.zeros((h, w), np.uint8)
    out[y0 + path[:, 0], x0 + path[:, 1]] = 1
    # 3 px: a held thing keeps its full edge (held_alpha), so this is the stem itself, not the street beside it
    return (cv2.dilate(out, np.ones((3, 3), np.uint8)) > 0) | island


def _bridge(island, body, rvm, reach):
    """The thin line from an island of the matte to the body it belongs to, along the strongest of RVM's soft matte
    ([H, W] bool, 5 px wide so it outlasts the matte's 1 px erosion), or None when nothing joins them there: the soft
    matte must hold (>= 0.15) all the way and average >= 0.3 along a line no longer than 4 x reach."""
    from skimage.graph import route_through_array
    h, w = rvm.shape
    ys, xs = np.nonzero(island)
    pad = reach * 3
    y0, y1, x0, x1 = max(0, ys.min() - pad), min(h, ys.max() + pad + 1), max(0, xs.min() - pad), min(w, xs.max() + pad + 1)
    r, isl, per = rvm[y0:y1, x0:x1], island[y0:y1, x0:x1], body[y0:y1, x0:x1]
    if not per.any():
        return None
    region = (r >= 0.15) | isl | per
    _, lb = cv2.connectedComponents(region.astype(np.uint8), connectivity=8)
    if not (set(np.unique(lb[isl])) & set(np.unique(lb[per]))) - {0}:
        return None
    d_per = cv2.distanceTransform((~per).astype(np.uint8), cv2.DIST_L2, 3)
    iy, ix = np.nonzero(isl)
    k = int(np.argmin(d_per[iy, ix]))
    if d_per[iy[k], ix[k]] > 4 * reach:
        return None
    d_isl = cv2.distanceTransform((~isl).astype(np.uint8), cv2.DIST_L2, 3)
    py, px = np.nonzero(per)
    j = int(np.argmin(d_isl[py, px]))
    cost = np.where(region, 1.0 / (r + 0.05), 1e6)
    path, _ = route_through_array(cost, (iy[k], ix[k]), (py[j], px[j]), fully_connected=True, geometric=True)
    path = np.asarray(path)
    gap = ~(isl | per)[path[:, 0], path[:, 1]]
    along = r[path[:, 0], path[:, 1]][gap]
    if len(path) > 4 * reach or (len(along) and (along.min() < 0.15 or along.mean() < 0.3)):
        return None
    out = np.zeros((h, w), np.uint8)
    out[y0 + path[:, 0], x0 + path[:, 1]] = 1
    return cv2.dilate(out, np.ones((5, 5), np.uint8)) > 0


def despill(f, solid, reach=3.0):
    """The edge of a filmed person still holds some of the filmed background (a light sky or ground shows as a
    bright fringe on a dark new place). On the edge, each channel is kept no brighter than the person's own colour
    just inside: dark detail (hair, a sleeve) stays, the fringe goes. f: float RGB 0..1, solid: [H, W] bool."""
    core = cv2.erode(solid.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2).astype(np.float32)
    if not core.any():
        return f
    weight = cv2.GaussianBlur(core, (0, 0), reach)
    inner = cv2.GaussianBlur(f * core[..., None], (0, 0), reach) / np.maximum(weight, 1e-4)[..., None]
    edge = np.clip(1 - cv2.GaussianBlur(core, (0, 0), 1.0), 0, 1) * (weight > 0.02)
    edge = edge[..., None]
    return f * (1 - edge) + np.minimum(f, inner * 1.05) * edge


def soft(mask, edge=1.2, grow=-1):
    """A hard mask -> float alpha: holes filled, `grow` pixels of growth (negative: taken off the edge, which holds
    the filmed background) and a soft edge."""
    from scipy import ndimage
    m = ndimage.binary_fill_holes(mask > 0).astype(np.uint8)
    if grow > 0:
        m = cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=int(grow))
    elif grow < 0:
        m = cv2.erode(m, np.ones((3, 3), np.uint8), iterations=int(-grow))
    return cv2.GaussianBlur(m.astype(np.float32), (0, 0), edge) if m.any() else m.astype(np.float32)

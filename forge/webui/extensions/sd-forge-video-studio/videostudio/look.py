"""The finishing passes of Replace the environment, the steps a compositor does after the plate is drawn so the
filmed people and the new place read as one shot. numpy and OpenCV only (the engine runs them on every frame).

On the plate (behind the people):
  - leftover colours  green plants the keyframes kept are turned to the place's ash (unless the words ask for green)
  - lava            for a place with glowing ground: thin far-away veins dropped, the channels given a cracked black
                    crust with bright gaps that flows along the channel and pulses slowly (camera-locked flow maps)
  - stones          dark solid stones under every planted foot, held to the ground along the camera track, so
                    nobody steps in the lava
  - ground light    the glowing areas light the ground around them, falling off with distance
  - haze            the far field fades into smoke lit from below
  - heat            a light shimmer above the glowing ground and rising embers with motion blur
On the people (comp.Comp): matched to the plate's blacks and light level, lit warm from below and from the lava side.
Over the whole comp, people and plate together: bloom, one grade curve, grain and a slight vignette.
"""

import math

import cv2
import numpy as np

GREEN_WORDS = ("green", "grass", "forest", "tree", "jungle", "meadow", "garden", "park", "leaf", "leaves", "moss",
               "field", "spring", "summer")


# ----------------------------------------------------------------------------------------------- measurements

def emission(b):
    """How much each pixel gives off light (lava, fire): bright and saturated warm pixels, 0..1. b: float RGB."""
    mx, mn = b.max(axis=2), b.min(axis=2)
    sat = (mx - mn) / (mx + 1e-4)
    warm = np.clip((b[..., 0] - b[..., 2]) / (mx + 1e-4), 0, 1)
    return np.clip((mx - 0.42) / 0.35, 0, 1) * np.clip((sat - 0.3) / 0.35, 0, 1) * np.clip(warm * 1.6, 0, 1)


def farness(h, w, r=1.0):
    """A depth guess for a camera on the ground: the top of the picture is far, the bottom near. [H, 1] 0..1.
    r: how far down the far distance reaches, against a camera that sees a horizon (1; a camera looking down: less)."""
    y = np.arange(h, dtype=np.float32)[:, None] / h
    return np.clip(1 - y / (0.55 * r), 0, 1) ** 1.3


def blur(x, sigma):
    """A Gaussian blur; wide ones are done on a smaller copy (the same look, a fraction of the time)."""
    if sigma < 5:
        return cv2.GaussianBlur(x, (0, 0), sigma)
    h, w = x.shape[:2]
    f = 4 if sigma >= 12 else 2
    small = cv2.resize(x, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / f)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def lum(b):
    return b[..., 0] * 0.299 + b[..., 1] * 0.587 + b[..., 2] * 0.114


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def full_rate(track, every, n):
    """The plate's camera track (H[t]: plate frame t -> t-1) at the video's own rate: [n, 3, 3], frame i -> i-1."""
    from scipy.linalg import sqrtm
    out = np.repeat(np.eye(3)[None], n, axis=0)
    for t in range(1, len(track)):
        H = track[t] / track[t][2, 2]
        if every == 2:
            r = np.real(sqrtm(H))
            r = r / r[2, 2]
            for i in (2 * t - 1, 2 * t):
                if i < n:
                    out[i] = r
        elif every == 1 and t < n:
            out[t] = H
        else:
            r = np.real(sqrtm(H)) if every > 1 else H
            for i in range(every * (t - 1) + 1, every * t + 1):
                if i < n:
                    out[i] = r / r[2, 2]
    return out


def chain(cams):
    """C[i]: frame i -> frame 0. between(a, b) = inv(C[a]) @ C[b] takes frame b's pixels to frame a."""
    C = np.empty_like(cams)
    C[0] = np.eye(3)
    for i in range(1, len(cams)):
        C[i] = C[i - 1] @ cams[i]
        C[i] /= C[i][2, 2]
    return C


def to_frame(C, a, b, pts):
    """Points given in frame a's pixels, seen in frame b. pts [k, 2]."""
    M = np.linalg.inv(C[b]) @ C[a]
    p = np.c_[pts, np.ones(len(pts))] @ M.T
    return p[:, :2] / p[:, 2:3]


# ----------------------------------------------------------------------------------------------- textures

def _noise(size, cells, rng):
    """Tileable smooth value noise, [size, size] float -1..1."""
    g = rng.standard_normal((cells, cells)).astype(np.float32)
    g = np.tile(g, (3, 3))
    big = cv2.resize(g, (size * 3, size * 3), interpolation=cv2.INTER_CUBIC)
    n = big[size:2 * size, size:2 * size]
    return n / (np.abs(n).max() + 1e-6)


def crack_texture(size=512, cells=34, seed=3):
    """Tileable cracked crust: 1 in the cracks between plates, 0 on the plates (Voronoi F2 - F1, the cracks a little
    wavy). [size, size] float."""
    from scipy.spatial import cKDTree
    rng = np.random.default_rng(seed)
    pts = rng.random((cells * cells, 2)) * size
    tiles = np.concatenate([pts + np.array([dx, dy]) * size for dx in (-1, 0, 1) for dy in (-1, 0, 1)])
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    warp = 6.0 * np.stack([_noise(size, 8, rng), _noise(size, 8, rng)], -1)
    q = np.stack([xx, yy], -1) + warp
    d, _ = cKDTree(tiles).query(q.reshape(-1, 2), k=2)
    gap = (d[:, 1] - d[:, 0]).reshape(size, size)
    width = size / cells * 0.07
    crack = np.exp(-(gap / width) ** 2)
    fine = 0.5 + 0.5 * _noise(size, 64, rng)
    patches = 0.5 + 0.5 * _noise(size, 10, rng)  # some cracks wide open, others nearly closed
    return np.clip(crack * (0.6 + 0.6 * fine) * (0.25 + 1.0 * patches), 0, 1).astype(np.float32)


# ----------------------------------------------------------------------------------------------- stones

def plan_stones(feet, C, height, still=0.012, merge=0.6):
    """Stones where feet are planted. feet: {frame: [(x, y, size)]} foot contact points (size: about the person's
    height in pixels). A foot that stays in place (after the camera's motion) between two checks is planted; plants
    close together become one stone. Returns [(anchor frame, x, y, radius)] in the anchor frame's pixels."""
    frames = sorted(feet)
    planted = []
    for a, b in zip(frames, frames[1:]):
        if not feet[a] or not feet[b] or b - a > 4:
            continue
        pa = np.array([[x, y] for x, y, _ in feet[a]], np.float64)
        pb = np.array([[x, y] for x, y, _ in feet[b]], np.float64)
        seen = to_frame(C, a, b, pa)
        for k, (x, y, s) in enumerate(feet[a]):
            d = np.linalg.norm(pb - seen[k], axis=1)
            if d.min() < max(2.0, still * height):
                planted.append((b, float(pb[d.argmin()][0]), float(pb[d.argmin()][1]), s))
    stones = []
    for f, x, y, s in planted:
        r = 0.07 * s
        hit = None
        for k, (fa, sx, sy, sr) in enumerate(stones):
            if abs(f - fa) > 90:
                continue
            px, py = to_frame(C, fa, f, np.array([[sx, sy]]))[0]
            if math.hypot(px - x, (py - y) * 1.6) < merge * (sr + r):
                hit = k
                break
        if hit is None:
            stones.append((f, x, y, r))
        else:
            fa, sx, sy, sr = stones[hit]
            stones[hit] = (fa, sx, sy, max(sr, r))
    return stones


def stone_sprite(radius, seed, crack=None):
    """A dark basalt stone seen from above at an angle, RGBA float, the stone about `radius` wide each way, and its
    edge (0..1, the outer rim that lava touching it lights)."""
    rng = np.random.default_rng(seed)
    rx, ry = radius * 1.15, radius * 0.62
    size = int(rx * 2 + 8)
    hgt = int(ry * 2 + 8)
    yy, xx = np.mgrid[0:hgt, 0:size].astype(np.float32)
    cx, cy = size / 2, hgt / 2
    ang = np.arctan2((yy - cy) / ry, (xx - cx) / rx)
    wob = sum(rng.uniform(0.04, 0.10) * np.cos(k * ang + rng.uniform(0, 6.3)) for k in (2, 3, 5))
    r = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2) / (1 + wob)
    # a crisp outline: a soft one read as a translucent smear on the lava
    a = smoothstep(1.0, 0.94, r)
    tex = cv2.resize(rng.random((max(2, hgt // 3), max(2, size // 3))).astype(np.float32), (size, hgt),
                     interpolation=cv2.INTER_CUBIC)
    fine = cv2.resize(rng.random((max(2, hgt // 2 + 1), max(2, size // 2 + 1))).astype(np.float32), (size, hgt),
                      interpolation=cv2.INTER_LINEAR)
    dome = np.sqrt(np.clip(1 - np.clip(r, 0, 1) ** 2, 0, 1))  # a rounded top: lighter on top, dark at the foot
    low = np.clip((yy - cy) / ry, 0, 1)  # the near side faces the camera and the ground: in shadow
    v = (0.08 + 0.03 * tex + 0.07 * fine) * (0.45 + 0.75 * dome) * (1 - 0.45 * low)
    v = v + 0.05 * smoothstep(0.55, 1.0, dome) * (1 - low)  # a dull sheen on the top
    if crack is not None:
        # the crust's own cracks, smaller: the stone is the same rock as the skin around it
        n = crack.shape[0]
        cs = int(min(n - 1, max(24, n * radius / 60)))
        ox, oy = rng.integers(0, n - cs, 2)
        lines = cv2.resize(crack[oy:oy + cs, ox:ox + cs], (size, hgt), interpolation=cv2.INTER_LINEAR)
        v = v * (1 - 0.6 * np.clip(lines * 1.4, 0, 1))
    rgb = np.stack([v * 1.0, v * 0.98, v * 1.0], -1)  # basalt grey, no warm cast of its own
    edge = np.clip(smoothstep(0.8, 0.99, r) * a, 0, 1)
    return np.dstack([rgb, a]).astype(np.float32), edge.astype(np.float32)


# ----------------------------------------------------------------------------------------------- the finish

class Finish:
    """All finishing passes, frame by frame in order. cams: [n, 3, 3] frame i -> i-1 (full_rate). feet: foot contact
    points for the stones, or None. options: names of the passes to run ("stones", "lava", "heat", "grade")."""

    def __init__(self, shape, fps, cams, feet=None, options=("stones", "lava", "heat", "grade"), words="", seed=0,
                 far=None):
        self.h, self.w = shape
        self.fps = float(fps)
        self.cams = cams
        self.C = chain(cams)
        self.opts = set(options)
        if "lava" in self.opts:
            self.opts.add("sky")  # a lava place gets an active volcano's dark, smoky sky (see sky())
        self.green = not any(k in (words or "").lower() for k in GREEN_WORDS)
        self.scale = self.w / 464.0
        # far: the shot's far distance from its first keyframe (Forge): {"band": how far down it reaches, 0..1,
        # "drawn": whether a far subject - a volcano and its crater - was drawn there}. The sky, haze, crater-light and
        # ground-lava heights below were laid out for a camera that sees a horizon (a far band of 18% or more). A
        # camera looking down sees a thin strip of far land over the ground, and at those fixed heights the passes
        # laid a pink sky with an orange underglow over it, a crater's light column over lava spots on the ground,
        # and haze over ground that is near. They follow the strip instead (r: its height against 18%, at least 0.3)
        far = far or {}
        self.r = 1.0 if far.get("band") is None else float(np.clip(float(far["band"]) / 0.18, 0.3, 1.0))
        self.crater = bool(far.get("drawn", True))
        self.far = farness(self.h, self.w, self.r)  # depth follows it too (the lava's veins, crust, embers, haze)
        self.rng = np.random.default_rng(seed + 11)
        self.crack = crack_texture(seed=seed + 5)
        self.flow_noise = _noise(256, 6, self.rng)
        yy, xx = np.mgrid[0:self.h, 0:self.w].astype(np.float32)
        self.grid = np.stack([xx, yy], -1)
        # texture density grows toward the far field (perspective): cells shrink with distance
        self.k = (1.0 / self.scale) * (0.55 + 1.6 * self.far)
        self.phase = [None, None]
        self.period = max(24, int(self.fps * 1.6))
        self.ph = (0.5 + 0.5 * cv2.resize(_noise(64, 5, self.rng), (self.w, self.h))).astype(np.float32)
        self.stones = []
        if feet and "stones" in self.opts:
            self.stones = [(f, x, y, r, *stone_sprite(r, 100 + k, self.crack))
                           for k, (f, x, y, r) in enumerate(plan_stones(feet, self.C, self.h))]
        self.embers = np.zeros((0, 8), np.float32)  # x, y, vx, vy, age, life, heat, size
        self.flow = None
        self.light_col = np.array([1.0, 0.45, 0.12], np.float32)
        self.i = -1
        self.light = np.zeros((self.h, self.w), np.float32)
        self._prev = None
        self.stone_a = np.zeros(shape, np.float32)
        self.edges = {}  # camera.edge_guard's state: the side edges' fixes, smoothed over time
        self.people = None

    def glowing(self, frames):
        """Whether the place has glowing ground (lava, fire) worth the lava, stones and heat passes."""
        picks = frames[::max(1, len(frames) // 12)]
        return float(np.mean([emission(f.astype(np.float32) / 255).mean() for f in picks])) > 0.004

    # -- lava ------------------------------------------------------------------------------------------------
    def _uv(self, i):
        """Two flow-map phases: texture coordinates carried with the camera and the lava's flow, each reset every
        `period` frames (when its weight is 0) so the stretching never builds up."""
        src = None
        out = []
        for p in range(2):
            age = (i + p * self.period // 2) % self.period
            if self.phase[p] is None or age == 0:
                off = self.rng.uniform(0, 512, 2).astype(np.float32)
                self.phase[p] = self.grid * self.k[..., None] + off
            else:
                if src is None:
                    # where each pixel was one frame earlier (the camera), less the lava's own flow
                    src = cv2.perspectiveTransform(self.grid.reshape(-1, 1, 2).astype(np.float64), self.cams[i])
                    src = src.reshape(self.h, self.w, 2).astype(np.float32)
                    if self.flow is not None:
                        src = src - self.flow
                self.phase[p] = cv2.remap(self.phase[p], src[..., 0], src[..., 1], cv2.INTER_LINEAR,
                                          borderMode=cv2.BORDER_REPLICATE)
            out.append((self.phase[p], 1 - abs(2 * age / self.period - 1)))
        return out

    def _flow_field(self, region):
        """The lava's flow: along the channels (structure tensor of the channel mask), toward the camera (down the
        picture, where a stream from the far volcano runs), slow and faster up close. [H, W, 2] px per frame."""
        r = blur(region, 6 * self.scale)
        gx = cv2.Sobel(r, cv2.CV_32F, 1, 0, ksize=5)
        gy = cv2.Sobel(r, cv2.CV_32F, 0, 1, ksize=5)
        s = 14 * self.scale
        jxx, jyy, jxy = (blur(v, s) for v in (gx * gx, gy * gy, gx * gy))
        theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + np.pi / 2  # along the channel, not across it
        d = np.stack([np.cos(theta), np.sin(theta)], -1)
        d *= np.where(d[..., 1:2] < 0, -1.0, 1.0)
        speed = 0.55 * self.scale * (1.15 - 0.8 * self.far)
        return (d * speed[..., None]).astype(np.float32)

    def lava(self, b, i):
        e = emission(b)
        if e.mean() < 0.002:
            return b, e
        s = self.scale
        far = self.far
        # 1. thin veins: thickness of the glowing area; the threshold grows with distance
        region = (blur(e, 1.2 * s) > 0.25).astype(np.uint8)
        dt = cv2.distanceTransform(region, cv2.DIST_L2, 3)
        thick = cv2.dilate(dt, np.ones((5, 5), np.uint8))
        thin = 1 - smoothstep(1.5 * s, (2.5 + 14 * far) * s, thick)
        drop = np.clip(e * 3.0, 0, 1) * np.clip(thin * (0.5 + 0.5 * smoothstep(0.05, 0.3, far))
                                               + smoothstep(0.35, 0.7, far), 0, 1)
        # but not over the horizon: the far distance's own glow (a crater, a lava run down a volcano's slope) taken
        # off left a soft round blob of the fill there, which read as a sun
        y = np.arange(self.h, dtype=np.float32)[:, None] / self.h
        r = self.r
        drop = drop * smoothstep(0.24 * r, 0.36 * r, y)
        # the vein's red fringe goes with it, or a dark outline of it stays behind
        drop = blur(cv2.dilate(drop, np.ones((5, 5), np.uint8)), 1.5 * s)
        keep = 1 - np.clip(e * 2.5 + cv2.dilate(e, np.ones((5, 5), np.uint8)), 0, 1)
        fill = blur(b * keep[..., None], 6 * s) / np.maximum(blur(keep, 6 * s),
                                                                                   1e-3)[..., None]
        b = b * (1 - drop[..., None]) + fill * drop[..., None]
        e = e * (1 - drop)
        t = i / self.fps
        pulse = 1 + 0.16 * np.sin(2 * np.pi * (t / 3.4 + self.ph)) + 0.06 * np.sin(2 * np.pi * (t / 1.3 + 2 * self.ph))
        # 2. every glowing pixel breathes slowly (the cracks of a crust the keyframes drew stay as drawn)
        b = b * (1 + (pulse - 1) * np.clip(e * 1.5, 0, 1))[..., None]
        # 3. wide open glow (a bright river with no crust, which reads as a flat painted texture) gets a cracked
        # crust: plates toward its banks, its hot core open; two flow-map phases along the flow, variance kept
        k = max(3, int(14 * s)) | 1
        open_ = cv2.morphologyEx((e > 0.35).astype(np.uint8), cv2.MORPH_OPEN,
                                 cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        if open_.mean() < 0.002:
            return b, emission(b)
        open_ = cv2.dilate(open_, np.ones((3, 3), np.uint8))
        flow = self._flow_field(open_.astype(np.float32))
        self.flow = flow if self.flow is None else self.flow * 0.9 + flow * 0.1
        cdt = cv2.distanceTransform(open_, cv2.DIST_L2, 3)
        reach = cv2.dilate(cdt, np.ones((int(25 * s) | 1,) * 2, np.uint8))
        core = np.clip(cdt / (reach + 1e-3), 0, 1)
        wide = smoothstep(5 * s, 18 * s, reach)
        tex, wsum = 0, 0
        for uv, wgt in self._uv(i):
            tt = cv2.remap(self.crack, uv[..., 0] % 512, uv[..., 1] % 512, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
            tex = tex + (tt - 0.25) * wgt
            wsum += wgt * wgt
        crack = np.clip(tex / math.sqrt(max(wsum, 1e-3)) + 0.25, 0, 1)
        cover = 0.9 - 0.6 * smoothstep(0.7, 1.0, core) * wide
        crust = cover * (1 - crack)
        hot = np.array([1.0, 0.5, 0.13], np.float32)
        white = np.array([1.0, 0.82, 0.45], np.float32)
        glow = (hot * (0.6 + 0.4 * crack[..., None]) + (white - hot) * (core * wide * crack)[..., None] * 0.35)             * pulse[..., None]
        # the skin is not flat black with gold lines (that read as cartoon cells): it glows dull red toward its
        # cracks and is grey-black with texture away from them
        fringe = blur(crack, 2.5 * s)
        dark = (np.array([0.05, 0.04, 0.038], np.float32) * (0.7 + 0.6 * (1 - crack))[..., None]
                + np.array([0.32, 0.07, 0.0], np.float32) * (fringe ** 1.5)[..., None])
        lava = glow * (1 - crust[..., None]) + dark * crust[..., None]
        lava = lava + b * (0.25 * (1 - crust))[..., None]  # a little of the drawn lava's own shapes and motion
        # not all the way: the keyframes' own lava shows through, so the crust is not one stamped pattern
        # and only on the ground: a far crater's glow under a crust became a ring of cracked cells, a glowing portal
        # on the side of the volcano
        ground = smoothstep(0.2 * r, 0.32 * r, y) * (1 - smoothstep(0.6, 0.9, far))
        a = (blur(open_.astype(np.float32), 2.5 * s) * (1 - 0.5 * far) * 0.78 * ground)[..., None]
        b = b * (1 - a) + lava * a
        return b, emission(b)

    # -- stones ----------------------------------------------------------------------------------------------
    def put_stones(self, b, i, e0):
        for f, x, y, r, sprite, edge in self.stones:
            if abs(i - f) > int(self.fps * 4):
                continue
            fade = 1.0 - smoothstep(self.fps * 3, self.fps * 4, abs(i - f))
            sh, sw = sprite.shape[:2]
            # sprite pixels -> frame f pixels -> frame i pixels
            T = np.array([[1, 0, x - sw / 2], [0, 1, y - sh / 2], [0, 0, 1]], np.float64)
            M = np.linalg.inv(self.C[i]) @ self.C[f] @ T
            corners = cv2.perspectiveTransform(np.array([[[0, 0], [sw, 0], [sw, sh], [0, sh]]], np.float64), M)[0]
            x0, y0 = np.floor(corners.min(axis=0)).astype(int) - 2
            x1, y1 = np.ceil(corners.max(axis=0)).astype(int) + 2
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(self.w, x1), min(self.h, y1)
            if x1 <= x0 or y1 <= y0 or (x1 - x0) * (y1 - y0) > self.w * self.h * 0.25:
                continue
            R = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64) @ M
            warped = cv2.warpPerspective(sprite, R, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=0)
            rim = cv2.warpPerspective(edge, R, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=0)
            roi = b[y0:y1, x0:x1]
            hotspot = float((e0[y0:y1, x0:x1] * warped[..., 3]).sum() / max(1e-3, warped[..., 3].sum()))
            if hotspot < 0.03:
                continue  # dark ground under the foot already: no stone needed
            # solid or not there: a half-strength stone is a translucent brown smear
            a = warped[..., 3:4] * fade * smoothstep(0.03, 0.06, hotspot)
            # its colour is the dark crust's around it (grey alone came out olive under the warm grade, next to a
            # blue-grey crust), a little darker and less saturated
            cool = (warped[..., 3] < 0.02) & (e0[y0:y1, x0:x1] < 0.08)
            col = np.median(roi[cool], axis=0) if cool.sum() > 20 else roi.reshape(-1, 3).mean(axis=0)
            col = (col * 0.7 + col.mean() * 0.3) * 0.85
            mv = float((warped[..., 0] * warped[..., 3]).sum() / max(1e-3, warped[..., 3].sum()))
            shade = warped[..., 0:1] / max(mv, 1e-3)
            # sunk a little into the lava: the lowest part of the stone darkens into a glowing line at its base
            base = np.clip(rim[..., None] * 1.6, 0, 1) * np.clip(e0[y0:y1, x0:x1] * 3, 0, 1)[..., None]
            near = np.clip(e0[y0:y1, x0:x1] * 2.5, 0, 1)[..., None]  # a thin hot rim where lava touches it
            stone = shade * col[None, None] * (1 - 0.5 * base)                 + rim[..., None] * near * np.array([1.0, 0.4, 0.08], np.float32) * 0.9
            # the lava cools dark against the stone: a contact shadow just outside it, heavier on the near side
            ring = cv2.GaussianBlur(warped[..., 3], (0, 0), max(1.0, 0.12 * r)) * (1 - warped[..., 3])
            roi = roi * (1 - 0.55 * fade * ring[..., None])
            b[y0:y1, x0:x1] = roi * (1 - a) + stone * a
            self.stone_a[y0:y1, x0:x1] = np.maximum(self.stone_a[y0:y1, x0:x1], a[..., 0])
        return b

    # -- light and air ---------------------------------------------------------------------------------------
    def ground_light(self, b, e):
        s = self.scale
        light = blur(e, 6 * s) * 0.65 + blur(e, 28 * s) * 1.2
        light = np.clip(light, 0, 1.2)
        self.light = light
        base = lum(b)
        # on the ground: spread over a far crater's smoke and cone it made a round glowing disc
        y = np.arange(self.h, dtype=np.float32)[:, None] / self.h
        add = (light * smoothstep(0.2 * self.r, 0.32 * self.r, y))[..., None] * self.light_col * (0.07 + 0.9 * base[..., None]) *             (1 - e[..., None])
        add *= 1 - self.stone_a[..., None]  # a stone keeps the crust's colour (its rim already glows)
        return b + add

    def sky(self, b, e):
        """An active volcano's sky: the bright, grey, unlit part of the top of the picture (a pale overcast reads as a
        cloudy day) graded down to heavy charcoal and brown smoke, darkest at the top, lit orange from below near the
        ground's edge and above the glow. Its own texture stays; it stays lighter than the dark ground, so the
        volcano's silhouette reads against it."""
        s = self.scale
        L = lum(b)
        mx, mn = b.max(axis=2), b.min(axis=2)
        sat = (mx - mn) / (mx + 1e-4)
        y = np.arange(self.h, dtype=np.float32)[:, None] / self.h
        r = self.r
        prior = 1 - smoothstep(0.42 * r, 0.62 * r, y)
        # smoke lit by the crater (warm) is darkened less and turned from pink to orange: left as it was it stood
        # out as a pale blob over the dark sky
        warm = smoothstep(0.06, 0.25, np.clip((b[..., 0] - b[..., 2]) / (mx + 1e-4), 0, 1))[..., None]
        # the smoke the crater lights (saturated, a little glow of its own) is darkened too: left out, it stayed
        # bright in a darkened sky as a round orange disc around the crater. Only the lava itself is kept
        m = smoothstep(0.26, 0.42, L) * (1 - smoothstep(0.5, 0.8, sat)) * (1 - smoothstep(0.35, 0.7, e)) * prior
        # softened, but each bright pixel keeps at least its own share: blurred alone, the sky's last pixels at a
        # sharp ridge were only half darkened and stood over it as a pale glowing outline
        m = m.astype(np.float32)
        # the sky's boundary (a sharp ridge): the mask, smoothed, goes from sky to land within a few pixels. Smoothed
        # first: over bright, stony ground the mask flips between stones, and taken as a boundary there the mix below
        # smoothed the ground's texture away
        kb = np.ones((max(5, int(2.5 * s) | 1),) * 2, np.uint8)  # wider than a soft (video-drawn) edge
        kw = np.ones((max(9, int(5 * s) | 1),) * 2, np.uint8)
        ms = blur(m, 2.0 * s)
        rim = blur(((cv2.dilate(ms, kw) - cv2.erode(ms, kw)) > 0.6).astype(np.float32), 1.0)[..., None]
        m = np.clip(np.maximum(blur(m, 2.5 * s), m), 0, 1)
        self.rim = None
        if m.mean() < 0.01:
            return b
        gain = (0.34 + 0.36 * np.clip(y / (0.3 * r), 0, 1))[..., None]
        tint = np.array([1.0, 0.9, 0.8], np.float32) * (1 - warm) + np.array([1.05, 0.74, 0.5], np.float32) * warm
        # the clouds' shapes are kept, a little stronger than drawn: darkened as a whole they went flat grey. The
        # crater-lit smoke is darkened almost as much (left brighter it stood out as a round orange sun)
        low = blur(b, 5 * s)
        # (near the sky's boundary the texture only: the full difference overshot at a sharp ridge as a pale line
        # along its top. Not elsewhere: clipped everywhere, the bright ground under a far volcano went soft)
        near = np.clip(blur(rim[..., 0], 5 * s) * 3, 0, 1)[..., None]
        d = 1.5 * (b - low)
        dark = (low + d * (1 - near) + np.clip(d, -0.06, 0.06) * near) * gain ** (1 - 0.15 * warm) * tint
        # orange from below: near where the sky meets the ground or the volcano, and above glowing ground (the
        # ground's glow only: the crater's own, spread wide, was a halo disc around it)
        ground = cv2.GaussianBlur((1 - m) * prior, (0, 0), sigmaX=8 * s, sigmaY=26 * s)
        # only where something glows near: with no lava or crater close by, the orange along the far land's top
        # line read as a glowing cut-out outline over a pink band
        near = blur(np.clip(e * 3, 0, 1), 50 * s)
        ground = ground * smoothstep(0.004, 0.03, near)
        hot = cv2.GaussianBlur(np.clip(e * 3, 0, 1) * smoothstep(0.3 * r, 0.45 * r, y), (0, 0), sigmaX=60 * s, sigmaY=30 * s)
        hot = np.clip(hot / max(1e-3, float(hot.max())), 0, 1) * min(1.0, float(e.mean()) * 40)
        # not over the crater-lit smoke itself: its own warm tint is enough (both together burned a white spot)
        under = (np.clip(0.7 * ground + 0.5 * hot, 0, 1)[..., None]) * (1 - 0.8 * warm)
        dark = dark + under * np.array([0.40, 0.14, 0.03], np.float32) * (0.4 + 0.6 * dark.mean(axis=2, keepdims=True) / 0.3)
        out = b * (1 - m[..., None]) + dark * m[..., None]
        # a pixel half sky, half ridge took the mask's share of the darkening, not its own: more, and it came out
        # darker than both sides (a dark hairline drawn along the ridge's top like a crack); less, and paler (a pale
        # line). On the boundary it is a mix instead: its share of sky from its brightness between the brightest and
        # the darkest pixel around it, and the same mix of those two pixels' finished colours
        out = out + (_edge_mix(L, out, kb) - out) * rim
        self.rim = rim[..., 0]  # haze() leaves it unsharpened
        # the crater's pale pink-white core, alone bright in a darkened sky, read as a white sun: deep orange instead
        core = (np.clip(e * 4, 0, 1) * prior * smoothstep(0.45, 0.8, L))[..., None]
        core = blur(core[..., 0], 1.5 * s)[..., None] * 0.85
        return out * (1 - core) + out * np.array([1.0, 0.6, 0.3], np.float32) * 0.88 * core

    def haze(self, b):
        far = self.far
        warm = blur(self.light, 30 * self.scale)[..., None]
        smoke = np.array([0.10, 0.088, 0.085], np.float32) + warm * np.array([0.35, 0.12, 0.04], np.float32)
        # light: strong haze greyed the whole top third and lifted its blacks. Most of it toward the horizon, less at
        # the very top, where the smoke keeps its own dark tops and lit undersides
        a = (0.24 * far ** 1.4 * (1 - 0.35 * smoothstep(0.85, 1.0, far)))[..., None]
        if self.people is not None:
            # none of it right around the people: a pale veil around a filmed person reads as a cut-out's halo
            near = np.clip(blur(self.people, 10 * self.scale) * 1.6, 0, 1)
            a = a * (1 - 0.7 * near[..., None])
        b = b * (1 - a) + smoke * a
        # distance softens only a little: the far field (the volcano) gets back some of the local contrast that the
        # video model and the haze took, so its silhouette and crater read
        k = (smoothstep(0.35, 0.8, far) * 0.6)
        if getattr(self, "rim", None) is not None:
            k = k * (1 - np.clip(blur(self.rim, 2.0 * self.scale) * 2, 0, 1))  # its sharpening rang along the ridge
        k = k[..., None]
        b = b + k * (b - blur(b, 2.5 * self.scale))
        if not self.crater:
            b = self._ground_colour(b, far)
        return b

    def _ground_colour(self, b, far):
        """A thin strip of far land (a camera looking down, no far subject drawn) in the ground's colour family: Klein
        drew it violet-grey over a neutral ash ground, and the warm passes turned it pink. Its brightness and texture
        stay; its colour goes most of the way to the ground's (the median colour of the non-glowing ground, as a
        ratio to its brightness), more with distance."""
        L = lum(b)
        ground = (self.far[:, 0] < 0.02)
        rows = b[ground].reshape(-1, 3)
        e = emission(b)[ground].reshape(-1)
        rows = rows[(e < 0.02) & (rows.max(axis=1) > 0.03)]
        if len(rows) < 100:
            return b
        ratio = np.median(rows / (lum(rows)[..., None] + 1e-4), axis=0).astype(np.float32)
        pull = (np.clip(far * 1.6, 0, 1) * 0.75 * (1 - np.clip(emission(b) * 3, 0, 1)))[..., None]
        return b * (1 - pull) + L[..., None] * ratio * pull

    def shimmer(self, b, e, i):
        s = self.scale
        heat = blur(e, 10 * s)
        shift = int(14 * s)
        up = np.zeros_like(heat)
        up[:-shift] = heat[shift:]  # hot air rises: the shimmer sits above the glow
        heat = np.clip(np.maximum(heat, up) * 2.2, 0, 1) * (1 - 0.7 * self.far)
        t = i / self.fps
        n = self.flow_noise
        yy = (self.grid[..., 1] / (9 * s) + t * 3.0) % 256
        xx = (self.grid[..., 0] / (9 * s)) % 256
        dx = cv2.remap(n, xx, yy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        dy = cv2.remap(n, (xx + 97) % 256, (yy + 41) % 256, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        amp = 1.3 * s * heat
        return cv2.remap(b, self.grid[..., 0] + dx * amp, self.grid[..., 1] + dy * amp, cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REFLECT)

    def _embers_step(self, e, i):
        s = self.scale
        E = self.embers
        if len(E) and i > 0:
            # the camera moved: carry the embers with it
            p = cv2.perspectiveTransform(E[:, None, :2].astype(np.float64), np.linalg.inv(self.cams[i]))[:, 0]
            E[:, :2] = p
        # spawn over the glow
        total = float(e.sum())
        count = min(5, int(self.rng.poisson(min(4.0, total / (900 * s * s)))))
        if count:
            flat = e.ravel() / max(total, 1e-6)
            idx = self.rng.choice(flat.size, count, p=flat)
            ys, xs = np.divmod(idx, self.w)
            near = 1.15 - 0.8 * self.far[ys, 0]
            new = np.zeros((count, 8), np.float32)
            new[:, 0], new[:, 1] = xs, ys
            new[:, 2] = self.rng.normal(0, 0.35, count) * s * near
            new[:, 3] = -self.rng.uniform(0.6, 2.2, count) * s * near
            new[:, 5] = self.rng.uniform(0.8, 2.6, count) * self.fps
            new[:, 6] = self.rng.uniform(0.6, 1.0, count)
            new[:, 7] = np.where(self.rng.random(count) < 0.2, 2, 1) * near
            E = np.concatenate([E, new]) if len(E) else new
        if len(E):
            prev = E[:, :2].copy()
            t = i / self.fps
            E[:, 2] += 0.08 * s * np.sin(E[:, 1] / (20 * s) + t * 2.1 + E[:, 6] * 9)
            E[:, 3] *= 0.995
            E[:, :2] += E[:, 2:4]
            E[:, 4] += 1
            alive = (E[:, 4] < E[:, 5]) & (E[:, 0] > -20) & (E[:, 0] < self.w + 20) & (E[:, 1] > -20)
            self.embers, prev = E[alive], prev[alive]
            return prev
        self.embers = E
        return np.zeros((0, 2), np.float32)

    def _draw_embers(self, prev, front):
        layer = np.zeros((self.h, self.w, 3), np.uint8)
        E = self.embers
        for k in range(len(E)):
            big = E[k, 7] >= 2
            if big != front:
                continue
            life = E[k, 4] / max(1, E[k, 5])
            flick = 0.75 + 0.25 * math.sin(E[k, 4] * 1.7 + k)
            v = E[k, 6] * (1 - life) ** 0.7 * flick
            col = (255 * min(1, v * 1.2), 255 * v * (0.75 - 0.35 * life), 255 * v * 0.25 * (1 - life))
            p0 = (int(prev[k, 0] * 4), int(prev[k, 1] * 4))
            p1 = (int(E[k, 0] * 4), int(E[k, 1] * 4))
            cv2.line(layer, p0, p1, col, 1 + int(front), cv2.LINE_AA, shift=2)
        f = layer.astype(np.float32) / 255
        if front:
            return blur(f, 1.6 * self.scale) * 1.8
        return f + blur(f, 2.5 * self.scale) * 0.8

    def plate(self, bg, i, people=None):
        """The plate's finishing for frame i (frames in order). bg uint8 RGB -> uint8 RGB. people: the people's
        alpha [H, W] that will go on top (or None), to keep the haze away from around them."""
        from . import camera
        self.i = i
        self.people = None if people is None else people.astype(np.float32)
        bg, _ = camera.edge_guard(bg, self.edges)  # no empty or dark side edge, whatever the video model kept
        b = bg.astype(np.float32) / 255
        if self.green:
            # excess green over the brightness: a dark olive bush has a low HSV saturation (it went through the
            # old saturation gate) but a clear excess green
            exg = (2 * b[..., 1] - b[..., 0] - b[..., 2]) / (b.sum(axis=2) + 0.06)
            g = smoothstep(0.03, 0.09, exg) * smoothstep(0.02, 0.06, b[..., 1])
            ash = lum(b)[..., None] * np.array([0.75, 0.7, 0.68], np.float32)
            b = b * (1 - g[..., None]) + ash * g[..., None]
        e0 = blur(emission(b), 3 * self.scale)
        if "lava" in self.opts:
            b, e = self.lava(b, i)
        else:
            e = emission(b)
        self.stone_a = np.zeros((self.h, self.w), np.float32)
        if self.stones:
            b = self.put_stones(b, i, e0)
            e = emission(b)
        if e.mean() > 0.002:
            b = self.ground_light(b, e)
            if "sky" in self.opts:
                b = self.sky(b, e)
            b = self.haze(b)
            if "heat" in self.opts:
                b = self.shimmer(b, e, i)
                self._prev = self._embers_step(e, i)
                b = b + self._draw_embers(self._prev, False)
        else:
            self.light = np.zeros((self.h, self.w), np.float32)
            self._prev = None
        return (np.clip(b, 0, 1) * 255 + 0.5).astype(np.uint8)

    def final(self, comp, i, people=None, grain=True):
        """Over the whole comp, people and place together: bloom, the grade, embers in front, grain, vignette.
        people: their alpha, kept mostly out of the bloom (a bright place blooming over them washed them out).
        grain=False when the video is enlarged after: the grain goes on once at the final size (add_grain), or the
        enlarger smooths it off the place while the people, put back sharp, keep it."""
        f = comp.astype(np.float32) / 255
        if "grade" in self.opts:
            s = self.scale
            hi = np.clip(f - 0.6, 0, 1)
            # warm bloom and a warm curve only where the light is fire; a cold place (snow, a night street) keeps its
            # own colours
            hot = "lava" in self.opts or "heat" in self.opts
            y = np.arange(self.h, dtype=np.float32)[:, None, None] / self.h
            top = 1 - smoothstep(0.26 * self.r, 0.4 * self.r, y)  # over the horizon: a far crater, not the ground
            bloom = (blur(hi, 8 * s) * 0.18 + blur(hi * (1 - top), 30 * s) * 0.15) * \
                np.array([1.0, 0.7, 0.45] if hot else [1.0, 1.0, 1.0], np.float32)
            # (and only with a far crater drawn: over a thin strip of far land the column rose from lava spots on
            # the ground as pale streaks into the sky)
            if hot and self.crater and float((hi * top).max()) > 0.02:
                # a crater's light goes up into its smoke as a column lit from below; a round bloom around it read
                # as a sun. Narrow and tall, raised above the source, and broken up by the smoke's own shapes
                src = (hi * top).max(axis=2)
                col = cv2.GaussianBlur(src, (0, 0), sigmaX=5 * s, sigmaY=24 * s)
                lift = int(18 * s)
                col = np.concatenate([col[lift:], np.zeros((lift, self.w), np.float32)], 0) * 0.6 + col * 0.4
                L0 = lum(np.clip(f, 0, 1))
                smoke = np.clip(0.55 + 2.5 * (L0 - blur(L0, 6 * s)) + 0.8 * L0, 0.2, 1.4)
                plume = (col / max(1e-3, float(col.max())) * smoke * top[..., 0])[..., None]
                bloom = bloom + plume * np.array([0.30, 0.11, 0.025], np.float32) * min(1.0, float(src.max()) * 4)
            if people is not None:
                bloom = bloom * (1 - 0.75 * people.astype(np.float32))[..., None]
            f = f + bloom
            # one curve: a gentle filmic S, warm highlights, shadows a touch warm and never crushed flat
            x = np.clip(f, 0, 1.5)
            x = x / (1 + 0.35 * x) * 1.35
            x = x * (1 - 0.18) + smoothstep(0, 1, np.clip(x, 0, 1)) * 0.18
            l = lum(np.clip(x, 0, 1))[..., None]
            if hot:
                x = x * (1 + (np.array([1.04, 0.99, 0.9], np.float32) - 1) * l) + \
                    np.array([0.012, 0.006, 0.0], np.float32) * (1 - l)
            f = x
        if "heat" in self.opts and self._prev is not None and len(self.embers):
            f = f + self._draw_embers(self._prev, True)
        if "grade" in self.opts:
            if grain:
                f = _grain(f, i, 1.0)
            yy, xx = (self.grid[..., 1] / self.h - 0.5), (self.grid[..., 0] / self.w - 0.5)
            r = np.sqrt((xx * 1.2) ** 2 + yy ** 2) / 0.72
            f = f * (1 - 0.22 * np.clip(r, 0, 1.2) ** 2.4)[..., None]
        return (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8)


def _edge_mix(L, out, kernel):
    """Each pixel as a mix of its brightest and darkest neighbour (within `kernel`), by where its own brightness `L`
    lies between theirs, in their finished colours `out` (float RGB). Where there is no edge (they differ by under
    0.06) the pixel stays as it is."""
    q = np.round(np.clip(L, 0, 1) * 255).astype(np.float32)
    lo_l = cv2.erode(q, kernel)
    hi_l = cv2.dilate(q, kernel)
    o = np.clip(out, 0, 3.99).astype(np.float32)
    # a key that sorts by brightness first, so the max/min filter picks that pixel's finished colour with it
    hi = np.stack([cv2.dilate(q * 8 + o[..., c], kernel) - hi_l * 8 for c in range(3)], -1)
    lo = np.stack([cv2.erode(q * 8 + o[..., c], kernel) - lo_l * 8 for c in range(3)], -1)
    a = np.clip((q - lo_l) / np.maximum(hi_l - lo_l, 1.0), 0, 1)[..., None]
    mix = a * hi + (1 - a) * lo
    edge = smoothstep(0.06 * 255, 0.12 * 255, hi_l - lo_l)[..., None]
    return out * (1 - edge) + mix * edge


def _grain(f, i, scale):
    """Film grain, stronger in the shadows. f float RGB 0..1; scale: the picture's size over the working size."""
    h, w = f.shape[:2]
    rng = np.random.default_rng(1000 + i)
    g = blur(rng.standard_normal((h, w)).astype(np.float32), 0.65 * scale)
    g *= 0.447 / max(1e-3, float(g.std()))  # the same strength as at the working size (std 0.447 there)
    return f + (g * 0.022 * (0.4 + 0.6 * (1 - np.clip(lum(np.clip(f, 0, 1)), 0, 1))))[..., None]


def add_grain(frame, i, scale=2.0):
    """The final grade's grain on a finished (enlarged) uint8 frame, over people and place alike."""
    f = _grain(frame.astype(np.float32) / 255, i, scale)
    return (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8)


def foot_points(kps, people=None, threshold=0.35):
    """Foot contact points of everyone on a frame from DWPose's whole-body keypoints [n, 133, 3]: the lowest of each
    foot's heel and toes (or the ankle lowered by a quarter of the shin), with the person's height for scale.
    people ([H, W] 0/1, optional): a foot with a person right under it (a child carried) is not on the ground."""
    out = []
    if people is not None:
        ph, pw = people.shape
    for k in kps:
        body = k[:17]
        ok = body[:, 2] >= threshold
        if ok.sum() < 4:
            continue
        ys = body[ok, 1]
        tall = float(ys.max() - ys.min()) * 1.15
        for ankle, knee, foot in ((15, 13, (17, 18, 19)), (16, 14, (20, 21, 22))):
            f = [k[j] for j in foot if k[j, 2] >= threshold]
            if f:
                f = max(f, key=lambda p: p[1])
                x, y = float(f[0]), float(f[1])
            elif k[ankle, 2] >= threshold:
                shin = abs(k[ankle, 1] - k[knee, 1]) if k[knee, 2] >= threshold else tall * 0.25
                x, y = float(k[ankle, 0]), float(k[ankle, 1] + 0.25 * shin)
            else:
                continue
            if people is not None:
                x0, x1 = int(max(0, x - 0.03 * tall)), int(min(pw, x + 0.03 * tall + 1))
                y0, y1 = int(min(ph, y + 0.06 * tall)), int(min(ph, y + 0.2 * tall))
                if y1 > y0 and x1 > x0 and people[y0:y1, x0:x1].mean() > 0.15:
                    continue
            out.append((x, y, tall))
    return out

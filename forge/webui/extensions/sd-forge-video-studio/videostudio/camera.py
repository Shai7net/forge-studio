"""A camera track from the video itself, for carrying a drawn picture of the place along with the camera.

Between each pair of frames the background's motion is one homography: corners are followed with Lucas-Kanade and
the homography is fitted with RANSAC, so people who move on their own fall out as outliers (the ground is a plane,
which a homography maps exactly). Chained, the homographies carry a picture made for one frame onto any other frame
of the same stretch. numpy and OpenCV only: it runs in Forge and in the engine.
"""

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover - both Forge and the engine have OpenCV
    cv2 = None


def _gray(frame, scale):
    g = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    return cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale != 1 else g


def track(frames, people=None, report=None):
    """[T, 3, 3]: H[t] maps pixel coordinates of frame t to frame t - 1 (H[0] = identity). `people` (optional,
    [T, H, W] 0/1) keeps corners off the people; RANSAC drops what still moves on its own."""
    h, w = frames.shape[1:3]
    scale = min(1.0, 640.0 / max(h, w))
    out = np.repeat(np.eye(3, dtype=np.float64)[None], len(frames), axis=0)
    prev = _gray(frames[0], scale)
    for t in range(1, len(frames)):
        cur = _gray(frames[t], scale)
        mask = None
        if people is not None:
            mask = (cv2.resize(people[t - 1].astype(np.uint8), (prev.shape[1], prev.shape[0])) == 0).astype(np.uint8) * 255
        pts = cv2.goodFeaturesToTrack(prev, maxCorners=1200, qualityLevel=0.005, minDistance=7, mask=mask, blockSize=7)
        if pts is not None and len(pts) >= 12:
            nxt, st, _ = cv2.calcOpticalFlowPyrLK(prev, cur, pts, None, winSize=(21, 21), maxLevel=4)
            back, st2, _ = cv2.calcOpticalFlowPyrLK(cur, prev, nxt, None, winSize=(21, 21), maxLevel=4)
            good = (st[:, 0] == 1) & (st2[:, 0] == 1) & (np.linalg.norm(back - pts, axis=2)[:, 0] < 1.0)
            if good.sum() >= 12:
                H, inl = cv2.findHomography(nxt[good] / scale, pts[good] / scale, cv2.RANSAC, 2.5)
                if H is not None and np.isfinite(H).all() and abs(np.linalg.det(H[:2, :2])) > 0.2:
                    out[t] = H / H[2, 2]
        prev = cur
        if report and t % 16 == 0:
            report(t / len(frames))
    return out


def find_cuts(frames):
    """Frames where a new shot starts (frame t - 1 and t come from different shots: an edited video). A cut changes
    most of the picture at once: the thumbnails' difference jumps far above the frames around it (14-18 at a cut,
    at most 5 for a fast camera on the clip it was tuned on) and their colours stop matching."""
    if len(frames) < 3:
        return []
    thumbs, hists = [], []
    for f in frames:
        thumbs.append(cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2LAB), (32, 48), interpolation=cv2.INTER_AREA)
                      .astype(np.float32))
        h = cv2.calcHist([cv2.resize(f, (64, 96), interpolation=cv2.INTER_AREA)], [0, 1, 2], None, [8, 8, 8],
                         [0, 256] * 3)
        hists.append(cv2.normalize(h, h).flatten())
    d = np.array([0.0] + [float(np.abs(thumbs[t] - thumbs[t - 1]).mean()) for t in range(1, len(frames))])
    cuts = []
    for t in range(1, len(frames)):
        around = np.r_[d[max(1, t - 6):t], d[t + 1:t + 7]]
        base = float(np.median(around)) if len(around) else 0.0
        if d[t] > max(10.0, 3.5 * base + 4.0) and cv2.compareHist(hists[t], hists[t - 1], cv2.HISTCMP_CORREL) < 0.85:
            cuts.append(t)
    return cuts


def between(H, a, b):
    """The homography taking pixel coordinates of frame b to frame a (a picture made for frame a, sampled with it,
    lands on frame b)."""
    M = np.eye(3)
    if b > a:
        for t in range(b, a, -1):  # b -> b-1 -> ... -> a
            M = H[t] @ M
    elif b < a:
        for t in range(b + 1, a + 1):  # b -> b+1 -> ... -> a
            M = np.linalg.inv(H[t]) @ M
    return M / M[2, 2]


def carry(picture, M, size=None):
    """The picture (made for frame a) seen from frame b, given M = between(H, a, b). Returns (image, valid [H, W]
    float: 1 where the picture had something to show, 0 where the camera now looks past its edges)."""
    h, w = picture.shape[:2] if size is None else size
    # past the picture's edge its last column repeated: Klein's repair redraws those streaks as new ground (a mirror
    # there it kept as real, and the video model drew a symmetric strip of lava down the side). A dark edge column
    # repeated is what edge_guard takes off the keyframes and the finished plate.
    image = cv2.warpPerspective(picture, M, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                borderMode=cv2.BORDER_REPLICATE)
    inside = cv2.warpPerspective(np.ones(picture.shape[:2], np.uint8) * 255, M, (w, h),
                                 flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP, borderValue=0)
    valid = cv2.GaussianBlur((inside > 0).astype(np.float32), (0, 0), 6) * (inside > 0)
    return image, valid


def plate(keys, bounds, H, size):
    """The prepared plate: for every frame between two keyframes, both keyframes carried there along the camera
    track and blended by time (where only one of them can see a place, that one), uint8 [bounds[-1] + 1, H, W, 3]."""
    h, w = size
    out = np.zeros((bounds[-1] + 1, h, w, 3), np.uint8)
    for j in range(len(bounds) - 1):
        a, b = bounds[j], bounds[j + 1]
        ka, kb = keys[j].astype(np.float32), keys[j + 1].astype(np.float32)
        for t in range(a, b + 1):
            ia, va = carry(ka, between(H, a, t), (h, w))
            ib, vb = carry(kb, between(H, b, t), (h, w))
            s = (t - a) / max(1, b - a)
            s = s * s * (3 - 2 * s)
            wa, wb = (1 - s) * va + 1e-3, s * vb + 1e-3
            mix = (ia * wa[..., None] + ib * wb[..., None]) / (wa + wb)[..., None]
            out[t] = np.clip(mix + 0.5, 0, 255).astype(np.uint8)
    return out


def band(valid, width):
    """A soft weight from a validity mask: 1 well inside what is seen, falling to 0 over a wide band at its edge.
    Two pictures of the same place never match exactly, and a narrow seam shows as a straight line (an old frame's
    edge) that the video model then keeps."""
    seen = (valid > 0.99).astype(np.uint8)
    w = max(2, int(width))
    keep = cv2.erode(seen, np.ones((2 * w + 1, 2 * w + 1), np.uint8))
    return cv2.GaussianBlur(keep.astype(np.float32), (0, 0), w * 0.8)


def next_key(previous, first, M, M0):
    """The next keyframe before its repair: what the camera already saw, carried along the track - from the first
    keyframe (M0) where it can see there, else from the previous one (M) - and its validity. Same-sized RGB uint8
    pictures in keyframe pixels; returns (carried uint8, valid float)."""
    width = previous.shape[1] / 24
    carried, valid = carry(previous, M)
    carried = carried.astype(np.float32)
    if first is not None and M0 is not None:
        base, v0 = carry(first, M0)
        # the first keyframe's soft band toward its edge, but all of it where the previous keyframe never saw (there
        # `carried` holds that keyframe's last row repeated): blended half and half there, the camera tilting back up
        # brought pale vertical streaks into the sky that every later keyframe and the video kept
        w0 = np.maximum(band(v0, width), v0 * (1 - band(valid, width)))[..., None]
        carried = base.astype(np.float32) * w0 + carried * (1 - w0)
        valid = np.maximum(valid, v0)
    return np.clip(carried + 0.5, 0, 255).astype(np.uint8), valid


def extend_up(carried, valid):
    """What lies above the top of the seen picture (the camera tilted up into sky, haze or smoke), continued from
    its top rows: each column's colour just below its top edge carried upwards, softened. Klein's repair drew a
    second ridge and horizon there, stacked over the first. Returns (picture float, weight [H, W] 0..1)."""
    seen = valid > 0.99
    h, w = seen.shape
    has = seen.any(axis=0)
    if not has.any():
        return None, None
    top = np.where(has, seen.argmax(axis=0), h)
    # only a strip over the top of the picture: a column the camera has not seen down to its lower half is a pan
    # to the side, which Klein repairs (carried down it painted a stripe the height of the picture)
    has &= top < 0.35 * h
    # and not a side strip: a slanted side edge (the camera turned a little) leaves the top rows of the columns
    # next to it unseen too, and those columns were taken for a tilt up - the smoke continued from them, spread
    # over the whole strip, stood down the side as a grey pillar. A side edge is steep (the top line drops more
    # than a pixel per column there), a tilt's top line is near level even when the camera rolls a little, so the
    # columns from the side to the last steep one within a fifth of the width are a side strip, not a top.
    # (Counting a row with nothing seen as a side strip excluded every column on a real tilt up, and Klein's
    # repair drew a second volcano over the first.)
    tp = np.where(has, top, h).astype(np.float32)
    k = max(2, w // 60)
    xs = np.arange(w)
    steep = np.abs(tp[np.minimum(xs + k, w - 1)] - tp[np.maximum(xs - k, 0)]) > 1.0 * 2 * k
    lim = int(0.2 * w)
    left, right = np.nonzero(steep[:lim])[0], np.nonzero(steep[w - lim:])[0]
    if left.size:
        has[:left.max() + 1] = False
    if right.size:
        has[w - lim + right.min():] = False
    if not has.any():
        return None, None
    cols = np.nonzero(has)[0]
    # a column past the side the camera never saw (it tilted up and panned at once) gets its neighbours' top line:
    # cut off there, Klein's repair stood above it as a box with a hard corner
    top = np.interp(np.arange(w), cols, top[cols].astype(np.float32))
    above = np.arange(h)[:, None] < top[None, :]
    if above.mean() < 0.002:
        return None, None
    pick = np.clip(top[cols].astype(int) + max(2, h // 40), 0, h - 1)
    band = max(2, h // 30)
    # only over a smooth top (sky, smoke, haze): over treetops or buildings a flat smoky band read as a grey stripe
    # across the top of the picture, and Klein's repair (laid back over the picture by align_repair) continues them
    grey = cv2.cvtColor(np.clip(carried, 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
    detail = np.abs(cv2.Laplacian(cv2.GaussianBlur(grey, (0, 0), 1.0), cv2.CV_32F))
    rows = int(np.median(pick))
    top_detail = float(detail[rows:rows + 3 * band][:, cols].mean())
    if top_detail > 0.8 * float(np.median(detail[seen])) + 0.5:
        return None, None
    vals = np.stack([carried[pick[k]:pick[k] + band, c].mean(axis=0) for k, c in enumerate(cols)]).astype(np.float32)
    row = np.stack([np.interp(np.arange(w), cols, vals[:, ch]) for ch in range(3)], -1).astype(np.float32)
    row = cv2.GaussianBlur(row[None], (0, 0), max(2.0, w / 12))[0]
    ext = np.broadcast_to(row[None], (h, w, 3)).copy()
    # higher up, one even colour a little darker (smoke or sky thickening), not each column's own streak
    rise = np.clip((top[None, :] - np.arange(h)[:, None]) / (0.2 * h), 0, 1)[..., None]
    ext = ext * (1 - rise) + (row.mean(axis=0) * 0.85)[None, None] * rise
    rng = np.random.default_rng(5)
    smoke = sum(cv2.resize(rng.standard_normal((max(2, h // c), max(2, w // c))).astype(np.float32), (w, h),
                           interpolation=cv2.INTER_CUBIC) * a for c, a in ((96, 0.6), (40, 0.3), (16, 0.12)))
    ext = ext * (1 + 0.12 * smoke[..., None])
    # a wide soft edge that reaches a little into the seen picture: a hard one is a straight line Wan keeps
    weight = cv2.GaussianBlur(above.astype(np.float32), (0, 0), max(2.0, h / 30))
    return ext, np.clip(weight * 1.6, 0, 1)


def soften_new(carried, valid):
    """The picture Klein repairs: past the seen picture's edge the repeated last column (straight streaks) blurred
    into a soft wash, with no hard line where the streaks begin. From the streaks and that line Klein drew a post or
    a pole standing at the side of the picture, and the video model kept it. Only what Klein gets: merge_repair
    still takes the seen picture from `carried`."""
    seen = (valid > 0.99).astype(np.float32)
    if seen.mean() > 0.995:
        return carried
    w = carried.shape[1]
    weight = np.clip(cv2.GaussianBlur(1 - seen, (0, 0), w / 16) * 2.0, 0, 1)[..., None]
    # streaks run along x past a side and along y past the top or bottom: a wide even blur takes off both
    soft = cv2.GaussianBlur(carried.astype(np.float32), (0, 0), w / 12)
    return np.clip(carried * (1 - weight) + soft * weight + 0.5, 0, 255).astype(np.uint8)


def align_repair(carried, valid, repaired):
    """Klein's repair laid back over the carried picture: Klein often redraws the whole picture moved and scaled a
    little (measured: 7% down and 2% larger when the camera tilted up), and the soft band where the two are blended
    then showed a second, fainter volcano beside the first. A similarity transform from ORB matches inside what the
    camera saw; the repair unchanged if the match is weak or the transform implausible."""
    seen = cv2.erode((valid > 0.99).astype(np.uint8), np.ones((15, 15), np.uint8))
    if seen.mean() < 0.2:
        return repaired
    g1 = cv2.cvtColor(carried, cv2.COLOR_RGB2GRAY)
    g2 = cv2.cvtColor(repaired, cv2.COLOR_RGB2GRAY)
    orb = cv2.ORB_create(3000)
    k1, d1 = orb.detectAndCompute(g1, seen * 255)
    k2, d2 = orb.detectAndCompute(g2, None)
    if d1 is None or d2 is None or len(k1) < 50 or len(k2) < 50:
        return repaired
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
    if len(matches) < 40:
        return repaired
    p1 = np.float32([k1[m.queryIdx].pt for m in matches])
    p2 = np.float32([k2[m.trainIdx].pt for m in matches])
    A, inl = cv2.estimateAffinePartial2D(p2, p1, method=cv2.RANSAC, ransacReprojThreshold=4)
    if A is None or inl.sum() < 40 or inl.mean() < 0.25:
        return repaired
    scale = float(np.hypot(A[0, 0], A[1, 0]))
    angle = abs(float(np.degrees(np.arctan2(A[1, 0], A[0, 0]))))
    h, w = carried.shape[:2]
    if not (0.85 < scale < 1.18) or angle > 5 or abs(A[0, 2]) > 0.3 * w or abs(A[1, 2]) > 0.3 * h:
        return repaired
    if abs(scale - 1) < 0.004 and abs(A[0, 2]) < 1.5 and abs(A[1, 2]) < 1.5:
        return repaired
    moved = cv2.warpAffine(repaired, A, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    # past the moved repair's own edge it has nothing (repeated, it streaked the bottom): the repair as Klein drew
    # it stands there, joined softly
    cover = cv2.warpAffine(np.ones((h, w), np.float32), A, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
    cover = cv2.GaussianBlur(cv2.erode(cover, np.ones((9, 9), np.uint8)), (0, 0), w / 60)[..., None]
    return np.clip(moved * cover + repaired * (1 - cover) + 0.5, 0, 255).astype(np.uint8)


def _band_without_objects(src, gap, moved, w, tol=20.0):
    """For mirror_sides, one side (seen picture's edge at the left): the band moved over the strip (`moved`, the
    picture just inside the edge copied outwards) with any thing of its own taken out. A moved band is a copy, fine
    where the picture repeats along the row (gravel, smoke) and a twin where it holds a thing of its own: a cairn on
    the skyline stood beside itself, and the video model kept the pair for seconds. Such a thing is a large blob
    (bigger than a stone) far from its row's median over the seen picture beside the edge (a cairn is dark stone in
    a row of light smoke); there the row's own colour goes, with only the band's fine texture. Klein's repair is no
    way out: it draws the place from another height and had its own cairn at the edge. Per-row means of the band
    against the next one missed it (a dark smoke plume beside the cairn), and a band further in landed on smoke
    beside rows of ground (a pale block)."""
    h = src.shape[0]
    x = np.arange(w)[None, :]
    g = gap[:, None].astype(np.int64)
    win = max(5, (h // 60) | 1)
    # each row's median beside the edge, [gap, 5 gap), smoothed down the rows
    span = np.clip(g + np.minimum(x, 4 * g), 0, w - 1)
    beside = np.take_along_axis(src, np.broadcast_to(span[..., None], (h, w, 3)), axis=1)
    med = np.stack([np.nanmedian(np.where(x < 4 * g, beside[..., c], np.nan), axis=1) for c in range(3)], -1)
    med = np.nan_to_num(med, nan=float(np.nanmean(src)))
    med = cv2.blur(med[:, None].astype(np.float32), (1, win))[:, 0]
    lum = np.array([0.299, 0.587, 0.114], np.float32)
    dev = np.abs(moved - med[:, None]) @ lum
    # only in rows of smooth smoke or sky beside the edge (and one window of rows under them, a cairn's base; more,
    # and the row's haze went into ground rows beside the dark stones under the cairn: a dark band), where a thing
    # stands out as a silhouette: in rows of rough ground a dark patch is ground, and washing it out left the strip
    # a pale flat column, a pillar again
    L = src @ lum
    tex = np.abs(L - cv2.GaussianBlur(L, (0, 0), 2.0))
    tb = np.take_along_axis(tex, span, axis=1)
    rt = np.nan_to_num(np.nanmedian(np.where(x < 4 * g, tb, np.nan), axis=1), nan=99.0)
    rt = cv2.blur(rt[:, None].astype(np.float32), (1, win))[:, 0]
    used = gap > 0
    ref = float(np.median(rt[used])) if used.any() else float(np.median(rt))
    smooth = (rt < max(2.0, 0.5 * ref)).astype(np.uint8)
    smooth = cv2.dilate(smooth[:, None], np.ones((win, 1), np.uint8))[:, 0] > 0
    ob = ((dev > tol) & (x < g) & smooth[:, None]).astype(np.uint8)
    ob = cv2.morphologyEx(ob, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    ob = cv2.morphologyEx(ob, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(ob)
    big = np.isin(lab, [i for i in range(1, n) if st[i, 4] > (w / 40) ** 2]).astype(np.uint8)
    if not big.any():
        return moved
    m = cv2.GaussianBlur(cv2.dilate(big, np.ones((11, 11), np.uint8)).astype(np.float32), (0, 0), 3)
    # none of it right at the seen edge: there the thing goes on a little (its mirror) and fades into the row's
    # colour further out; cut at the edge, the seen picture stood beside the row's colour as a straight line
    m = (m * np.clip((g - x) / max(4.0, w / 25), 0, 1))[..., None]
    # the fine texture from the band after it (its own carried the thing's outline, a ghost of the twin)
    ys = np.arange(h)[:, None]
    nxt = src[ys, np.clip(x + 2 * g, 0, w - 1)]
    fine = nxt - cv2.GaussianBlur(nxt, (0, 0), 3)
    return moved * (1 - m) + (med[:, None] + 0.6 * fine) * m


def mirror_sides(carried, valid, repaired, limit=0.2, tol=14.0):
    """A narrow unseen strip at a side (under `limit` of the width, a fifth) where Klein's repair does not continue the seen
    picture: the seen picture next to it, shifted over the strip, instead. Klein sometimes redraws the whole place from another
    height (a volcano twice the size, smoke where the carried picture has ground), and its strip at the side then
    stood beside the carried ground as a grey pillar the video model kept for seconds. Measured per row: the repair
    against the carried picture in a band just inside the seen edge (LAB, blurred), where both should agree."""
    seen = valid > 0.99
    h, w = seen.shape
    out = repaired.astype(np.float32)
    cl = cv2.GaussianBlur(cv2.cvtColor(carried, cv2.COLOR_RGB2LAB).astype(np.float32), (0, 0), 3)
    rl = cv2.GaussianBlur(cv2.cvtColor(np.clip(repaired, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB)
                          .astype(np.float32), (0, 0), 3)
    bw = max(4, w // 30)
    ys = np.arange(h)
    any_ = seen.any(axis=1)
    for side in (0, 1):
        s = seen if side == 0 else seen[:, ::-1]
        gap = np.where(any_, s.argmax(axis=1), 0)  # unseen columns before the first seen one
        rows = (gap > 0) & (gap < limit * w)
        if not rows.any():
            continue
        c = cl if side == 0 else cl[:, ::-1]
        r = rl if side == 0 else rl[:, ::-1]
        xs = np.clip(gap[:, None] + 2 + np.arange(bw)[None, :], 0, w - 1)
        diff = np.abs(c[ys[:, None], xs] - r[ys[:, None], xs]).mean(axis=(1, 2))
        # and the repair's strip itself against the seen picture across the edge: where align_repair's moved
        # repair runs out at the side, Klein's unmoved one stands there, and that was the pillar (the band inside
        # the edge agreed)
        xo = np.clip(gap[:, None] - 3 - np.arange(bw)[None, :], 0, w - 1)
        jump = np.abs(r[ys[:, None], xo].mean(axis=1) - c[ys[:, None], xs].mean(axis=1)).sum(axis=1)
        run = max(3, (h // 40) | 1)
        diff = cv2.blur(diff[:, None].astype(np.float32), (1, run))[:, 0]
        jump = cv2.blur(jump[:, None].astype(np.float32), (1, run))[:, 0]
        bad = rows & ((diff > tol) | (jump > 1.5 * tol))
        # not where something glows next to the edge: a lava crack mirrored at the edge became a symmetric
        # pattern (a Rorschach blot) the video model kept; Klein's repair continues glowing ground well enough
        src0 = (carried if side == 0 else carried[:, ::-1]).astype(np.float32) / 255
        mx, mn = src0.max(axis=2), src0.min(axis=2)
        glow = ((mx > 0.55) & ((mx - mn) / (mx + 1e-3) > 0.45)).astype(np.float32)
        xg = np.clip(gap[:, None] + np.arange(3 * bw)[None, :], 0, w - 1)
        lit = cv2.blur(glow[ys[:, None], xg].mean(axis=1)[:, None], (1, run))[:, 0]
        bad &= lit < 0.01
        if not bad.any():
            continue
        wgt = np.clip(cv2.GaussianBlur(bad.astype(np.float32)[:, None], (1, 0), h / 80)[:, 0] * 1.5, 0, 1)
        wgt = wgt * rows
        src = carried.astype(np.float32) if side == 0 else carried[:, ::-1].astype(np.float32)
        x = np.arange(w)[None, :]
        # the band next to the edge shifted over the strip, mirrored only in the last few pixels at the edge: a
        # wide mirror showed its fold as a light line and made stones on either side of it a symmetric pile
        refl = src[ys[:, None], np.clip(2 * gap[:, None] - 1 - x, 0, w - 1)]
        moved = src[ys[:, None], np.clip(x + gap[:, None], 0, w - 1)]
        f = np.clip((gap[:, None] - x) / max(4.0, w / 60), 0, 1)[..., None]
        mir = _band_without_objects(src, gap, refl * (1 - f) + moved * f, w)
        inside = (x < gap[:, None]).astype(np.float32)
        # and just inside the edge too, where merge_repair blends the repair into the seen picture: the repair's
        # pale strip bled through there as a light vertical line
        seam = ((x >= gap[:, None]) & (x < gap[:, None] + w / 10)).astype(np.float32)
        a = (wgt[:, None] * inside)[..., None]
        b = (wgt[:, None] * seam)[..., None]
        o = out if side == 0 else out[:, ::-1]
        o[:] = o * (1 - a - b) + mir * a + src * b
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def merge_repair(carried, valid, repaired, extend=True):
    """The repaired picture only where the camera sees something new (Klein moves what it redraws, and re-encoding
    the whole picture every keyframe drifted it blue and soft), its colours matched to the carried picture's. Above
    the seen picture's top edge the carried picture is continued upwards instead (extend_up), unless `extend` is
    False (someone stands up there: the ground must go on under them)."""
    seen = valid > 0.99
    if seen.mean() < 0.02:
        return repaired
    repaired = align_repair(carried, valid, repaired)
    a = cv2.cvtColor(repaired, cv2.COLOR_RGB2LAB).astype(np.float32)
    c = cv2.cvtColor(carried, cv2.COLOR_RGB2LAB).astype(np.float32)
    ma, sa = a[seen].mean(axis=0), a[seen].std(axis=0) + 1e-3
    mc, sc = c[seen].mean(axis=0), c[seen].std(axis=0) + 1e-3
    a = np.clip((a - ma) * np.clip(sc / sa, 0.7, 1.4) + mc, 0, 255).astype(np.uint8)
    rep = cv2.cvtColor(a, cv2.COLOR_LAB2RGB).astype(np.float32)
    rep = mirror_sides(carried, valid, rep).astype(np.float32)
    ext, up = extend_up(carried, valid) if extend else (None, None)
    if ext is not None:
        # Klein's repair redraws what it sees above the old top edge again (a second ridge, a second volcano), so
        # not even its detail is taken: soft smoke of its own
        # and not in the soft band below that edge either, where the seen picture fades into what replaces it: the
        # repair's own volcano, drawn higher up, showed through there as a faint second cone over the first
        n = int(3 * carried.shape[1] / 24)
        under = cv2.dilate((up > 0.02).astype(np.uint8), np.ones((2 * n + 1, 1), np.uint8)).astype(np.float32)
        under = np.maximum(up, cv2.GaussianBlur(under, (0, 0), max(2.0, n / 4)))
        rep = rep * (1 - under[..., None]) + ext * under[..., None]
    keep = band(valid, carried.shape[1] / 24)[..., None]
    return np.clip(carried * keep + rep * (1 - keep) + 0.5, 0, 255).astype(np.uint8)


def lift_edges(picture, reach=0.1, least=0.06):
    """A keyframe Klein drew from scratch darkens toward its sides (a vignette over a tenth of the width, measured
    55 -> 42 at the left edge). The camera then pans, the carry brings that darker edge into the picture, and the
    side strip filled beside it made it a dark vertical band the video kept. Each side's columns are lifted back to
    the light of the columns just inside, only where they fall off toward the edge. Measured row by row: each edge
    pixel against its own row just inside the edge, and the upper quarter of those ratios (a vignette darkens every
    row, its bright ones too; a dark tree trunk or rock standing at the edge darkens only its own rows: taken from
    the column means, a trunk over half the height counted as a vignette and the snow under it was lifted into a
    pale vertical strip). uint8 RGB in, uint8 RGB out."""
    h, w = picture.shape[:2]
    n = max(8, int(reach * w))
    if w < 4 * n:
        return picture
    f = picture.astype(np.float32)
    L = f @ np.array([0.299, 0.587, 0.114], np.float32)
    gain = np.ones(w, np.float32)
    for side in (0, 1):
        Ls = L if side == 0 else L[:, ::-1]
        ref = cv2.blur(Ls[:, n:2 * n].mean(axis=1)[:, None], (1, max(3, (h // 40) | 1)))[:, 0]
        rows = ref > 8
        if rows.sum() < h // 4:
            continue
        ratio = Ls[rows, :2 * n] / ref[rows, None]
        c = np.percentile(ratio, 75, axis=0).astype(np.float32)
        base = float(np.mean(c[n:2 * n]))
        prof = cv2.GaussianBlur(np.pad(c, (n, 0), mode="reflect")[None], (0, 0), n / 6)[0, n:2 * n]
        r = np.clip(prof / max(base, 1e-3), 0.5, 1.0)
        if 1 - r[0] < least:
            continue
        # and gradual: a vignette falls off evenly over the outer tenth; a thing standing at the edge over the whole
        # height (a tree trunk) is a step, most of its drop within a few columns
        k = max(2, n // 10)
        step = float(np.max(np.abs(c[:n] - c[k:n + k])))
        if step > 0.5 * (base - float(c[0])):
            continue
        g = np.ones(w, np.float32)
        g[:n] = 1 / r
        gain *= g if side == 0 else g[::-1]
    if np.allclose(gain, 1):
        return picture
    return np.clip(f * gain[None, :, None] + 0.5, 0, 255).astype(np.uint8)


def edge_guard(picture, state=None, rate=0.35):
    """No empty or dark side edge: each side's outer band (1/30 of the width) is compared, in runs of rows, with the
    band next to it. Where it is much darker and flat across (a dark border Klein drew, a dark column repeated past a
    picture's edge), it is replaced by the neighbour band's mirror, which joins it
    without a seam. picture: uint8 or float RGB [H, W, 3]. `state` (a dict kept between the frames of a video)
    smooths the decision over time so a fixed band does not flicker. Returns (picture, fraction of edge rows fixed)."""
    h, w = picture.shape[:2]
    bw = max(4, int(round(w / 30)))
    if w < 4 * bw:
        return picture, 0.0
    f = picture.astype(np.float32)
    L = f @ np.array([0.299, 0.587, 0.114], np.float32)
    scale = 255.0 if picture.dtype == np.uint8 else 1.0
    run = max(3, (h // 40) | 1)
    fixed = 0.0
    out = f.copy()
    for side in (0, 1):
        outer = L[:, :bw] if side == 0 else L[:, w - bw:]
        inner = L[:, bw:2 * bw] if side == 0 else L[:, w - 2 * bw:w - bw]
        mo = cv2.blur(outer.mean(axis=1)[:, None], (1, run))[:, 0]
        mi = cv2.blur(inner.mean(axis=1)[:, None], (1, run))[:, 0]
        so = cv2.blur(outer.std(axis=1)[:, None], (1, run))[:, 0]
        si = cv2.blur(inner.std(axis=1)[:, None], (1, run))[:, 0]
        # both: darker AND flat across (a column repeated, a painted border). Darker alone is also a dark rock beside
        # a lava crack, and mirroring that drew a symmetric strip of lava down the side
        dark = (mo < 0.85 * mi) & (mi > 0.04 * scale)
        flat = (so < 0.01 * scale) | ((so < 0.3 * si) & (si > 0.016 * scale))
        flag = (dark & flat).astype(np.float32)
        if state is not None:
            key = "L" if side == 0 else "R"
            prev = state.get(key)
            flag = flag if prev is None or len(prev) != h else prev * (1 - rate) + flag * rate
            state[key] = flag
        weight = np.clip(cv2.GaussianBlur(flag[:, None], (1, 0), run / 2)[:, 0] * 1.5, 0, 1)
        if weight.max() < 0.05:
            continue
        fixed = max(fixed, float((weight > 0.5).mean()))
        # the neighbour band mirrored onto the outer band: it meets the picture without a seam
        if side == 0:
            cols, mirror = slice(0, bw), f[:, bw:2 * bw][:, ::-1]
        else:
            cols, mirror = slice(w - bw, w), f[:, w - 2 * bw:w - bw][:, ::-1]
        a = weight[:, None, None]
        out[:, cols] = out[:, cols] * (1 - a) + mirror * a
    if fixed == 0.0:
        return picture, 0.0
    if picture.dtype == np.uint8:
        return np.clip(out + 0.5, 0, 255).astype(np.uint8), fixed
    return out.astype(picture.dtype), fixed

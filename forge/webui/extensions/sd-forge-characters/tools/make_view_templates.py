"""Writes the built-in single-view pose templates: templates/views/<name>.png and templates/views.json.

Each template is one OpenPose skeleton (body, hands, and the face for the head views) of one standing person, drawn in
the colours and shapes of Forge's OpenPose annotator (annotator/openpose/util.py), as the built-in pose sheet is. The
skeleton is a 3D one, turned and seen through a camera, so "from above" and "from below" are real perspective and a
point the camera cannot see (the far eye in profile, the face from behind) is left out, as OpenPose leaves it out.

    python tools/make_view_templates.py          (from the extension's folder; numpy, opencv and Pillow)
"""

import json
import math
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "templates", "views")

# ---------------------------------------------------------------------- the person (metres; y up, z toward the camera
# when the person faces it, x to the camera's right: the person's left side has x > 0)

HEAD = np.array([0.0, 1.595, 0.01])  # the middle of the head, for what faces the camera
HEAD_AXES = np.array([0.075, 0.11, 0.10])
TOP = np.array([0.0, 1.735, 0.0])     # the top of the head (framing only)


def body_points():
    """COCO-18 in OpenPose's order: nose, neck, R shoulder/elbow/wrist, L shoulder/elbow/wrist, R hip/knee/ankle,
    L hip/knee/ankle, R eye, L eye, R ear, L ear. Arms hang a little away from the body (an A pose)."""
    r = [
        (0.0, 1.582, 0.118),       # nose
        (0.0, 1.45, -0.01),        # neck
        (-0.185, 1.43, -0.01), (-0.33, 1.18, -0.02), (-0.468, 0.96, 0.0),
        (0.185, 1.43, -0.01), (0.33, 1.18, -0.02), (0.468, 0.96, 0.0),
        (-0.095, 0.93, 0.0), (-0.105, 0.50, 0.015), (-0.115, 0.08, -0.02),
        (0.095, 0.93, 0.0), (0.105, 0.50, 0.015), (0.115, 0.08, -0.02),
        (-0.032, 1.621, 0.085), (0.032, 1.621, 0.085),
        (-0.075, 1.60, 0.0), (0.075, 1.60, 0.0)]
    return np.array(r, float)


def face_points():
    """The 68 points of the usual face layout (jaw, brows, nose, eyes, lips) on the head."""
    pts = []
    for i in range(17):  # the jaw, from the right ear round the chin to the left ear
        t = math.pi * i / 16
        pts.append((-0.070 * math.cos(t), 1.610 - 0.110 * math.sin(t) ** 0.9, 0.005 + 0.08 * math.sin(t) ** 1.5))
    for side in (-1, 1):  # the right brow (17-21), then the left (22-26), each from its outer end inwards
        xs = np.linspace(0.058, 0.012, 5) if side < 0 else np.linspace(0.012, 0.058, 5)
        for k, x in enumerate(xs):
            t = k / 4 if side < 0 else 1 - k / 4  # 0 at the outer end
            pts.append((side * x, 1.643 + 0.007 * math.sin(math.pi * (k / 4)), 0.07 + 0.025 * t))
    pts += [(0, 1.628, 0.095), (0, 1.612, 0.103), (0, 1.597, 0.110), (0, 1.582, 0.118)]  # the bridge (27-30)
    pts += [(-0.018, 1.572, 0.095), (-0.009, 1.569, 0.103), (0, 1.567, 0.107), (0.009, 1.569, 0.103),
            (0.018, 1.572, 0.095)]  # under the nose (31-35)
    pts += [(-0.047, 1.621, 0.075), (-0.039, 1.626, 0.083), (-0.027, 1.626, 0.087), (-0.018, 1.620, 0.088),
            (-0.027, 1.616, 0.087), (-0.039, 1.616, 0.083)]  # the right eye (36-41)
    pts += [(0.018, 1.620, 0.088), (0.027, 1.626, 0.087), (0.039, 1.626, 0.083), (0.047, 1.621, 0.075),
            (0.039, 1.616, 0.083), (0.027, 1.616, 0.087)]  # the left eye (42-47)
    pts += [(-0.026, 1.543, 0.083), (-0.016, 1.549, 0.095), (-0.006, 1.552, 0.101), (0, 1.551, 0.102),
            (0.006, 1.552, 0.101), (0.016, 1.549, 0.095), (0.026, 1.543, 0.083), (0.016, 1.535, 0.094),
            (0.007, 1.531, 0.099), (0, 1.530, 0.100), (-0.007, 1.531, 0.099), (-0.016, 1.535, 0.094)]  # lips (48-59)
    pts += [(-0.021, 1.543, 0.088), (-0.007, 1.545, 0.099), (0, 1.545, 0.100), (0.007, 1.545, 0.099),
            (0.021, 1.543, 0.088), (0.007, 1.541, 0.099), (0, 1.541, 0.100), (-0.007, 1.541, 0.099)]  # inner (60-67)
    return np.array(pts, float)


def hand_points(elbow, wrist, side):
    """21 points (OpenPose's order: wrist, thumb, index, middle, ring, little finger, four each), the palm toward
    the thigh, the thumb to the front, the fingers a little bent."""
    d = wrist - elbow
    d /= np.linalg.norm(d)
    s = np.array([0.0, 0.0, 1.0])  # across the knuckles, the thumb's side to the front
    s -= d * d.dot(s)
    s /= np.linalg.norm(s)
    n = np.cross(d, s) * (-side)  # toward the body
    pts = [wrist]
    thumb = [wrist + d * 0.02 + s * 0.022, wrist + d * 0.045 + s * 0.042 + n * 0.008,
             wrist + d * 0.068 + s * 0.052 + n * 0.014, wrist + d * 0.088 + s * 0.058 + n * 0.02]
    pts += thumb
    for off, length in ((0.024, 1.0), (0.008, 1.08), (-0.008, 1.0), (-0.024, 0.82)):
        base = wrist + d * 0.09 + s * off
        p, out = base, [base]
        for seg, bend in ((0.038, 0.004), (0.026, 0.008), (0.022, 0.01)):
            p = p + d * seg * length + n * bend
            out.append(p)
        pts += out
    return np.array(pts, float)


def person(arms_down=False):
    """`arms_down`: the arms hanging by the sides (the angle views: with the arms held out, Klein drew the low angle
    as a second figure next to the skeleton's)."""
    body = body_points()
    if arms_down:
        body[3], body[4] = (-0.215, 1.17, -0.02), (-0.235, 0.90, 0.02)
        body[6], body[7] = (0.215, 1.17, -0.02), (0.235, 0.90, 0.02)
    hands = [hand_points(body[3], body[4], -1), hand_points(body[6], body[7], 1)]
    return body, hands, face_points()


# ---------------------------------------------------------------------- what the camera sees

def turn(points, degrees):
    """The person turned about the upright axis: positive turns the face toward the camera's right."""
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    out = np.array(points, float).copy()
    x, z = out[..., 0].copy(), out[..., 2].copy()
    out[..., 0] = x * c + z * s
    out[..., 2] = -x * s + z * c
    return out


class Camera:
    def __init__(self, target, distance, pitch):
        p = math.radians(pitch)
        self.target = np.array(target, float)
        self.pos = self.target + distance * np.array([0.0, math.sin(p), math.cos(p)])
        f = self.target - self.pos
        self.f = f / np.linalg.norm(f)
        r = np.cross(self.f, [0.0, 1.0, 0.0])
        self.r = r / np.linalg.norm(r)
        self.u = np.cross(self.r, self.f)

    def project(self, points):
        d = np.asarray(points, float) - self.pos
        z = d @ self.f
        return np.stack([(d @ self.r) / z, (d @ self.u) / z], -1)


def facing(points, head, cam, slack):
    """Which points face the camera: the head's surface normal against the way to the camera. `slack` lowers the
    bar per point (the midline of the face shows in profile, the ears from the front)."""
    normal = (points - head) / HEAD_AXES ** 2
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    to_cam = cam.pos - points
    to_cam /= np.linalg.norm(to_cam, axis=-1, keepdims=True)
    return (normal * to_cam).sum(-1) > 0.05 - slack


# ---------------------------------------------------------------------- drawing (Forge's OpenPose colours)

LIMBS = [[2, 3], [2, 6], [3, 4], [4, 5], [6, 7], [7, 8], [2, 9], [9, 10], [10, 11], [2, 12], [12, 13], [13, 14],
         [2, 1], [1, 15], [15, 17], [1, 16], [16, 18]]
COLORS = [[255, 0, 0], [255, 85, 0], [255, 170, 0], [255, 255, 0], [170, 255, 0], [85, 255, 0], [0, 255, 0],
          [0, 255, 85], [0, 255, 170], [0, 255, 255], [0, 170, 255], [0, 85, 255], [0, 0, 255], [85, 0, 255],
          [170, 0, 255], [255, 0, 255], [255, 0, 170], [255, 0, 85]]
HAND_EDGES = [[0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [0, 9], [9, 10], [10, 11], [11, 12],
              [0, 13], [13, 14], [14, 15], [15, 16], [0, 17], [17, 18], [18, 19], [19, 20]]


def hsv(h):
    import colorsys
    return [int(255 * c) for c in colorsys.hsv_to_rgb(h, 1.0, 1.0)]


def draw(view):
    w, h = view["width"], view["height"]
    body, hands, face = person(view.get("arms_down", False))
    yaw = view["yaw"]
    body, face = turn(body, yaw), turn(face, yaw)
    hands = [turn(x, yaw) for x in hands]
    head = turn(HEAD[None], yaw)[0]
    cam = Camera(view["target"], view["distance"], view["pitch"])

    # framing: these points fill the picture's height (or width), centred
    if view["framing"] == "head":
        frame = np.array([turn(TOP[None], yaw)[0], body[16], body[17], face[8], body[2], body[5],
                          turn(np.array([[0.0, 1.30, 0.0]]), yaw)[0]])
        fill = 0.92
    else:
        frame = np.concatenate([body, *hands, turn(TOP[None], yaw)])
        fill = 0.88
    pf = cam.project(frame)
    lo, hi = pf.min(0), pf.max(0)
    scale = min(fill * h / (hi[1] - lo[1]), 0.92 * w / (hi[0] - lo[0]))
    mid = (lo + hi) / 2
    if view["framing"] == "head":
        mid = np.array([cam.project(head[None])[0][0], mid[1]])

    def px(points):
        p = cam.project(points)
        return np.stack([w / 2 + (p[:, 0] - mid[0]) * scale, h / 2 - (p[:, 1] - mid[1]) * scale], -1)

    # pixels per metre at the body, for line widths that suit the figure's size
    per_m = np.linalg.norm(px(body[[1]]) - px((body[[8]] + body[[11]]) / 2)) / 0.52
    stick = int(np.clip(per_m * 0.012, 4, 14))
    canvas = np.zeros((h, w, 3), np.uint8)

    head_pts = body[[0, 14, 15, 16, 17]]
    slack = np.array([0.3, 0.0, 0.0, 0.4, 0.4])
    seen = np.ones(18, bool)
    seen[[0, 14, 15, 16, 17]] = facing(head_pts, head, cam, slack)
    b = px(body)
    for (i, j), color in zip(LIMBS, COLORS):
        i, j = i - 1, j - 1
        if not (seen[i] and seen[j]):
            continue
        (x1, y1), (x2, y2) = b[i], b[j]
        length = math.hypot(x1 - x2, y1 - y2)
        angle = math.degrees(math.atan2(y1 - y2, x1 - x2))
        poly = cv2.ellipse2Poly((int((x1 + x2) / 2), int((y1 + y2) / 2)), (int(length / 2), stick), int(angle), 0,
                                360, 1)
        cv2.fillConvexPoly(canvas, poly, [int(c * 0.6) for c in color])
    for k, color in enumerate(COLORS):
        if seen[k]:
            cv2.circle(canvas, (int(b[k][0]), int(b[k][1])), stick, color, thickness=-1)

    line = int(np.clip(per_m * 0.004, 2, 6))
    dot = line + 2
    for hand in hands:
        p = px(hand)
        for e, (i, j) in enumerate(HAND_EDGES):
            cv2.line(canvas, (int(p[i][0]), int(p[i][1])), (int(p[j][0]), int(p[j][1])), hsv(e / len(HAND_EDGES)),
                     thickness=line)
        for x, y in p:
            cv2.circle(canvas, (int(x), int(y)), dot, (0, 0, 255), thickness=-1)

    if view["framing"] == "head":
        middle = np.clip(1 - np.abs(face_points()[:, 0]) / 0.02, 0, 1)  # 1 on the face's midline
        slack = 0.3 * middle
        slack[:17] = 0.4         # the jaw is the face's outline: it shows until it turns well away
        slack[[17, 26]] = 0.2    # the brows' outer ends
        shown = facing(face, head, cam, slack)
        p = px(face)
        r = int(np.clip(per_m * 0.0022, 2, 6))
        for (x, y), ok in zip(p, shown):
            if ok:
                cv2.circle(canvas, (int(x), int(y)), r, (255, 255, 255), thickness=-1)
    return canvas


# ---------------------------------------------------------------------- the views

VIEWS = [
    {"name": "face", "label": "Face close-up", "framing": "head", "yaw": 0, "pitch": 0,
     "pose": "Head and shoulders close-up facing the camera, eyes level with it"},
    {"name": "face-3q", "label": "Face ¾", "framing": "head", "yaw": -40, "pitch": 0,
     "pose": "Head and shoulders close-up turned three-quarters to the left"},
    {"name": "face-profile", "label": "Face profile", "framing": "head", "yaw": -90, "pitch": 0,
     "pose": "Head and shoulders close-up in profile facing left"},
    {"name": "body-front", "label": "Body · front", "framing": "body", "yaw": 0, "pitch": 0,
     "pose": "Full body, front view, standing straight with the arms a little away from the body"},
    {"name": "body-side", "label": "Body · side", "framing": "body", "yaw": -90, "pitch": 0,
     "pose": "Full body, side view in profile facing left, standing straight"},
    {"name": "body-back", "label": "Body · back", "framing": "body", "yaw": 180, "pitch": 0,
     "pose": "Full body, back view seen from behind, standing straight"},
    {"name": "above", "label": "From above", "framing": "body", "yaw": -15, "pitch": 40, "arms_down": True,
     "pose": "Full body seen from a high camera above the character looking down at them: the head and shoulders "
             "large and near the camera at the top, the body getting smaller down to the feet on the floor, the "
             "character looking up at the camera, the arms by the sides"},
    {"name": "below", "label": "From below", "framing": "body", "yaw": 15, "pitch": -28, "arms_down": True,
     "pose": "Full body seen from a low camera near the floor looking up at the character, a heroic low angle: the "
             "shoes large at the bottom edge, the legs long, the head small at the top of the picture, the "
             "character looking down at the camera, the arms by the sides"},
]
SIZES = {"head": (1024, 1024), "body": (832, 1216)}
CAMERAS = {"head": ((0.0, 1.55, 0.0), 1.6), "body": ((0.0, 0.88, 0.0), 4.2), "above": ((0.0, 0.8, 0.0), 2.9),
           "below": ((0.0, 0.95, 0.0), 2.4)}


def main():
    from PIL import Image
    os.makedirs(OUT, exist_ok=True)
    listed = []
    for view in VIEWS:
        w, h = SIZES[view["framing"]]
        target, distance = CAMERAS.get(view["name"], CAMERAS[view["framing"]])
        spec = dict(view, width=w, height=h, target=target, distance=distance)
        file = f"{view['name']}.png"
        Image.fromarray(draw(spec)).save(os.path.join(OUT, file))
        listed.append({"name": view["name"], "label": view["label"], "file": f"views/{file}", "pose": view["pose"],
                       "framing": view["framing"], "width": w, "height": h})
        print("wrote", file, w, h)
    about = ("The built-in single-view pose templates (tools/make_view_templates.py): each one is drawn on its own, "
             "full size, as a view of the chosen sheet's character (Drawn views).")
    with open(os.path.join(HERE, "templates", "views.json"), "w", encoding="utf-8") as f:
        json.dump({"about": about, "views": listed}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

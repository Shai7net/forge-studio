"""What is under the paint on one frame of a video, for choosing what is replaced or removed:
`python find_object.py video.mp4 start_seconds width height marks.png out.png sam_folder` prints {"found": n, "auto": k}
(1-based); out.png shows the frame once per choice, the thing tinted and numbered.

Runs on the CPU (about five seconds), so it never competes with a render on the card.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))


def main():
    import cv2
    import numpy as np
    import torch
    from PIL import Image

    from videostudio.engine import animate_prep
    video, start, width, height, marks, out, sam = sys.argv[1:8]
    width, height = int(width), int(height)
    frame = animate_prep.read_frames(video, width, height, 24, float(start), 0.25)[0]
    with Image.open(marks) as im:
        paint = np.asarray(im.convert("L").resize((width, height), Image.NEAREST)) > 127
    found = animate_prep.object_choices(frame, paint, sam, torch.device("cpu"))
    auto = animate_prep.object_choice(found, paint)
    shown, size = [], height / 640
    for i, (mask, _) in enumerate(found or [(paint, 0)]):
        picture = frame.copy()
        picture[mask] = (picture[mask] * 0.45 + np.array([255, 45, 120]) * 0.55).astype(np.uint8)
        edge, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(picture, edge, -1, (255, 255, 255), max(1, round(2 * size)))
        text = str(i + 1) if found else "paint"
        for color, thick in (((0, 0, 0), 8), ((255, 210, 0), 3)):
            cv2.putText(picture, text, (round(12 * size), round(48 * size)), cv2.FONT_HERSHEY_SIMPLEX, 1.6 * size, color,
                        max(1, round(thick * size)), cv2.LINE_AA)
        shown += [picture, np.full((height, 8, 3), 40, np.uint8)]
    Image.fromarray(np.concatenate(shown[:-1], axis=1)).save(out)
    print(json.dumps({"found": len(found), "auto": None if auto is None else auto + 1}))


if __name__ == "__main__":
    main()

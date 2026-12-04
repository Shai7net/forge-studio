"""👥 Multi-dialogue: one shot with several people in it, each saying their own parts at their own times.

The shot's people were found and followed by faces.py (each has a colour). The row holds `parts`: pieces of speech
(a recording, or words made into a voice), each said by one person and placed on the shot's timeline. Making it:

1. the shot is read once into frames on disk (its ✂ cut; held on its last frame when the speech runs longer);
2. a person's parts that follow each other closely are one run (their lips move once, not twice over each other);
3. for each run, a square that follows that person's face is cut out of the frames (enlarged to 512, so a face in a
   wide shot is big enough for the lip engine), the run's speech is placed in it, and the lip engine of the row
   (EdTalk / Wav2Lip / MuseTalk) draws the mouth on that one face;
   A 🎭 face-acting part (the user's own face video saying the line) drives that square with LivePortrait instead:
   the expression and the lips of the video, its sound as the part's speech;
4. the result goes back into the shot only over that face (a soft oval, faded in and out at the ends of the run), so
   the other people, the room and every other moment stay exactly as they were;
5. the sound: every part where it was placed, over the shot's own sound (quieter) when the row keeps it.
"""

import math
import os
import shutil
import subprocess

import numpy as np

from . import faces as F
from . import machine

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SIDE = 512          # the face square the lip engine sees
GAP = 0.8           # a person's parts closer than this (seconds) are said in one run
MARGIN = 0.3        # the run starts a little before its words and ends a little after (mouth closed)


def said_of(path):
    return machine.seconds_of(path)


def part_speech(part, files, work, k):
    """The part's speech as a WAV (its ✂ cut applied), or None when it has none yet."""
    src = files(part.get("file"))
    if not src:
        return None
    cut = machine.cut(src, part.get("in"), part.get("out"), work, f"part{k}-cut")
    out = os.path.join(work, f"part{k}.wav")
    if machine.kind(cut) == "video" and not machine.has_audio(cut):   # a face video without sound: silence as long
        machine.ff(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{machine.seconds_of(cut):.3f}", out],
                   "could not read a part's sound")
    else:
        machine.ff(["-i", cut, "-vn", "-ac", "1", "-ar", "44100", out], "could not read a part's sound")
    return out


def acting_drive(part, files, start, span, work):
    """The part's face video (its ✂ cut) as long as the run: its first frame held before the words and its last
    after, so the face rests (LivePortrait copies motion relative to the first frame)."""
    src = machine.cut(files(part.get("file")), part.get("in"), part.get("out"), work, "acting-cut")
    length = machine.seconds_of(src)
    out = os.path.join(work, "acting-run.mp4")
    after = max(0.0, span - start - length)
    machine.ff(["-i", src, "-vf", f"tpad=start_duration={start:.3f}:start_mode=clone:stop_duration={after:.3f}:stop_mode=clone",
                "-t", f"{span:.3f}", "-an", "-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p", out],
               "could not read the face video")
    return out


def runs_of(parts):
    """[(person, [part, ...])]: each person's parts in time order, the ones close together joined. A face-acting
    part is a run of its own (its face video drives the face; it is not mixed with spoken parts)."""
    out = [(p["person"], [p]) for p in parts if p.get("kind") == "acting"]
    spoken = [p for p in parts if p.get("kind") != "acting"]
    for person in sorted({p["person"] for p in spoken}):
        mine = sorted([p for p in spoken if p["person"] == person], key=lambda p: p["start"])
        cur = [mine[0]]
        for p in mine[1:]:
            end = max(q["start"] + q["said"] for q in cur)
            if p["start"] - end < GAP:
                cur.append(p)
            else:
                out.append((person, cur))
                cur = [p]
        out.append((person, cur))
    return sorted(out, key=lambda r: r[1][0]["start"])


def mix(tracks, total, out, extra=None):
    """Sounds placed at their seconds (each [path, start]) mixed over `total` seconds, levels kept; `extra` = (path,
    volume) under them."""
    args, chains = [], []
    for i, (path, start) in enumerate(tracks):
        ms = int(round(max(0.0, start) * 1000))
        args += ["-i", path]
        chains.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=mono,adelay={ms}|{ms},apad,atrim=duration={total:.3f}[a{i}]")
    n = len(tracks)
    if extra:
        args += ["-i", extra[0]]
        chains.append(f"[{n}:a]aresample=44100,aformat=channel_layouts=mono,volume={extra[1]:.2f},apad,atrim=duration={total:.3f}[a{n}]")
        n += 1
    if n == 1:
        graph = ";".join(chains) + ";[a0]anull[m]"
    else:  # amix divides by the number of inputs (all as long as the shot): the volume puts the levels back
        graph = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:duration=longest,volume={n}[m]"
    machine.ff(args + ["-filter_complex", graph, "-map", "[m]", "-ac", "1", "-ar", "44100", out], "could not mix the parts")
    return out


# ---------------------------------------------------------------------- frames in and out

def read_frames(src, start, length, fps, w, h, count, mm_path, still):
    """The shot's frames into a file of frames on disk ([count, h, w, 3]); the last one held to the end."""
    frames = np.lib.format.open_memmap(mm_path, mode="w+", dtype=np.uint8, shape=(count, h, w, 3))
    cmd = [machine.ffmpeg(), "-hide_banner", "-loglevel", "error"]
    if still:
        cmd += ["-i", src, "-frames:v", "1"]
    else:
        cmd += (["-ss", f"{start:.3f}"] if start else []) + ["-i", src, "-t", f"{length:.3f}", "-vf", f"fps={fps:g}"]
    cmd += ["-s", f"{w}x{h}", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=NO_WINDOW)
    size, k = w * h * 3, 0
    while k < count:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        frames[k] = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        k += 1
    p.stdout.close()
    p.wait()
    if k == 0:
        raise machine.MachineError("Could not read the shot")
    frames[k:] = frames[k - 1]
    return frames


def write_video(frames, fps, out, crf=12, sound=None):
    """Frames to H.264 (with `sound` as its AAC track: the take, written once)."""
    n, h, w, _ = frames.shape
    cmd = [machine.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "pipe:"]
    if sound:
        cmd += ["-i", sound, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-shortest",
                "-movflags", "+faststart"]
    cmd += ["-c:v", "libx264", "-crf", str(crf), "-preset", "fast" if not sound else "medium", "-pix_fmt", "yuv420p", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        for f in frames:
            p.stdin.write(np.ascontiguousarray(f).tobytes())
    finally:
        p.stdin.close()
        p.wait()
    if p.returncode != 0 or not os.path.isfile(out):
        raise machine.MachineError("Could not write the shot")
    return out


def read_square(path, side):
    p = subprocess.Popen([machine.ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", path, "-vf", f"scale={side}:{side}",
                          "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:"], stdout=subprocess.PIPE, creationflags=NO_WINDOW)
    out, size = [], side * side * 3
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        out.append(np.frombuffer(buf, np.uint8).reshape(side, side, 3))
    p.stdout.close()
    p.wait()
    return out


def _smooth(v, k):
    if k < 2 or len(v) < 3:
        return v
    k = min(k, len(v))
    pad = np.pad(v, (k // 2, k - 1 - k // 2), mode="edge")
    return np.convolve(pad, np.ones(k) / k, mode="valid")


def follow(person, rate, shift, fps, f0, f1, w, h):
    """The square that follows the person's face over frames f0..f1: its corners, its side, and the face box in it."""
    boxes = np.array([F.box_at(person, shift + j / fps, rate) for j in range(f0, f1)], dtype=np.float64)
    cx = _smooth(boxes[:, 0] + boxes[:, 2] / 2, int(fps * 0.3))
    cy = _smooth(boxes[:, 1] + boxes[:, 3] / 2, int(fps * 0.3))
    fw = _smooth(boxes[:, 2], int(fps * 0.3))
    fh = _smooth(boxes[:, 3], int(fps * 0.3))
    side = int(min(w, h, max(160, 2.3 * float(np.max(np.maximum(fw, fh))))))
    side -= side % 2
    x0 = np.clip(np.round(cx - side / 2), 0, w - side).astype(int)
    y0 = np.clip(np.round(cy + 0.08 * fh - side / 2), 0, h - side).astype(int)
    return x0, y0, side, np.stack([cx - x0, cy - y0, fw, fh], 1)


def oval(side, face, blur):
    """A soft oval over the face (and the chin) in a square of `side`: 1 inside, fading to 0."""
    import cv2
    m = np.zeros((side, side), np.float32)
    cx, cy, fw, fh = face
    cv2.ellipse(m, (int(cx), int(cy + 0.1 * fh)), (max(4, int(0.62 * fw)), max(4, int(0.72 * fh))), 0, 0, 360, 1.0, -1)
    s = max(1.0, blur * fw)
    return cv2.GaussianBlur(m, (0, 0), s)[..., None]


# ---------------------------------------------------------------------- the shot

def make(line, files, task, work, out, found, voice_of):
    """Makes the multi-dialogue row into `out`; returns the engine used. `found` = the people (faces.find), and
    `voice_of(part)` gives the voice file of a words part (making it when it is missing or its words changed)."""
    import cv2

    os.makedirs(work, exist_ok=True)
    src = files(line.get("face"))
    if not src:
        raise machine.MachineError("Add the shot (a video or a picture with the people in it)")
    people = {p["id"]: p for p in (found or {}).get("people", [])}
    if not people:
        raise machine.MachineError("Find the people of the shot first (👥 Multi-dialogue)")
    task.push("voice", 0.02, note="the parts")
    parts = []
    for k, part in enumerate(line.get("parts") or []):
        if part.get("person") not in people:
            continue
        if part.get("kind") == "text":
            if not (part.get("text") or "").strip():
                continue
            part = dict(part, file=voice_of(part))
        speech = part_speech(part, files, work, k)
        if not speech:
            continue
        parts.append(dict(part, speech=speech, said=said_of(speech), start=max(0.0, float(part.get("start") or 0))))
    if not parts:
        raise machine.MachineError("Add the parts the people say, each with its person's colour")

    still = machine.kind(src) == "image"
    w, h, fps, length = F.probe(machine.ffmpeg(), src)
    w, h = w - w % 2, h - h % 2
    fps = 25.0 if still or not fps else min(60.0, fps)
    shift = machine._num(line.get("face_in")) or 0.0
    if not still:
        end = machine._num(line.get("face_out"))
        length = (min(end, length) if end else length) - shift
    else:
        length = 0.0
    total = max(length, max(p["start"] + p["said"] for p in parts) + 0.25)
    count = int(math.ceil(total * fps))
    frames = read_frames(src, shift, length, fps, w, h, count, os.path.join(work, "frames.npy"), still)
    rate = found.get("rate") or 1.0

    engine = machine.engine_for(dict(line, mode="audio"))
    acted = False
    polish = machine.polish_for(line, engine)
    runs = runs_of(parts)
    for r, (person, run) in enumerate(runs):
        base = 0.08 + 0.85 * r / len(runs)
        task.push("lips", base, note=f"the lips of person {person[1:]} ({r + 1} of {len(runs)})")
        t0 = max(0.0, min(p["start"] for p in run) - MARGIN)
        t1 = min(total, max(p["start"] + p["said"] for p in run) + MARGIN)
        f0, f1 = int(t0 * fps), min(count, int(math.ceil(t1 * fps)))
        if f1 - f0 < 3:
            continue
        rw = os.path.join(work, f"run{r}")
        os.makedirs(rw, exist_ok=True)
        x0, y0, side, face = follow(people[person], rate, shift, fps, f0, f1, w, h)
        squares = np.empty((f1 - f0, SIDE, SIDE, 3), np.uint8)
        for j in range(f1 - f0):
            sq = frames[f0 + j, y0[j]:y0[j] + side, x0[j]:x0[j] + side]
            squares[j] = cv2.resize(sq, (SIDE, SIDE), interpolation=cv2.INTER_AREA if side > SIDE else cv2.INTER_LANCZOS4)
        crop = write_video(squares, fps, os.path.join(rw, "square.mp4"), crf=10)  # not face.mp4: LivePortrait's own
        span = (f1 - f0) / fps
        speech = mix([(p["speech"], p["start"] - t0) for p in run], span, os.path.join(rw, "speech.wav"))
        raw = os.path.join(rw, "lips.mp4")
        if run[0].get("kind") == "acting":
            task.push("acting", base, note=f"person {person[1:]} acts the part (LivePortrait, {r + 1} of {len(runs)})")
            drive = acting_drive(run[0], files, run[0]["start"] - t0, span, rw)
            machine.run_liveportrait(crop, drive, raw, rw, region=run[0].get("region") or "exp")
            acted = True
        elif engine == "musetalk":
            machine.sound().lipsync(task, crop, speech, 0.0, raw, span=(base, base + 0.85 / len(runs)))
        else:
            machine.run_facefusion(task, crop, speech, raw, engine, polish, rw)
        if os.environ.get("DLG_KEEP_RUNS"):   # for looking into a run: its square and what the engine made of it
            for name in ("square.mp4", "lips.mp4", "acting-run.mp4"):
                if os.path.isfile(os.path.join(rw, name)):
                    shutil.copy(os.path.join(rw, name), os.path.join(os.path.dirname(work), f"debug-run{r}-{name}"))
        made = read_square(raw, SIDE)
        if not made:
            raise machine.MachineError("The lip engine made no frames")
        fade = max(1, int(0.2 * fps))
        for j in range(f1 - f0):
            got = made[min(len(made) - 1, int(j * len(made) / (f1 - f0)))]
            back = cv2.resize(got, (side, side), interpolation=cv2.INTER_AREA if side < SIDE else cv2.INTER_LANCZOS4)
            a = oval(side, face[j], 0.14) * min(1.0, (j + 1) / fade, (f1 - f0 - j) / fade)
            region = frames[f0 + j, y0[j]:y0[j] + side, x0[j]:x0[j] + side].astype(np.float32)
            frames[f0 + j, y0[j]:y0[j] + side, x0[j]:x0[j] + side] = (region * (1 - a) + back.astype(np.float32) * a + 0.5).astype(np.uint8)
        shutil.rmtree(rw, ignore_errors=True)

    task.push("join", 0.95, note="the shot with its sound")
    own = None
    if line.get("keep_sound", True) and not still and machine.has_audio(src):
        own = os.path.join(work, "own.wav")
        machine.ff((["-ss", f"{shift:.3f}"] if shift else []) + ["-i", src, "-t", f"{length:.3f}", "-vn", "-ac", "1", "-ar", "44100", own],
                   "could not read the shot's sound")
    sound = mix([(p["speech"], p["start"]) for p in parts], total, os.path.join(work, "sound.wav"), (own, 0.5) if own else None)
    write_video(frames, fps, out, crf=16, sound=sound)
    del frames
    import gc
    gc.collect()
    try:
        os.remove(os.path.join(work, "frames.npy"))
    except OSError:
        pass
    names = {"edtalk": "FaceFusion EdTalk", "wav2lip": "FaceFusion Wav2Lip", "musetalk": "MuseTalk"}
    spoken = any(p.get("kind") != "acting" for p in parts)
    label = (names[engine] + (" + GFPGAN" if engine != "musetalk" and polish else "")) if spoken else ""
    if acted:
        label = (label + " + " if label else "") + "LivePortrait"
    return label + " · 👥"

"""The lip machine: one row of a dialogue made into one take - its face (picture or video) speaking its words.

One engine per row, never a mix, chosen by what the row is (measured 2026-11-30 on the same 5 s line):
- words or a recording on a human face: FaceFusion EdTalk + GFPGAN at 60 % (sharp mouth, beard and skin kept; 41 s).
  MuseTalk 1.5 smeared the lower face and left a line where its crop ends (71 s).
- words or a recording on an animal or a cartoon creature: FaceFusion Wav2Lip, no face enhancer (GFPGAN took the
  dog's nose for a human one and greyed it; EdTalk hardly moved its mouth; MuseTalk pasted a human mouth on it).
- the user's own face video ("acting"): LivePortrait copies the expression (not the head's turns, which left a seam
  on the forehead of a still picture) and the video's own sound comes with it.
Every engine runs in its own Python (FaceFusion's venv, MuseTalk's env, Video Studio's voice env), one at a time,
under Forge's queue with Forge's models off the card.
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time

from . import HOME_DIR, WEBUI_DIR

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
VIDEO_EXT = (".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi")
APP = None  # Forge's FastAPI app (api.mount): LivePortrait's route is found among its routes


class MachineError(RuntimeError):
    pass


# ---------------------------------------------------------------------- the engines' homes

def sound():
    """Video Studio's sound engine (voices, MuseTalk, ffmpeg); it is loaded by Forge with Video Studio."""
    mod = sys.modules.get("videostudio.sound")
    if mod is None:
        path = os.path.join(WEBUI_DIR, "extensions", "sd-forge-video-studio")
        if path not in sys.path:
            sys.path.insert(0, path)
        from videostudio import sound as mod  # noqa: F811
    return mod


def childguard():
    try:
        from videostudio import childguard as cg
        return cg
    except Exception:
        return None


def facefusion():
    """(folder with facefusion.py, its python) or (None, None)."""
    for folder in (os.path.join(HOME_DIR, "facefusion", "facefusion"), os.path.join(HOME_DIR, "facefusion")):
        if os.path.isfile(os.path.join(folder, "facefusion.py")):
            for rel in (("venv", "Scripts", "python.exe"), (".venv", "Scripts", "python.exe"), ("venv", "bin", "python")):
                py = os.path.join(folder, *rel)
                if os.path.isfile(py):
                    return folder, py
    return None, None


def live_portrait():
    for route in getattr(APP, "routes", []) or []:
        if getattr(route, "path", None) == "/live-portrait/human":
            return route.endpoint
    return None


def available():
    try:
        have = sound().status()
    except Exception:
        have = {}
    s = sound() if have else None
    return {"voices": bool(have.get("voices")), "piper": bool(have.get("piper")), "musetalk": bool(have.get("lips")),
            "facefusion": facefusion()[0] is not None, "liveportrait": live_portrait() is not None,
            "voice_choices": (s.voice_choices() if s else []), "languages": (list(s.LANGUAGES) if s else []),
            "clone": getattr(s, "CLONE", ""), "piper_name": getattr(s, "PIPER", "")}


# ---------------------------------------------------------------------- small media helpers

def ffmpeg():
    return sound().ffmpeg()


def ff(args, what):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"] + args, capture_output=True,
                       creationflags=NO_WINDOW)
    if r.returncode != 0:
        lines = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise MachineError(f"{what}: {lines[-1] if lines else 'ffmpeg failed'}")


def kind(path):
    ext = os.path.splitext(path or "")[1].lower()
    return "image" if ext in IMAGE_EXT else "video" if ext in VIDEO_EXT else "audio"


def seconds_of(path):
    return float(sound().duration(path) or 0)


def has_audio(path):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", path], capture_output=True, text=True, errors="replace",
                       creationflags=NO_WINDOW)
    return "Audio:" in (r.stderr or "")


def face_clip(face, length, work, fps=25, own_rate=True):
    """The face as a video exactly `length` seconds long: a picture held still, a video played once and then held on
    its last frame (MuseTalk/EdTalk still move the mouth on held frames). A video keeps its own frame rate unless
    `own_rate` is False (then it is made `fps` a second: LivePortrait pairs frames by number, not by time)."""
    out = os.path.join(work, "face.mp4")
    if kind(face) == "image":
        ff(["-loop", "1", "-i", face, "-t", f"{length:.3f}", "-r", str(fps), "-vf",
            "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p", out],
           "could not read the face picture")
    else:
        w, h, vfps = sound().video_info(face)
        sound()._segment(face, 0.0, length, (vfps or fps) if own_rate else fps, out)
    return out


def _num(v):
    try:
        return None if v in (None, "") else max(0.0, float(v))
    except (TypeError, ValueError):
        return None


def cut(path, start, end, work, name):
    """`path` from `start` to `end` seconds (either may be None); a picture is never cut. Returns the cut file (or the
    original when nothing is cut)."""
    a, b = _num(start), _num(end)
    if not path or kind(path) == "image" or (not a and b is None):
        return path
    if b is not None and a is not None and b <= a:
        raise MachineError("The cut ends before it begins")
    is_audio = kind(path) == "audio"
    out = os.path.join(work, name + (".wav" if is_audio else ".mp4"))
    args = (["-ss", f"{a:.3f}"] if a else []) + ["-i", path] + (["-t", f"{(b - (a or 0)):.3f}"] if b is not None else [])
    if is_audio:
        ff(args + ["-vn", "-ac", "1", "-ar", "44100", out], "could not cut the sound")
    else:
        ff(args + ["-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", out],
           "could not cut the video")
    return out


def place_speech(speech, start, total, work):
    """The words at `start` seconds inside a track `total` seconds long: silence before and after them, so the mouth
    stays closed outside the words and the whole clip plays."""
    out = os.path.join(work, "speech-placed.wav")
    ms = int(round(max(0.0, start) * 1000))
    ff(["-i", speech, "-af", f"aresample=44100,adelay={ms}|{ms},apad,atrim=duration={total:.3f}", "-ac", "1", out],
       "could not place the words")
    return out


def finish(video, speech, out):
    """The take as the page and the editor play it: H.264 + AAC, even size, the speech as its sound."""
    args = ["-i", video]
    if speech:
        args += ["-i", speech, "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
    ff(args + ["-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p",
               "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
               "-movflags", "+faststart", out], "could not write the take")
    return out


# ---------------------------------------------------------------------- the words

def speech_of(line, files, task, work):
    """The row's speech as a WAV, or None for "acting" (its sound comes with the face video)."""
    mode = line["mode"]
    out = os.path.join(work, "speech.wav")
    if mode == "text":
        text = (line.get("text") or "").strip()
        if not text:
            raise MachineError("Write what the character says")
        s = sound()
        voice = line.get("voice") or (s.voice_choices()[0] if s.voice_choices() else s.PIPER)
        sample = files(line.get("sample"))
        if voice == s.CLONE and not sample:
            raise MachineError("To copy a voice, add a recording of it (5-15 seconds of clear speech)")
        s.make_speech(task, text, line.get("language") or "Hebrew", voice, out, recording=sample,
                      exaggeration=float(line.get("emotion") or 0.5), seed=0, span=(0.0, 0.4))
        return out
    if mode == "audio":
        rec = files(line.get("audio"))
        if not rec:
            raise MachineError("Add the recording the character says")
        rec = cut(rec, line.get("audio_in"), line.get("audio_out"), work, "audio-cut")
        ff(["-i", rec, "-vn", "-ac", "1", "-ar", "44100", out], "could not read the recording")
        return out
    return None


# ---------------------------------------------------------------------- the lips

def engine_for(line):
    lips = line.get("lips") or "auto"
    if line["mode"] == "acting":
        return "liveportrait"
    if lips != "auto":
        return lips
    if facefusion()[0] is None:
        return "musetalk"   # FaceFusion is an optional tool: without it the lips come from MuseTalk
    return "wav2lip" if line.get("face_type") == "creature" else "edtalk"


def polish_for(line, engine):
    p = line.get("polish") or "auto"
    if p in ("on", "off"):
        return p == "on"
    return engine == "edtalk"   # GFPGAN is made for human faces only


def run_facefusion(task, face_video, speech, out, model, polish, work):
    folder, python = facefusion()
    if not folder:
        raise MachineError("FaceFusion is not installed (install.bat: choose the FaceFusion part; or pick MuseTalk as the lips)")
    ff_work = os.path.join(work, "ff")
    os.makedirs(ff_work, exist_ok=True)
    ini = os.path.join(ff_work, "facefusion.ini")
    open(ini, "w").close()  # FaceFusion's own defaults, whatever the user's FaceFusion is set to
    processors = ["lip_syncer"] + (["face_enhancer"] if polish else [])
    cmd = [python, "facefusion.py", "headless-run", "--config-path", ini, "--temp-path", os.path.join(ff_work, "tmp"),
           "--jobs-path", os.path.join(ff_work, "jobs"), "--processors", *processors,
           "--lip-syncer-model", {"edtalk": "edtalk_256", "wav2lip": "wav2lip_gan_96"}[model],
           "--face-selector-mode", "one", "--face-detector-score", "0.35",
           "-s", speech, "-t", face_video, "-o", out, "--output-video-encoder", "libx264", "--output-video-quality", "95",
           "--execution-providers", "cuda", "cpu", "--log-level", "info"]
    if polish:
        cmd[cmd.index("--face-selector-mode"):cmd.index("--face-selector-mode")] = [
            "--face-enhancer-model", "gfpgan_1.4", "--face-enhancer-blend", "60"]
    log = os.path.join(ff_work, "facefusion.log")
    with open(log, "w", encoding="utf-8") as f:
        proc = subprocess.Popen(cmd, cwd=folder, stdout=f, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    cg = childguard()
    if cg:
        cg.bind(proc)
    task.proc = proc
    while proc.poll() is None:
        if task.cancelled:
            proc.kill()
            raise MachineError("Stopped")
        time.sleep(0.5)
    if proc.returncode != 0 or not os.path.isfile(out):
        tail = open(log, encoding="utf-8", errors="replace").read().strip().splitlines()[-3:]
        text = " ".join(tail)
        if "no face" in text.lower() or "No source face" in text:
            raise MachineError("FaceFusion found no face: the face must look at the camera and not be too small")
        raise MachineError("FaceFusion failed: " + (text[-300:] or f"exit {proc.returncode}"))
    return out


def run_musetalk(task, face_video, speech, out):
    return sound().lipsync(task, face_video, speech, 0.0, out, span=(0.4, 0.95))


def frame_rate(path):
    try:
        return float(sound().video_info(path)[2] or 0)
    except Exception:
        return 0.0


def run_liveportrait(face, acting, out, work, region="exp"):
    endpoint = live_portrait()
    if endpoint is None:
        raise MachineError("LivePortrait (sd-webui-live-portrait) is not installed in this Forge")
    model = getattr(endpoint, "__annotations__", {}).get("payload")
    if model is None:
        raise MachineError("This version of LivePortrait cannot be driven from here")
    # LivePortrait pairs the two videos frame by frame. A face video at 30 fps driving a character's video at 24
    # made the acting run ahead of the words: both now go in at the LOWER rate of the two (a picture has none), and
    # its output, written at its own fixed rate, is timed back to that rate.
    rates = [r for r in (frame_rate(acting), frame_rate(face) if kind(face) == "video" else 0) if r > 0]
    rate = min(30.0, max(8.0, min(rates))) if rates else 25.0
    rate_s = f"{rate:g}"
    drive = os.path.join(work, "acting.mp4")
    ff(["-i", acting, "-r", rate_s, "-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", drive], "could not read the face video")
    length = seconds_of(drive)
    # the character's video at the same rate as the face video: a 32 fps Wan video kept at 32 against a 30 fps face
    # video drifted 6 frames in 3 s - a doubled face on a moving shot, and acting 7 % ahead of its sound (2026-12-01)
    source = face if kind(face) == "image" else face_clip(face, length, work, rate, own_rate=False)
    lp_out = os.path.join(work, "lp")
    payload = model(source=source, driving=drive, output_dir=lp_out, save_output=True, send_output=False,
                    use_model_cache=True, flag_stitching=True, flag_relative_motion=True, flag_pasteback=True,
                    flag_do_crop=True, flag_crop_driving_video=True, driving_option="expression-friendly",
                    driving_multiplier=1.0, animation_region=region, audio_priority="driving",
                    source_max_dim=2048, source_division=2)
    try:
        asyncio.run(endpoint(payload))
    except Exception as e:
        said = str(getattr(e, "detail", "") or e)
        if "face" in said.lower() or isinstance(e, (IndexError, TypeError)):
            raise MachineError("LivePortrait found no face: both faces must look towards the camera and not be too small")
        raise MachineError(f"LivePortrait failed: {type(e).__name__}: {said[:300]}")
    finally:
        try:
            endpoint.__globals__["clear_model_cache"]()
        except Exception:
            pass
    made = [os.path.join(b, n) for b, _d, names in os.walk(lp_out) for n in names
            if n.endswith(".mp4") and not n.endswith("_concat.mp4")]
    if not made:
        raise MachineError("LivePortrait made no video")
    made = max(made, key=os.path.getmtime)
    timed = os.path.join(work, "lp-timed.mp4")
    ff(["-i", made, "-an", "-vf", f"setpts=N/({rate_s}*TB)", "-r", rate_s, "-c:v", "libx264", "-crf", "14",
        "-preset", "fast", "-pix_fmt", "yuv420p", timed], "could not time the acting")
    made = timed
    sound_track = None
    if has_audio(drive):
        sound_track = os.path.join(work, "acting.wav")
        ff(["-i", drive, "-vn", "-ac", "1", "-ar", "44100", sound_track], "could not read the face video's sound")
    return finish(made, sound_track, out)


# ---------------------------------------------------------------------- one row

def make(line, files, task, work, out):
    """Makes the row's take into `out`; returns the engine used. `files(name)` gives a path of the project's files."""
    os.makedirs(work, exist_ok=True)
    face = files(line.get("face"))
    if not face:
        raise MachineError("Add the character's picture or video")
    face = cut(face, line.get("face_in"), line.get("face_out"), work, "face-cut")
    engine = engine_for(line)
    if engine == "liveportrait":
        acting = files(line.get("acting"))
        if not acting:
            raise MachineError("Add the face video that acts the line")
        acting = cut(acting, line.get("acting_in"), line.get("acting_out"), work, "acting-cut")
        task.push("acting", 0.1, note="LivePortrait copies the acting")
        run_liveportrait(face, acting, out, work, region=line.get("region") or "exp")
        return "LivePortrait"
    task.push("voice", 0.02, note="the words")
    speech = speech_of(line, files, task, work)
    start = _num(line.get("speech_start")) or 0.0
    said = seconds_of(speech)
    # the whole video plays, the words where they were put; a picture lasts as long as the words (and the wait)
    total = start + said + 0.25
    if kind(face) == "video":
        total = max(total, seconds_of(face))
    face_video = face_clip(face, total, work)
    placed = place_speech(speech, start, total, work)
    task.push("lips", 0.45, note=f"the lips ({engine})")
    raw = os.path.join(work, "lips.mp4")
    if engine == "musetalk":
        sound().lipsync(task, face_video, speech, start, raw, span=(0.4, 0.95))
    else:
        run_facefusion(task, face_video, placed, raw, engine, polish_for(line, engine), work)
    finish(raw, placed, out)
    return {"edtalk": "FaceFusion EdTalk", "wav2lip": "FaceFusion Wav2Lip", "musetalk": "MuseTalk"}[engine] + \
        (" + GFPGAN" if engine != "musetalk" and polish_for(line, engine) else "")

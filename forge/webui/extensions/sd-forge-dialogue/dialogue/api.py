"""The routes of the Dialogue tab's page (javascript/dialogue.js), all under /dialogue/api/."""

import os
import re
import subprocess
import tempfile
import time
import urllib.parse

from fastapi import Body, FastAPI, File, Form, UploadFile
from fastapi.responses import JSONResponse

from . import ROOT, WEBUI_DIR, faces, jobs, machine, store

FIELDS = ("face", "audio", "acting", "sample")
# words in a character's look that make it a creature: Wav2Lip without the human face enhancer
CREATURE = re.compile(r"\b(dog|puppy|cat|kitten|crocodile|alligator|lizard|frog|toad|bird|parrot|owl|fox|wolf|bear|"
                      r"rabbit|bunny|mouse|rat|monkey|ape|gorilla|lion|tiger|horse|cow|pig|sheep|goat|duck|chicken|"
                      r"fish|shark|dragon|dinosaur|monster|creature|alien|robot|beagle|hamster|squirrel|penguin|"
                      r"elephant|giraffe|turtle|snake)s?\b", re.I)


def url_of(path):
    rel = os.path.relpath(path, WEBUI_DIR).replace("\\", "/")
    try:
        v = int(os.path.getmtime(path))
    except OSError:
        v = 0
    return "file=" + urllib.parse.quote(rel) + f"?v={v}"


def _err(message, status=400):
    return JSONResponse({"error": str(message)}, status_code=status)


def guard(fn):
    try:
        return fn()
    except (store.StoreError, machine.MachineError) as e:
        return _err(e)
    except OSError as e:
        return _err(f"{type(e).__name__}: {e}")


_durations = {}


def duration_of(path):
    if not path or machine.kind(path) == "image":
        return None
    key = (path, os.path.getmtime(path))
    if key not in _durations:
        try:
            _durations[key] = round(machine.seconds_of(path), 2)
        except Exception:
            _durations[key] = None
    return _durations[key]


def view(project):
    """The project for the page: rows with URLs of their files and takes, and each row's job state."""
    data = store.load(project)
    states = jobs.status(project)
    lines = []
    for n, line in enumerate(data["lines"], 1):
        item = dict(line, number=n)
        for f in FIELDS:
            p = store.path_of(project, line.get(f))
            item[f + "_url"] = url_of(p) if p else None
            item[f + "_kind"] = machine.kind(p) if p else None
            item[f + "_seconds"] = duration_of(p) if p else None
        item["takes"] = [dict(t, url=url_of(store.path_of(project, t["file"], "takes")))
                         for t in line["takes"] if store.path_of(project, t["file"], "takes")]
        if line.get("multi") or line.get("faces"):
            item.update(multi_view(project, line))
        item["engine"] = machine.engine_for(dict(line, mode="audio") if line.get("multi") else line)
        item["job"] = states.get(line["id"], {"state": "idle"})
        lines.append(item)
    scene = os.path.join(store.folder(project), "scene", "scene.mp4")
    return {"name": data["name"], "lines": lines, "scene": url_of(scene) if os.path.isfile(scene) else None,
            "scene_path": scene if os.path.isfile(scene) else None, "storyboard": data.get("scene")}


def shot_of(project, line):
    """The people found in the row's shot (faces.find), or None."""
    p = store.path_of(project, line.get("faces"), "faces")
    if not p:
        return None
    import json
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def multi_view(project, line):
    """👥 for the page: the shot's people (colour, face picture, where their face is at each look) and the parts."""
    found = shot_of(project, line)
    out = {"shot": None, "parts": []}
    if found:
        out["shot"] = {"rate": found["rate"], "w": found["w"], "h": found["h"], "seconds": found["seconds"],
                       "frame_url": url_of(store.path_of(project, found["frame"]["file"], "faces") or ""),
                       "frame_t": found["frame"]["t"],
                       "people": [dict(p, thumb_url=url_of(store.path_of(project, p["thumb"], "faces") or "")) for p in found["people"]]}
    for part in line.get("parts") or []:
        path = store.path_of(project, part.get("file"))
        out["parts"].append(dict(part, url=url_of(path) if path else None, seconds=duration_of(path) if path else None))
    return out


def find_people(project, line_id):
    """👥 Multi-dialogue: the people of the row's shot found and coloured; the row becomes a multi-dialogue (a
    recording it already had becomes the first person's part)."""
    from modules.call_queue import queue_lock
    data = store.load(project)
    line = store.line_of(data, line_id)
    src = store.path_of(project, line.get("face"))
    if not src:
        raise store.StoreError("Add the shot first: a video (or a picture) with the people in it")
    base = os.path.join(store.folder(project), "faces")
    prefix = f"{line_id}-{time.strftime('%H%M%S')}"
    with queue_lock:   # a few seconds on the card, never while Forge draws
        try:
            found = faces.find(src, machine.ffmpeg(), os.path.join(WEBUI_DIR, "models", "insightface"), base, prefix)
        except ValueError as e:
            raise store.StoreError(str(e))
        finally:
            faces.release()
    if not found["people"]:
        raise store.StoreError("No face was found in this shot: the faces must look towards the camera and not be too small")
    faces.save(os.path.join(base, prefix + ".json"), found)
    old = store.path_of(project, line.get("faces"), "faces")
    fields = {"multi": True, "faces": prefix + ".json",
              "people": [{"id": p["id"], "color": p["color"], "thumb": p["thumb"], "sex": p.get("sex")} for p in found["people"]]}
    store.update_line(project, line_id, fields)
    if old:   # the people found before (their json and pictures) go
        stem = os.path.basename(old)[:-5]
        for n in os.listdir(base):
            if n.startswith(stem):
                try:
                    os.remove(os.path.join(base, n))
                except OSError:
                    pass
    ids = [p["id"] for p in found["people"]]
    if not line.get("parts") and line.get("audio") and store.path_of(project, line["audio"]):
        store.add_part(project, line_id, duration_of(store.path_of(project, line["audio"])), file=line["audio"],
                       person=ids[0], start=line.get("speech_start") or 0.0, **{"in": line.get("audio_in"), "out": line.get("audio_out")})
    elif line.get("parts"):   # parts of people who are no longer found go to the first person
        parts = [dict(p, person=p["person"] if p["person"] in ids else ids[0]) for p in line["parts"]]
        store.update_line(project, line_id, {"parts": parts})
    return {"people": len(ids)}


def local_path(url):
    """The file behind a URL of this page (file=..., a Forge Studio media URL), or None."""
    u = urllib.parse.urlparse(url or "")
    path = urllib.parse.unquote(u.path)
    m = re.search(r"/?file=(.*)$", path)
    if m:
        p = m.group(1)
        p = p if os.path.isabs(p) else os.path.join(WEBUI_DIR, p)
        return p if os.path.isfile(p) else None
    m = re.search(r"/forge-studio/media/(\d+)", path)
    if m:
        import sys
        for name, mod in list(sys.modules.items()):
            if name.endswith("forgestudio.library") and hasattr(mod, "get"):
                try:
                    p = mod.get(int(m.group(1)))["path"]
                except Exception:
                    return None
                return p if p and os.path.isfile(p) else None
    return None


def assemble(project):
    """The chosen take of every row, in order, as one video: each scaled into the first one's frame (padded, not
    stretched), 25 frames a second, its sound kept (silence for a take without sound)."""
    data = store.load(project)
    takes = [store.path_of(project, l.get("chosen"), "takes") for l in data["lines"]]
    takes = [t for t in takes if t]
    if not takes:
        raise store.StoreError("Make at least one row first")
    s = machine.sound()
    w, h, _ = s.video_info(takes[0])
    w, h = w - w % 2, h - h % 2
    out_dir = os.path.join(store.folder(project), "scene")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "scene.mp4")
    args, chains = [], []
    for i, t in enumerate(takes):
        args += ["-i", t]
        chains.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                      f"setsar=1,fps=25,format=yuv420p[v{i}]")
        if machine.has_audio(t):
            chains.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo[a{i}]")
        else:
            d = machine.seconds_of(t)
            chains.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={d:.3f}[a{i}]")
    joined = "".join(f"[v{i}][a{i}]" for i in range(len(takes)))
    graph = ";".join(chains) + f";{joined}concat=n={len(takes)}:v=1:a=1[v][a]"
    machine.ff(args + ["-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "17",
                       "-preset", "medium", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out],
               "could not join the rows")
    return out


def mount(app: FastAPI):
    machine.APP = app

    @app.get("/dialogue/api/available")
    def api_available():
        return machine.available()

    @app.get("/dialogue/api/projects")
    def api_projects():
        return {"projects": store.projects()}

    @app.post("/dialogue/api/project")
    def api_project_new(name: str = Body(...), scene: dict = Body(None)):
        return guard(lambda: {"project": store.create(name, scene)})

    @app.post("/dialogue/api/project/rename")
    def api_project_rename(project: str = Body(...), name: str = Body(...)):
        return guard(lambda: {"project": store.rename(project, name)})

    @app.post("/dialogue/api/project/trash")
    def api_project_trash(project: str = Body(..., embed=True)):
        jobs.cancel(project)
        return guard(lambda: {"moved": os.path.relpath(store.trash(project), WEBUI_DIR)})

    @app.get("/dialogue/api/project")
    def api_project(name: str):
        return guard(lambda: view(name))

    @app.post("/dialogue/api/line/add")
    def api_line_add(project: str = Body(...), after: str = Body(None), copy: str = Body(None)):
        return guard(lambda: {"line": store.add_line(project, after, copy)})

    @app.post("/dialogue/api/line/update")
    def api_line_update(project: str = Body(...), id: str = Body(...), fields: dict = Body(...)):
        return guard(lambda: {"line": store.update_line(project, id, fields)})

    @app.post("/dialogue/api/line/remove")
    def api_line_remove(project: str = Body(...), id: str = Body(...)):
        return guard(lambda: store.remove_line(project, id) or {"ok": True})

    @app.post("/dialogue/api/line/reorder")
    def api_line_reorder(project: str = Body(...), order: list = Body(...)):
        return guard(lambda: store.reorder(project, order) or {"ok": True})

    @app.post("/dialogue/api/line/file")
    def api_line_file(project: str = Form(...), id: str = Form(...), field: str = Form(...), url: str = Form(""),
                      character: str = Form(""), name: str = Form(""), file: UploadFile = File(None)):
        """A file for a row: the face, the recording, the face video that acts, or a voice sample. From the page
        (a dropped or recorded file), a URL of this Forge (Recent, a result) or a saved character (its sheet, and
        whether it is a creature)."""
        def go():
            if field not in FIELDS + ("part", "part_acting"):
                raise store.StoreError("unknown field")
            extra = {}
            if character:
                import sys
                lib = sys.modules.get("forgecharacters.library")
                root = getattr(sys.modules.get("forgecharacters"), "LIBRARY_DIR", None)
                c = lib.load(root, character) if lib and root else None
                if not c:
                    raise store.StoreError("This character is gone")
                saved = store.add_file(project, c["sheet"], (c.get("name") or "character") + ".png")
                ch = c.get("character", {})
                words = " ".join([c.get("name", ""), ch.get("summary", ""), ch.get("appearance", "")])
                extra = {"face_type": "creature" if CREATURE.search(words) else "human"}
            elif url and local_path(url):
                src = local_path(url)
                saved = store.add_file(project, src, name or os.path.basename(src))
            elif file is not None:
                suffix = os.path.splitext(name or file.filename or "")[1] or ".bin"
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    while True:
                        chunk = file.file.read(1 << 20)
                        if not chunk:
                            break
                        tmp.write(chunk)
                try:
                    saved = store.add_file(project, tmp.name, name or file.filename or ("file" + suffix))
                finally:
                    os.unlink(tmp.name)
            else:
                raise store.StoreError("Nothing to add")
            if field in ("part", "part_acting"):   # 👥 a new part of the shot (a recording, or a face video that
                # acts it), said by the next person in turn
                path = store.path_of(project, saved)
                if field == "part_acting" and machine.kind(path) != "video":
                    raise store.StoreError("Face acting needs a video of a face saying the line")
                part = store.add_part(project, id, duration_of(path), file=saved,
                                      kind="acting" if field == "part_acting" else "audio")
                return {"part": part, "file": saved}
            if field == "face":   # another shot: the people found in the old one do not fit it (👥 finds them again)
                extra.update(multi=False, faces=None, people=[])
            line = store.update_line(project, id, dict(extra, **{field: saved}))
            return {"line": line, "file": saved}
        return guard(go)

    @app.post("/dialogue/api/send")
    def api_send(url: str = Body(""), character: str = Body(""), project: str = Body("")):
        """👄 from another tab: a picture or a video (or a saved character) becomes the face of the next row of the
        dialogue (the one open on the Dialogue tab, else the newest, else a new "Dialogue 1"), in the order sent:
        an empty last row is filled first, then rows are added."""
        def go():
            name = project if project in store.projects() else (store.projects() or [None])[0]
            if not name:
                name = store.create("Dialogue 1")
            data = store.load(name)
            last = data["lines"][-1] if data["lines"] else None
            line = last if last and not last.get("face") else store.add_line(name, after=last and last["id"])
            extra = {}
            if character:
                import sys
                lib = sys.modules.get("forgecharacters.library")
                root = getattr(sys.modules.get("forgecharacters"), "LIBRARY_DIR", None)
                c = lib.load(root, character) if lib and root else None
                if not c:
                    raise store.StoreError("This character is gone")
                saved = store.add_file(name, c["sheet"], (c.get("name") or "character") + ".png")
                ch = c.get("character", {})
                words = " ".join([c.get("name", ""), ch.get("summary", ""), ch.get("appearance", "")])
                extra["face_type"] = "creature" if CREATURE.search(words) else "human"
            else:
                src = local_path(url)
                if not src:
                    raise store.StoreError("This picture or video is not a file of this Forge")
                saved = store.add_file(name, src, os.path.basename(src))
            store.update_line(name, line["id"], dict(extra, face=saved))
            number = [l["id"] for l in store.load(name)["lines"]].index(line["id"]) + 1
            return {"project": name, "row": number}
        return guard(go)

    @app.post("/dialogue/api/faces")
    def api_faces(project: str = Body(...), id: str = Body(...)):
        return guard(lambda: find_people(project, id))

    @app.post("/dialogue/api/part/voice")
    def api_part_voice(project: str = Body(...), id: str = Body(...), part: str = Body(...)):
        """👥 a words part made into its voice now, so it lies on the timeline as long as it really is."""
        def go():
            line = store.line_of(store.load(project), id)
            p = next((x for x in line["parts"] if x["id"] == part), None)
            if not p:
                raise store.StoreError("That part is gone")
            name = jobs.voice_for(project, id, p, locked=False)
            return {"file": name}
        return guard(go)

    @app.post("/dialogue/api/make")
    def api_make(project: str = Body(...), ids: list = Body(...), join: bool = Body(False)):
        def go():
            data = store.load(project)
            known = [l["id"] for l in data["lines"]]
            jobs.add(project, [i for i in ids if i in known], join=join)
            return {"queued": len(ids)}
        return guard(go)

    @app.post("/dialogue/api/cancel")
    def api_cancel(project: str = Body(..., embed=True)):
        jobs.cancel(project)
        return {"ok": True}

    @app.get("/dialogue/api/status")
    def api_status(project: str):
        return guard(lambda: {"jobs": jobs.status(project), "scene": jobs.scene_status(project)})

    @app.post("/dialogue/api/choose")
    def api_choose(project: str = Body(...), id: str = Body(...), take: str = Body(...)):
        return guard(lambda: store.choose(project, id, take) or {"ok": True})

    @app.post("/dialogue/api/take/remove")
    def api_take_remove(project: str = Body(...), id: str = Body(...), take: str = Body(...)):
        return guard(lambda: store.drop_take(project, id, take) or {"ok": True})

    @app.post("/dialogue/api/scene")
    def api_scene(project: str = Body(..., embed=True)):
        def go():
            t0 = time.time()
            out = assemble(project)
            return {"url": url_of(out), "path": out, "seconds": round(time.time() - t0, 1)}
        return guard(go)

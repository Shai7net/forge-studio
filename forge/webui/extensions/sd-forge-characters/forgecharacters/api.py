"""The routes the Characters tab's page uses (javascript/characters-app.js): the character library, the storyboard
(forgecharacters/board.py) and the prompt written for a shot. All under /characters/api/."""

import base64
import json
import os
import re
import tempfile
import time
import urllib.parse

from fastapi import Body, FastAPI, File, Form, UploadFile
from fastapi.responses import JSONResponse

from . import LIBRARY_DIR, WEBUI_DIR, board, library, parts, sheet, writer

BOARD_DIR = os.path.join(WEBUI_DIR, "output", "storyboard")
WORK_DIR = os.path.join(LIBRARY_DIR, "_work")
# what each camera chip adds to a written prompt
CAMERA = {
    "wide": "a wide establishing shot", "medium": "a medium shot", "close": "a close-up",
    "extreme": "an extreme close-up", "ots": "an over-the-shoulder shot", "pov": "a point-of-view shot",
    "low": "a low-angle shot", "high": "a high-angle shot", "aerial": "an aerial drone shot",
    "tracking": "a tracking shot that follows the action", "pushin": "a slow push-in",
    "orbit": "the camera orbits around them", "handheld": "a handheld camera", "static": "a locked-off static camera",
}


def url_of(path):
    """A URL the page can load: Gradio's /file= route (the files are under the web UI's folder)."""
    rel = os.path.relpath(path, WEBUI_DIR).replace("\\", "/")
    try:
        v = int(os.path.getmtime(path))
    except OSError:
        v = 0
    return "file=" + urllib.parse.quote(rel) + f"?v={v}"


def _err(message, status=400):
    return JSONResponse({"error": str(message)}, status_code=status)


def views_json(folder):
    """The views of a sheet for the page: {mode, model (drawn views: the model that drew them), sheet (the large one),
    views: [{name, label, url}]}, or None."""
    data = parts.read(folder) if folder and os.path.isdir(folder) else None
    if not data or not data.get("views"):
        return None
    return {"mode": data.get("mode"), "model": data.get("model"), "sheet": url_of(os.path.join(folder, data["sheet"])),
            "views": [{"name": v["name"], "label": v["label"], "url": url_of(os.path.join(folder, v["file"]))}
                      for v in data["views"]]}


def _character_json(c):
    ch = c.get("character", {})
    return {"id": c["id"], "name": c.get("name", ""), "project": c["id"].split("/")[0], "sheet": url_of(c["sheet"]),
            "summary": ch.get("summary", ""), "appearance": ch.get("appearance", ""), "style": ch.get("style", ""),
            "avoid": ch.get("avoid", ""), "idea": c.get("idea", ""), "seed": c.get("seed"),
            "created": c.get("created", 0), "updated": c.get("updated", 0),
            "reference": url_of(c["reference_path"]) if c.get("reference_path") else None,
            "model3d": bool(c.get("model3d")), "character": ch, "model": c.get("model", ""),
            "views": views_json(os.path.join(c["folder"], "views"))}


def all_projects():
    return sorted(set(library.projects(LIBRARY_DIR)) | set(board.projects(BOARD_DIR)), key=str.lower)


def local_path(url):
    """The file behind a URL of this page (file=..., /file=..., a Forge Studio media URL), or None."""
    u = urllib.parse.urlparse(url or "")
    path = urllib.parse.unquote(u.path)
    m = re.search(r"/?file=(.*)$", path)
    if m:
        p = m.group(1)
        p = p if os.path.isabs(p) else os.path.join(WEBUI_DIR, p)
        return p if os.path.isfile(p) else None
    m = re.search(r"/forge-studio/media/(\d+)", path)
    if m:
        # Forge Studio's library index (the Recent strip's items)
        import sys
        for name, mod in list(sys.modules.items()):
            if name.endswith("forgestudio.library") and hasattr(mod, "get"):
                try:
                    p = mod.get(int(m.group(1)))["path"]
                except Exception:
                    return None
                return p if p and os.path.isfile(p) else None
    return None


def mount(app: FastAPI):
    # ------------------------------------------------------------------ characters

    @app.get("/characters/api/library")
    def api_library(project: str = "", q: str = ""):
        items = library.characters(LIBRARY_DIR, project or None, q)
        return {"characters": [_character_json(c) for c in items], "projects": all_projects()}

    @app.get("/characters/api/character")
    def api_character(id: str):
        c = library.load(LIBRARY_DIR, id)
        return _character_json(c) if c else _err("This character is gone", 404)

    @app.post("/characters/api/save")
    def api_save(work: dict = Body(...), name: str = Body(""), project: str = Body("")):
        path = os.path.realpath(str(work.get("path", "")))
        if not path.startswith(os.path.realpath(WORK_DIR)) or not os.path.isfile(path):
            return _err("This sheet is no longer there: draw it again")
        character = work.get("character") or {}
        name = (name or character.get("name") or "Character").strip()
        data = {"character": character, "idea": work.get("idea", ""), "sheet_prompt": work.get("prompt", ""),
                "seed": work.get("seed"), "model": work.get("model") or "FLUX 3 Klein"}
        cid = library.save(LIBRARY_DIR, project or library.DEFAULT_PROJECT, name, path, data,
                           template=work.get("template"), reference=work.get("reference"),
                           references=[p for p in (work.get("references") or []) if isinstance(p, str)
                                       and os.path.realpath(p).startswith(os.path.realpath(WORK_DIR))],
                           views=parts.folder_of(path))
        return {"id": cid, "character": _character_json(library.load(LIBRARY_DIR, cid))}

    @app.post("/characters/api/rename")
    def api_rename(id: str = Body(...), name: str = Body(""), project: str = Body("")):
        try:
            new = library.update(LIBRARY_DIR, id, name or None, project or None)
        except FileNotFoundError:
            return _err("This character is gone", 404)
        return {"id": new, "character": _character_json(library.load(LIBRARY_DIR, new))}

    @app.post("/characters/api/trash")
    def api_trash(id: str = Body(..., embed=True)):
        try:
            where = library.trash(LIBRARY_DIR, id)
        except FileNotFoundError:
            return _err("This character is gone", 404)
        return {"moved": os.path.relpath(where, WEBUI_DIR)}

    @app.post("/characters/api/write_video")
    def api_write_video(id: str = Body(...), idea: str = Body(""), ltx: bool = Body(False)):
        """A video prompt for one character (Ingredients: the sheet is picture 1). No words: a plain one made of
        the character (no writer, no wait); English words go as they are."""
        c = library.load(LIBRARY_DIR, id)
        if c is None:
            return _err("This character is gone", 404)
        idea = (idea or "").strip()
        if not idea:
            return {"prompt": writer.default_video_prompt(c.get("character", {}), ltx), "default": True}
        if sheet.is_english(idea):
            return {"prompt": idea}
        try:
            answer = writer.write(writer.video_request(idea, c.get("character", {})), "ch_video",
                                  video_mode="ltx:ingredients" if ltx else "")
        except writer.WriterError as e:
            return _err(e)
        return {"prompt": (answer.get("prompt") or "").strip() or idea}

    # ------------------------------------------------------------------ the board

    def guard(fn):
        try:
            return fn()
        except board.BoardError as e:
            return _err(e)
        except OSError as e:
            return _err(f"{type(e).__name__}: {e}")

    @app.get("/characters/api/board/projects")
    def api_board_projects():
        return {"projects": board.projects(BOARD_DIR), "all": all_projects()}

    @app.post("/characters/api/board/project")
    def api_board_project(name: str = Body(...), template: str = Body("film")):
        return guard(lambda: {"project": board.create_project(BOARD_DIR, name, template)})

    @app.post("/characters/api/board/project/rename")
    def api_board_project_rename(project: str = Body(...), name: str = Body(...)):
        return guard(lambda: {"project": board.rename_project(BOARD_DIR, project, name)})

    @app.get("/characters/api/board/tree")
    def api_board_tree(project: str):
        return guard(lambda: board.tree(BOARD_DIR, project, url_of))

    @app.get("/characters/api/board/node")
    def api_board_node(project: str, path: str = ""):
        def go():
            n = board.node(BOARD_DIR, project, path, url_of)
            n.pop("folder", None)
            for r in n["results"]:
                r.pop("path", None)
            return n
        return guard(go)

    @app.post("/characters/api/board/folder")
    def api_board_folder(project: str = Body(...), parent: str = Body(""), name: str = Body(""), kind: str = Body("")):
        return guard(lambda: {"path": board.add_folder(BOARD_DIR, project, parent, name, kind)})

    @app.post("/characters/api/board/update")
    def api_board_update(project: str = Body(...), path: str = Body(""), note: str = Body(None),
                         camera: list = Body(None), prompt: str = Body(None), kind: str = Body(None)):
        return guard(lambda: board.update(BOARD_DIR, project, path, note=note, camera=camera, prompt=prompt,
                                          kind=kind) or {"ok": True})

    @app.post("/characters/api/board/rename")
    def api_board_rename(project: str = Body(...), path: str = Body(...), name: str = Body(...)):
        return guard(lambda: {"path": board.rename(BOARD_DIR, project, path, name)})

    @app.post("/characters/api/board/reorder")
    def api_board_reorder(project: str = Body(...), parent: str = Body(""), order: list = Body(...)):
        return guard(lambda: board.reorder(BOARD_DIR, project, parent, order) or {"ok": True})

    @app.post("/characters/api/board/move")
    def api_board_move(project: str = Body(...), path: str = Body(...), parent: str = Body("")):
        return guard(lambda: {"path": board.move(BOARD_DIR, project, path, parent)})

    @app.post("/characters/api/board/duplicate")
    def api_board_duplicate(project: str = Body(...), path: str = Body(...)):
        return guard(lambda: {"path": board.duplicate(BOARD_DIR, project, path)})

    @app.post("/characters/api/board/trash")
    def api_board_trash(project: str = Body(...), path: str = Body("")):
        return guard(lambda: {"moved": os.path.relpath(board.trash(BOARD_DIR, project, path), WEBUI_DIR)})

    @app.post("/characters/api/board/add")
    def api_board_add(project: str = Form(...), path: str = Form(""), role: str = Form("assets"),
                      label: str = Form(""), name: str = Form(""), url: str = Form(""), character: str = Form(""),
                      file: UploadFile = File(None)):
        """A picture (or a result) into a folder: a saved character (its sheet, with who it is), a URL of this page
        (the Recent strip, a result), or a file sent from the page."""
        def go():
            info = {}
            if character:
                c = library.load(LIBRARY_DIR, character)
                if c is None:
                    raise board.BoardError("This character is gone")
                ch = c.get("character", {})
                info = {"character": character, "name": c.get("name", ""), "appearance": ch.get("appearance", ""),
                        "summary": ch.get("summary", ""), "style": ch.get("style", "")}
                f = board.add_file(BOARD_DIR, project, path, role, c["sheet"], name=(c.get("name") or "character") + ".png",
                                   label=label or c.get("name", ""), info=info)
                return {"file": f}
            if url:
                src = local_path(url)
                if src:
                    return {"file": board.add_file(BOARD_DIR, project, path, role, src, name=name or os.path.basename(src),
                                                   label=label)}
            if file is not None:
                suffix = os.path.splitext(name or file.filename or "")[1] or ".png"
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    while True:
                        chunk = file.file.read(1 << 20)
                        if not chunk:
                            break
                        tmp.write(chunk)
                try:
                    return {"file": board.add_file(BOARD_DIR, project, path, role, tmp.name,
                                                   name=name or file.filename or "picture.png", label=label)}
                finally:
                    os.unlink(tmp.name)
            raise board.BoardError("Nothing to add")
        return guard(go)

    @app.post("/characters/api/board/remove")
    def api_board_remove(project: str = Body(...), path: str = Body(""), role: str = Body(...), file: str = Body(...)):
        return guard(lambda: board.remove_file(BOARD_DIR, project, path, role, file) or {"ok": True})

    @app.post("/characters/api/board/assets")
    def api_board_assets(project: str = Body(...), path: str = Body(""), order: list = Body(None),
                         labels: dict = Body(None)):
        return guard(lambda: board.set_assets(BOARD_DIR, project, path, order, labels) or {"ok": True})

    @app.post("/characters/api/board/choose")
    def api_board_choose(project: str = Body(...), path: str = Body(""), file: str = Body(...)):
        return guard(lambda: board.choose(BOARD_DIR, project, path, file) or {"ok": True})

    @app.get("/characters/api/board/timeline")
    def api_board_timeline(project: str, path: str = ""):
        """The chosen result of each folder in order, as files Forge Studio's timeline takes."""
        return guard(lambda: {"paths": board.chosen_results(BOARD_DIR, project, path)})

    @app.post("/characters/api/board/sent")
    def api_board_sent(project: str = Body(...), path: str = Body(""), target: str = Body("")):
        def go():
            folder = board.folder_of(BOARD_DIR, project, path)
            data = board.read(folder)
            data.update(sent=time.time(), sent_to=target)
            board.write(folder, data)
            return {"ok": True}
        return guard(go)

    @app.post("/characters/api/board/write")
    def api_board_write(project: str = Body(...), path: str = Body(""), target: str = Body("ingredients"),
                        idea: str = Body(""), video_mode: str = Body("")):
        """The prompt for the shot, written for where it goes: who each picture is (in the order they are sent),
        what happens (any language) and the camera."""
        def go():
            n = board.node(BOARD_DIR, project, path, url_of)
            words = (idea or n.get("note") or "").strip()
            if not words:
                raise board.BoardError("Write what happens in the shot first")
            request = shot_request(words, n["assets"], n.get("camera") or [], target)
            field = {"ingredients": "vs_prompt", "i2v": "vs_prompt", "native": "txt2img_prompt",
                     "img2img": "img2img_prompt", "inpaint": "img2img_prompt"}.get(target, "vs_prompt")
            mode = video_mode or ("ingredients" if target == "ingredients" else "i2v" if target == "i2v" else "")
            try:
                answer = writer.write(request, field, video_mode=mode)
            except writer.WriterError as e:
                raise board.BoardError(str(e))
            prompt = (answer.get("prompt") or "").strip()
            board.update(BOARD_DIR, project, path, prompt=prompt)
            return {"prompt": prompt, "meaning": answer.get("meaning", "")}
        return guard(go)


def shot_request(words, assets, camera, target):
    """What the writer gets for a shot: the user's words, then who/what each picture is, in send order."""
    lines = [words]
    pictures = [a for a in assets if a.get("kind") == "image"][:4 if target in ("ingredients", "native") else 6]
    who = []
    for k, a in enumerate(pictures, 1):
        label = a.get("label") or f"picture {k}"
        if a.get("appearance") or a.get("summary"):
            look = (a.get("appearance") or a.get("summary") or "").strip().rstrip(".") + "."
            who.append(f"Picture {k} is {label}: {look} Call it by 2 to 6 words of that look "
                       f"(\"the ... from picture {k}\").")
        else:
            who.append(f"Picture {k} is {label} (a place, a thing or a look to use as it is).")
    if who and target in ("ingredients", "native"):
        lines.append("(" + " ".join(who) + ")")
    elif who and target == "i2v":
        lines.append("(The video starts from picture 1" + (f", {pictures[0].get('label')}" if pictures[0].get("label") else "") + ".)")
    shots = [CAMERA[c] for c in camera if c in CAMERA]
    if shots:
        lines.append("(Camera: " + ", ".join(shots) + ".)")
    styles = sorted({a.get("style", "").strip() for a in pictures if a.get("style")})
    if styles:
        lines.append(f"(Style: {styles[0]}.)")
    return "\n\n".join(lines)

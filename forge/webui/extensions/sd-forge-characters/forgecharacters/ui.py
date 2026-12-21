"""The Characters tab: create (words or a reference picture -> character -> sheet) on the left; the main view, the
library and every send are the page's (javascript/characters-app.js, forgecharacters/api.py); the Storyboard sub-tab."""

import html
import json
import os
import random
import re
import shutil
import time

import gradio as gr

from . import BUILTIN_TEMPLATE, LIBRARY_DIR, WEBUI_DIR, engines, library, model3d, parts, sheet, writer

WORK_DIR = os.path.join(LIBRARY_DIR, "_work")  # sheets drawn but not saved yet (cleared at each Create)


def status(kind, text):
    color = {"ok": "#22c55e", "error": "#ef4444", "busy": "#f59e0b"}.get(kind, "#9ca3af")
    stage = "busy" if kind == "busy" else "done"  # the page shows the frog over the view while "busy"
    return (f'<div class="ch-status" data-stage="{stage}" data-label="{html.escape(text)}" '
            f'style="border-inline-start:4px solid {color}">{html.escape(text).replace(chr(10), "<br>")}</div>')


# ---------------------------------------------------------------------- create

def status_job(job):
    """The status line while a job runs, with what the frog over the view shows (data-*)."""
    pct = int(job.share() * 100)
    left = engines.clock(job.left())
    text = f"{job.label} · {pct}%" + (f" · about {left} left" if left else "")
    return (f'<div class="ch-status" data-stage="busy" data-pct="{pct}" data-left="{html.escape(left)}" '
            f'data-label="{html.escape(job.label)}" style="border-inline-start:4px solid #f59e0b">'
            f'{html.escape(text)}</div>')


CURRENT = {"job": None}


def stop():
    job = CURRENT.get("job")
    if job is not None:
        job.cancel.set()
        job.label = "Stopping…"
    return status("busy", "Stopping…") if job is not None else status("", "Nothing is running.")


def run_job(job, work):
    """Runs `work()` in a thread; yields while it works (the tab's loop updates the frog every second). The
    result or the error is in the returned dict when the loop ends."""
    import threading
    out = {}

    def target():
        try:
            out["result"] = work()
        except Exception as e:  # noqa: BLE001 - shown in the tab
            out["error"] = e

    CURRENT["job"] = job
    thread = threading.Thread(target=target, name="characters-job", daemon=True)
    thread.start()
    try:
        while thread.is_alive():
            if job.watch:
                try:
                    job.watch()
                except Exception:
                    pass
            yield out
            thread.join(1.0)
    finally:
        if thread.is_alive():  # the page went away mid-job: stop the work before Forge's queue is let go
            job.cancel.set()
            thread.join()
        CURRENT["job"] = None
    yield out


def _results_json(made):
    from . import api
    sheets = []
    for m in made:
        item = dict(m, url=api.url_of(m["path"]))
        item["views"] = api.views_json(parts.folder_of(m["path"]))
        sheets.append(item)
    return json.dumps({"nonce": time.time(), "sheets": sheets}, ensure_ascii=False)


def _paths(files):
    """Paths of gr.File's uploads (temp file objects or plain paths)."""
    out = []
    for f in files or []:
        p = getattr(f, "name", None) or (f.get("name") if isinstance(f, dict) else f)
        if p and os.path.isfile(p):
            out.append(p)
    return out


def _pil(path):
    from PIL import Image
    with Image.open(path) as im:
        return im.convert("RGB")


def create(text, reference, template, count, seed, sheet_text_value, more=None, folder="", how_many=4, keep_turns=True,
           model=None, upscale=None, views=None):
    """Generator: (character box, status, sheets for the page). The page's main view shows the sheets drawn, with
    the frog over it while they are drawn. `more` (uploads) and `folder` add pictures of the character: the best
    `how_many` of them all are picked (refs.py) and all go to the model, so the face comes out exact rather than
    alike. `model`: FLUX 3 Klein or Ideogram 4.6; `upscale`: the HD views made of each sheet (parts.py), `views`
    the single-view templates drawn for "Drawn views"."""
    keep = gr.update()
    text = (text or "").strip()
    from . import refs
    folders = refs.folders_in(folder)
    for f in folders:
        if not os.path.isdir(f):
            yield keep, status("error", f"There is no folder {f}"), keep
            return
    candidates = ([reference] if reference else []) + _paths(more) + [p for f in folders for p in refs.pictures_in(f)]
    if not reference and candidates:
        reference = candidates[0]
    if not text and not reference:
        yield keep, status("error", "Describe the character (any language), or give a reference picture."), keep
        return
    ready = engines.available()
    model = model if model in engines.MODELS else (ready[0] if ready else engines.KLEIN)
    if model not in ready:
        other = [m for m in ready if m != model]
        yield keep, status("error", f"{model} is not installed here." +
                           (f" Choose {other[0]} above." if other else
                            " Get it with ⬇ Models, beside the checkpoint at the top of the page.")), keep
        return
    upscale = upscale if upscale in parts.MODES else parts.HD
    views = [v for v in (views or []) if parts.view_templates([v])] or [v["label"] for v in parts.view_templates()]
    sheet.save_settings(model=model, upscale=upscale, views=views)
    template = template or sheet.default_template()
    idea = text  # the user's own words, kept with the character
    character = sheet.parse_character(text)
    if character is None and not text:
        # only a picture: the writer cannot see it, so the picture itself is the character
        character = dict(sheet.FROM_REFERENCE)
        text = json.dumps(character, ensure_ascii=False, indent=1)
    if character is None:
        yield keep, status("busy", "The prompt writer is writing the character…"), keep
        try:
            answer = writer.write(text, "ch_character")
        except writer.WriterError as e:
            yield keep, status("error", str(e)), keep
            return
        character = sheet.parse_character(answer.get("prompt", ""))
        if character is None:
            yield keep, status("error", "The writer gave no usable character. Press Create again, or write it in "
                                        "English."), keep
            return
        text = json.dumps(character, ensure_ascii=False, indent=1)
    count = max(1, min(4, int(count or 1)))
    first = int(seed) if seed is not None and int(seed) >= 0 else random.randint(0, 2 ** 31 - 1)
    shutil.rmtree(WORK_DIR, ignore_errors=True)
    os.makedirs(WORK_DIR, exist_ok=True)
    made = []
    from modules.call_queue import queue_lock
    yield text, status("busy", "Waiting for Forge to be free…"), keep
    with queue_lock:
        pictures = [reference] if reference else []
        note = ""
        if len(candidates) > 1:
            # the best pictures of the character, by its face (a few seconds on the card; then it is let go)
            want = max(1, min(4, int(how_many or 4)))
            yield keep, status("busy", f"Choosing the best {want} of {len(candidates)} pictures of the character "
                                       "(the face, how sharp, how turned, a calm mouth)…"), keep
            try:
                pics, chosen = refs.references(candidates, want, lambda i, n: None)
            finally:
                refs.release()
            if not pics:
                yield keep, status("error", "No face was found in those pictures."), keep
                return
            pictures = []
            for k, pic in enumerate(pics):
                path = os.path.join(WORK_DIR, f"reference-{k + 1}.png")
                pic.save(path)
                pictures.append(path)
            note = (f" From {len(candidates)} pictures: " +
                    ", ".join(os.path.basename(c["path"]) for c in chosen) + ".")
        # the template's boxes (for Ideogram's caption); `views` stays the single views chosen for "Drawn views"
        # (one name held both until 2026-12-21: every Create with Drawn views stopped on TypeError: unhashable dict)
        boxes = parts.layout(template)
        builtin = parts.is_builtin(template)
        size = sheet.fit16(*_pil(template).size)
        if model == engines.KLEIN:
            from modules import shared
            glue = engines.klein_glue()
            loaded = bool(glue and glue.active(shared.sd_model))
            prompt = sheet.compose(character, len(pictures) if pictures else False, sheet_text_value,
                                   keep_turns=keep_turns is not False)
            stages = [("klein_load", 0 if loaded else parts.SECONDS["klein_load"])]
            stages += [(f"sheet{k}", 45 + 8 * len(pictures)) for k in range(count)]
            stages += parts.plan(count, upscale, klein_loaded=True, model=model, views=views)
        else:
            edit = not builtin
            caption = (sheet.ideogram_instruction(character, len(pictures[:4])) if edit
                       else sheet.ideogram_caption(character, boxes, len(pictures[:5])))
            prompt = json.dumps(caption, ensure_ascii=False, indent=1)
            stages = [("ideogram", 45 + 38 * count)] + parts.plan(count, upscale, klein_loaded=False, model=model,
                                                                  views=views)
        job = engines.Job(stages)

        def keep_sheet(k, picture):
            path = os.path.join(WORK_DIR, f"sheet-{first + k}.png")
            picture.save(path)
            made.append({"path": path, "seed": first + k, "prompt": prompt, "character": character, "model": model,
                         "idea": idea if sheet.parse_character(idea) is None else "", "template": template,
                         "reference": pictures[0] if pictures else None, "references": pictures[1:]})

        def views_of_all(klein=None):
            for k, m in enumerate(list(made)):
                m["views_ready"] = parts.make_views(m["path"], template, upscale, job, character, k, klein)

        def drawn_of_all(klein=None):
            for k, m in enumerate(list(made)):
                m["views_ready"] = parts.draw_views(m["path"], template, job, character, k, model, pictures, views,
                                                    seed=m["seed"], klein=klein)

        def work():
            if model == engines.KLEIN:
                job.stage("klein_load", "Loading FLUX 3 Klein…")
                with engines.klein() as (glue, engine):
                    refs_ = [_pil(template)] + [_pil(p) for p in pictures]
                    for k in range(count):
                        job.stage(f"sheet{k}", f"FLUX 3 Klein draws sheet {k + 1} of {count}")
                        keep_sheet(k, engines.klein_draw(glue, engine, prompt, refs_, size[0], size[1], first + k,
                                                         job, on_step=job.part))
                    if upscale == parts.DRAWN:
                        drawn_of_all((glue, engine))
                    elif upscale != parts.OFF:
                        engine.offload_all()
                        views_of_all((glue, engine) if upscale == parts.DETAIL else None)
                return
            job.stage("ideogram", "Ideogram 4.6 is starting…")
            refs_ = ([_pil(template)] + [_pil(p) for p in pictures[:4]]) if not builtin else [_pil(p) for p in pictures[:5]]
            for k, picture in enumerate(engines.ideogram_draw(caption, refs_, size[0], size[1], first, count, job,
                                                              edit=not builtin)):
                keep_sheet(k, picture)
            if upscale == parts.DRAWN:
                drawn_of_all(None)
            elif upscale != parts.OFF:
                if upscale == parts.DETAIL and engines.klein_glue() is not None:
                    job.stage("klein_detail_load", "Loading FLUX 3 Klein for the new detail…")
                    with engines.klein() as kl:
                        views_of_all(kl)
                else:
                    views_of_all(None)

        shown = 0
        for out in run_job(job, work):
            if "error" in out or "result" in out:
                break
            if len(made) != shown or any(m.get("views_ready") and not m.get("views_shown") for m in made):
                shown = len(made)
                for m in made:
                    m["views_shown"] = bool(m.get("views_ready"))
                yield keep, status_job(job), _results_json(made)
            else:
                yield keep, status_job(job), keep
    for m in made:
        m.pop("views_ready", None)
        m.pop("views_shown", None)
    error = out.get("error")
    if isinstance(error, engines.Stopped):
        yield keep, status("", f"Stopped. {len(made)} sheet{'s' if len(made) != 1 else ''} drawn."), _results_json(made)
        return
    if error is not None:
        yield keep, status("error", f"Drawing failed: {type(error).__name__}: {error}"), _results_json(made)
        return
    took = engines.clock(time.time() - job.started)
    yield (keep, status("ok", f"{len(made)} sheet{'s' if len(made) > 1 else ''} drawn by {model} in {took}"
                              f"{' with drawn views' if upscale == parts.DRAWN else ' with HD views' if upscale != parts.OFF else ''}"
                              f": choose one on the right, name it "
                              f"and save it.{note}"), _results_json(made))


def make_views_for(target, mode, model=None, views=None):
    """Generator: (status, views for the page). The HD views of the sheet shown on the right: a saved character
    ({"id"}) or a sheet just drawn ({"work"}). "Drawn views" are drawn by `model` (the tab's choice), `views` the
    single-view templates."""
    keep = gr.update()
    try:
        target = json.loads(target or "{}")
    except ValueError:
        target = {}
    mode = target.get("mode") or mode  # the page's "✨ Add new detail" asks for it whatever the choice on the left
    mode = mode if mode in (parts.HD, parts.DETAIL, parts.DRAWN) else parts.HD
    photos, seed = [], 0
    if target.get("id"):
        c = library.load(LIBRARY_DIR, target["id"])
        if c is None:
            yield status("error", "Choose a character first."), keep
            return
        sheet_path, template, character = c["sheet"], c.get("template_path") or BUILTIN_TEMPLATE, c.get("character", {})
        photos = [p for p in [c.get("reference_path")] + list(c.get("references_paths") or []) if p]
        seed = int(c.get("seed") or 0)
    else:
        sheet_path = os.path.realpath(str(target.get("work") or ""))
        if not sheet_path.startswith(os.path.realpath(WORK_DIR)) or not os.path.isfile(sheet_path):
            yield status("error", "This sheet is no longer there: draw it again."), keep
            return
        template, character = target.get("template") or BUILTIN_TEMPLATE, target.get("character") or {}
        photos = [p for p in [target.get("reference")] + list(target.get("references") or [])
                  if isinstance(p, str) and os.path.isfile(p)]
        seed = int(re.sub(r"\D", "", os.path.basename(sheet_path)) or 0) % 2 ** 31
    if mode == parts.DRAWN:
        yield from _draw_views_for(target, sheet_path, template, character, photos, model, views, seed)
        return
    detail = mode == parts.DETAIL and engines.klein_glue() is not None
    from modules import shared
    glue = engines.klein_glue()
    loaded = bool(glue and glue.active(shared.sd_model))
    job = engines.Job(parts.plan(1, mode if detail else parts.HD, klein_loaded=loaded))
    from modules.call_queue import queue_lock
    yield status("busy", "Waiting for Forge to be free…"), keep
    with queue_lock:
        def work():
            if detail:
                job.stage("klein_detail_load", "Loading FLUX 3 Klein for the new detail…")
                with engines.klein() as kl:
                    return parts.make_views(sheet_path, template, mode, job, character, 0, kl)
            return parts.make_views(sheet_path, template, parts.HD, job, character, 0, None)

        for out in run_job(job, work):
            if "error" in out or "result" in out:
                break
            yield status_job(job), keep
    error = out.get("error")
    if error is not None:
        yield (status("" if isinstance(error, engines.Stopped) else "error",
                      "Stopped." if isinstance(error, engines.Stopped) else f"The HD views failed: {error}"), keep)
        return
    from . import api
    payload = dict(api.views_json(parts.folder_of(sheet_path)) or {}, nonce=time.time(), target=target)
    yield (status("ok", f"{len(out['result']['views'])} HD views made in {engines.clock(time.time() - job.started)}: "
                        "◀ ▶ on the picture goes through them."), json.dumps(payload, ensure_ascii=False))


def _draw_views_for(target, sheet_path, template, character, photos, model, views, seed=0):
    """make_views_for's "Drawn views": each chosen view drawn on its own by `model`."""
    keep = gr.update()
    ready = engines.available()
    model = model if model in ready else (ready[0] if ready else None)
    if model is None:
        yield status("error", "The views are drawn by FLUX 3 Klein or Ideogram 4.6. Get one with ⬇ Models, beside the "
                              "checkpoint at the top of the page."), keep
        return
    views = [v for v in (views or []) if parts.view_templates([v])] or [v["label"] for v in parts.view_templates()]
    from modules import shared
    glue = engines.klein_glue()
    loaded = bool(glue and glue.active(shared.sd_model))
    job = engines.Job(parts.plan(1, parts.DRAWN, klein_loaded=loaded, model=model, views=views))
    from modules.call_queue import queue_lock
    yield status("busy", "Waiting for Forge to be free…"), keep
    with queue_lock:
        def work():
            if model == engines.KLEIN:
                job.stage("klein_views_load", "Loading FLUX 3 Klein…")
                with engines.klein() as kl:
                    return parts.draw_views(sheet_path, template, job, character, 0, model, photos, views, seed,
                                            klein=kl)
            return parts.draw_views(sheet_path, template, job, character, 0, model, photos, views, seed)

        for out in run_job(job, work):
            if "error" in out or "result" in out:
                break
            yield status_job(job), keep
    error = out.get("error")
    if error is not None:
        yield (status("" if isinstance(error, engines.Stopped) else "error",
                      "Stopped." if isinstance(error, engines.Stopped) else f"Drawing the views failed: {error}"), keep)
        return
    from . import api
    payload = dict(api.views_json(parts.folder_of(sheet_path)) or {}, nonce=time.time(), target=target)
    n = len(out["result"]["views"])
    yield (status("ok", f"{n} view{'s' if n > 1 else ''} drawn by {model} in "
                        f"{engines.clock(time.time() - job.started)}: ◀ ▶ on the picture goes through them."),
           json.dumps(payload, ensure_ascii=False))


# ---------------------------------------------------------------------- library

def select_character(cid):
    """The 3D model of the character the page chose (or nothing)."""
    c = library.load(LIBRARY_DIR, cid) if cid else None
    return model_path(c) if c else None


def model_path(c):
    """The character's 3D model file, or None."""
    record = c.get("model3d") if c else None
    path = os.path.join(c["folder"], record.get("file") or model3d.MODEL_FILE) if record else None
    return path if path and os.path.isfile(path) else None


# ---------------------------------------------------------------------- 3D

def make_model(cid, detail):
    """Generator: (status, 3D model). Hunyuan3D-2 (Simulation 360's) makes the model of the sheet's front view."""
    keep = gr.update()
    if not cid:
        yield status("error", "Choose a character in the library first."), keep
        return
    ok, why = model3d.available()
    if not ok:
        yield status("error", why), keep
        return
    progress = {"stage": "starting", "share": 0.0}
    result, failure = [], []

    def work():
        try:
            result.append(model3d.make(cid, detail, lambda stage, share: progress.update(stage=stage, share=share)))
        except Exception as e:  # noqa: BLE001 - shown in the tab
            failure.append(e)

    import threading
    thread = threading.Thread(target=work, name="characters-3d-ui", daemon=True)
    thread.start()
    started = time.time()
    while thread.is_alive():
        share = progress.get("share") or 0.0
        yield (status("busy", f"3D model: {progress.get('stage') or '…'} · {int(share * 100)}% · "
                              f"{int(time.time() - started)} s (about three minutes)"), keep)
        thread.join(2.0)
    if failure:
        yield status("error", f"The 3D model could not be made: {failure[0]}"), keep
        return
    facts = result[0].get("facts") or {}
    c = library.load(LIBRARY_DIR, cid)
    yield (status("ok", f"3D model made: {facts.get('triangles', '?')} triangles in {facts.get('seconds', '?')} s. "
                        "🌍 sends it to Simulation 360."), model_path(c))


def send_to_sim360(cid):
    """(payload for the page, status): the model as a kept object of Simulation 360."""
    if not cid:
        return "", status("error", "Choose a character in the library first.")
    try:
        kept = model3d.keep_in_sim360(cid)
    except model3d.ModelError as e:
        return "", status("error", str(e))
    return (json.dumps(dict(kept, nonce=time.time())),
            status("ok", "Sent to Simulation 360 → Plain shapes and my objects."))


def edit_character(cid):
    """The saved character back in the create column, to draw new versions of it."""
    keep = gr.update()
    c = library.load(LIBRARY_DIR, cid) if cid else None
    if c is None:
        return keep, keep, keep, status("error", "Choose a character first.")
    return (json.dumps(c.get("character", {}), ensure_ascii=False, indent=1), c.get("reference_path"),
            c.get("template_path") or sheet.default_template(),
            status("ok", f"{c.get('name', '')} is in the box: change it if you like and press Create."))


# ---------------------------------------------------------------------- templates and sheet text

def use_template_by_default(template):
    if not template:
        return status("error", "Put a template picture in the box first."), gr.update()
    folder = os.path.join(LIBRARY_DIR, library.TEMPLATES)
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"template-{time.strftime('%Y%m%d-%H%M%S')}.png")
    library._copy_png(template, dest)
    sheet.save_settings(template=dest)
    return status("ok", "This template is now the default."), gr.update(value=dest)


def builtin_template():
    sheet.save_settings(template=None)
    return status("ok", "Back to the built-in pose template."), gr.update(value=BUILTIN_TEMPLATE)


def save_sheet_text(text):
    if "{appearance}" not in (text or ""):
        return status("error", "The sheet prompt needs {appearance} where the character goes.")
    sheet.save_settings(sheet_text=text)
    return status("ok", "Sheet prompt saved.")


def reset_sheet_text():
    sheet.save_settings(sheet_text=None)
    return status("ok", "Sheet prompt back to the built-in one."), gr.update(value=sheet.DEFAULT_TEXT)


# ---------------------------------------------------------------------- the tab

INTRO = ("Describe a character in any language, or give a picture of it: the model draws a consistent character "
         "sheet over the pose template. It shows on the right; save it, and send it anywhere from there.")
MODEL_INFO = ("FLUX 3 Klein follows the pose template's skeletons closely and keeps a real person's face from "
              "photos. Ideogram 4.6 turns every head to its own angle and draws clean, even sheets. Either one "
              "works whatever checkpoint is selected at the top of the page.")
HD_INFO = ("HD: the whole sheet twice as large, and every view in it (front, side, back, each head, the "
           "close-up) cut out and enlarged by NVIDIA RTX Video Super Resolution (R-ESRGAN without an RTX card), about a "
           "minute a sheet. HD + new detail: FLUX 3 Klein then "
           "draws each view again over its enlarged self, for real detail in the face and the clothes (about seven"
           " minutes a sheet). Drawn views: every view chosen below drawn on its own at full size by the model "
           "chosen above, from a pose template with a single skeleton, the sheet showing it the character: real "
           "detail in every view (FLUX 3 Klein about 1:45 a view, Ideogram 4.6 about a minute).")


def remembered_model():
    """The model last drawn with (read at every page load, not once when Forge starts)."""
    ready = engines.available()
    saved = sheet.settings().get("model")
    return saved if saved in ready else (ready[0] if ready else engines.KLEIN)


def remembered_upscale():
    saved = sheet.settings().get("upscale")
    return saved if saved in parts.MODES else parts.DRAWN


def remembered_views():
    """The views last chosen for "Drawn views" (all of them at first)."""
    labels = [v["label"] for v in parts.view_templates()]
    saved = [v for v in sheet.settings().get("views") or [] if v in labels]
    return saved or labels


def build():
    with gr.Blocks(analytics_enabled=False) as tab:
        with gr.Tabs(elem_id="ch_tabs"):
            with gr.TabItem("🎭 Characters", id="characters", elem_id="ch_tab_characters"):
                with gr.Row(elem_id="ch_main"):
                    with gr.Column(scale=4, elem_id="ch_create_col"):
                        gr.Markdown(INTRO, elem_classes=["ch-intro"])
                        with gr.Group(elem_id="ch_model_box"):
                            model = gr.Radio(list(engines.MODELS), value=remembered_model, label="Drawn by",
                                             elem_id="ch_model")
                            gr.Markdown(MODEL_INFO, elem_classes=["ch-note"])
                            # sd-forge-models fills it while neither of the two is installed
                            gr.HTML('<div class="fm-card" data-group="flux3" data-unless="ideogram" '
                                    'data-why="It draws the characters and their sheets."></div>')
                        character = gr.Textbox(label="The character: who you want, in any language (🌐 writes it as a "
                                                     "character; Create does it too)", lines=6, elem_id="ch_character")
                        with gr.Row(elem_id="ch_pictures_row"):
                            reference = gr.Image(label="Picture of the character (optional)",
                                                 type="filepath", height=200, elem_id="ch_reference")
                            template = gr.Image(value=sheet.default_template(), type="filepath", height=200,
                                                label="Pose template (the sheet's layout)", elem_id="ch_template")
                        with gr.Accordion("📸 More pictures of the character: the face comes out exact", open=False,
                                          elem_id="ch_more_refs"):
                            gr.Markdown("A few photos or frames of the same character (different angles help). The "
                                        "best are picked by the face: sharp, large, a calm mouth, spread over the "
                                        "ways the head turns, other people left out. All of them go to the model with "
                                        "the pose template.", elem_classes=["ch-note"])
                            more = gr.File(label="Pictures of the character", file_count="multiple",
                                           file_types=["image"], elem_id="ch_more_files")
                            folder = gr.Textbox(label="Or folders of pictures, one per line (for example a LoRA's "
                                                      "training pictures, the frames of a video, a few side views)",
                                                elem_id="ch_more_folder", lines=2, max_lines=4,
                                                placeholder=r"C:\...\my character")
                            how_many = gr.Slider(1, 4, value=4, step=1, label="Pictures of the character to send "
                                                                              "(more: exact, a little slower)",
                                                 elem_id="ch_more_count")
                            keep_turns = gr.Checkbox(value=True, elem_id="ch_keep_turns",
                                                     label="Keep the pose sheet's head turns (off: the face comes "
                                                           "first, and the heads turn toward the front when the "
                                                           "pictures are all frontal)")
                        with gr.Group(elem_id="ch_draw_box"):
                            with gr.Row():
                                count = gr.Slider(1, 4, value=1, step=1, label="Sheets to draw (choose the best)",
                                                  elem_id="ch_count")
                                seed = gr.Number(value=-1, precision=0, label="Seed (-1: random)", elem_id="ch_seed")
                            upscale = gr.Radio(list(parts.MODES), value=remembered_upscale, label="HD views of every sheet",
                                               elem_id="ch_upscale")
                            views_pick = gr.CheckboxGroup([v["label"] for v in parts.view_templates()],
                                                          value=remembered_views, elem_id="ch_views_pick",
                                                          label="Views to draw (Drawn views)")
                            gr.Markdown(HD_INFO, elem_classes=["ch-note"])
                        with gr.Accordion("Advanced: the template and the sheet prompt", open=False,
                                          elem_id="ch_advanced"):
                            with gr.Row():
                                template_default = gr.Button("Make this template the default", size="sm")
                                template_builtin = gr.Button("Back to the built-in template", size="sm")
                            sheet_text = gr.Textbox(value=sheet.sheet_text(), lines=10, elem_id="ch_sheet_text",
                                                    label="FLUX 3 Klein's prompt around the character: {appearance}, "
                                                          "{style}, {avoid}, {reference} are filled in (Ideogram "
                                                          "writes its own caption)")
                            with gr.Row():
                                sheet_text_save = gr.Button("Save the sheet prompt", size="sm")
                                sheet_text_reset = gr.Button("Built-in sheet prompt", size="sm")
                        with gr.Row(elem_id="ch_go_row"):
                            create_btn = gr.Button("✨ Create the character sheet", variant="primary", elem_id="ch_create")
                            stop_btn = gr.Button("⏹ Stop", variant="stop", elem_id="ch_stop")
                        info = gr.HTML(status("", "Ready"), elem_id="ch_info")
                        with gr.Accordion("🧊 A 3D model of the chosen character", open=False, elem_id="ch_3d"):
                            with gr.Row():
                                detail = gr.Dropdown(list(model3d.DETAIL), value="Fine", label="Detail of the shape",
                                                     elem_id="ch_model_detail")
                                make_model_btn = gr.Button("🧊 Make a 3D model", elem_id="ch_make_model")
                                sim_btn = gr.Button("🌍", elem_id="ch_to_sim360", min_width=48)
                            model_view = gr.Model3D(label="3D model", height=360, elem_id="ch_model3d", interactive=False)
                    with gr.Column(scale=6, elem_id="ch_view_col"):
                        gr.HTML('<div id="ch_app" class="ch-app"></div>')
                # the page's side: what it chose and asked for (hidden boxes + buttons, A1111's pattern)
                results_json = gr.Textbox(elem_id="ch_results_json", elem_classes=["ch-hidden"], show_label=False)
                selected = gr.Textbox(elem_id="ch_selected", elem_classes=["ch-hidden"], show_label=False)
                sel_go = gr.Button(elem_id="ch_sel_go", elem_classes=["ch-hidden"])
                edit_go = gr.Button(elem_id="ch_edit_go", elem_classes=["ch-hidden"])
                sim_payload = gr.Textbox(elem_id="ch_sim_payload", elem_classes=["ch-hidden"], show_label=False)
                views_target = gr.Textbox(elem_id="ch_views_target", elem_classes=["ch-hidden"], show_label=False)
                views_go = gr.Button(elem_id="ch_views_go", elem_classes=["ch-hidden"])
                views_json = gr.Textbox(elem_id="ch_views_json", elem_classes=["ch-hidden"], show_label=False)
            with gr.TabItem("🎬 Storyboard", id="board", elem_id="ch_tab_board"):
                gr.HTML('<div id="ch_board" class="ch-board"></div>')

        create_btn.click(create, inputs=[character, reference, template, count, seed, sheet_text, more, folder, how_many,
                                         keep_turns, model, upscale, views_pick],
                         outputs=[character, info, results_json])
        stop_btn.click(stop, outputs=[info], queue=False)
        views_go.click(make_views_for, inputs=[views_target, upscale, model, views_pick], outputs=[info, views_json])
        sel_go.click(select_character, inputs=[selected], outputs=[model_view])
        edit_go.click(edit_character, inputs=[selected], outputs=[character, reference, template, info])
        make_model_btn.click(make_model, inputs=[selected, detail], outputs=[info, model_view])
        sim_btn.click(send_to_sim360, inputs=[selected], outputs=[sim_payload, info]).then(
            None, inputs=[sim_payload], outputs=None, _js="charactersSendToSim360")
        template_default.click(use_template_by_default, inputs=[template], outputs=[info, template])
        template_builtin.click(builtin_template, outputs=[info, template])
        sheet_text_save.click(save_sheet_text, inputs=[sheet_text], outputs=[info])
        sheet_text_reset.click(reset_sheet_text, outputs=[info, sheet_text])
    return tab

"""The Characters tab: create (words or a reference picture -> character -> sheet) on the left; the main view, the
library and every send are the page's (javascript/characters-app.js, forgecharacters/api.py); the Storyboard sub-tab."""

import html
import json
import os
import random
import shutil
import time

import gradio as gr

from . import BUILTIN_TEMPLATE, LIBRARY_DIR, WEBUI_DIR, library, model3d, sheet, writer

WORK_DIR = os.path.join(LIBRARY_DIR, "_work")  # sheets drawn but not saved yet (cleared at each Create)


def status(kind, text):
    color = {"ok": "#22c55e", "error": "#ef4444", "busy": "#f59e0b"}.get(kind, "#9ca3af")
    return (f'<div class="ch-status" style="border-inline-start:4px solid {color}">'
            f'{html.escape(text).replace(chr(10), "<br>")}</div>')


# ---------------------------------------------------------------------- create

def _results_json(made):
    from . import api
    return json.dumps({"nonce": time.time(), "sheets": [dict(m, url=api.url_of(m["path"])) for m in made]},
                      ensure_ascii=False)


def _paths(files):
    """Paths of gr.File's uploads (temp file objects or plain paths)."""
    out = []
    for f in files or []:
        p = getattr(f, "name", None) or (f.get("name") if isinstance(f, dict) else f)
        if p and os.path.isfile(p):
            out.append(p)
    return out


def create(text, reference, template, count, seed, sheet_text_value, more=None, folder="", how_many=4, keep_turns=True):
    """Generator: (character box, status, sheets for the page). The page's main view shows the sheets drawn.
    `more` (uploads) and `folder` add pictures of the character: the best `how_many` of them all are picked
    (refs.py) and all go to FLUX 3, so the face comes out exact rather than alike."""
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
    if sheet.flux3_glue() is None:
        yield (text, status("error", "Select FLUX 3 Klein at the top of the page: it draws the character sheets. "
                                     "The character is written above; press Create again after selecting it."), keep)
        return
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
            seen = {"n": 0}
            state = []

            def progress(i, n):
                seen["n"] = n

            yield keep, status("busy", f"Choosing the best {want} of {len(candidates)} pictures of the character "
                                       "(the face, how sharp, how turned, a calm mouth)…"), keep
            try:
                pics, chosen = refs.references(candidates, want, progress)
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
            state.append(note)
        prompt = sheet.compose(character, len(pictures) if pictures else False, sheet_text_value,
                               keep_turns=keep_turns is not False)
        for k in range(count):
            yield keep, status("busy", f"FLUX 3 Klein draws sheet {k + 1} of {count} with {len(pictures)} "
                                       f"picture{'s' if len(pictures) != 1 else ''} of the character "
                                       f"(about a minute or two each).{note}"), keep
            try:
                picture = sheet.draw(prompt, template, pictures, first + k)
            except Exception as e:  # noqa: BLE001 - shown in the tab
                yield keep, status("error", f"Drawing failed: {type(e).__name__}: {e}"), keep
                return
            path = os.path.join(WORK_DIR, f"sheet-{first + k}.png")
            picture.save(path)
            made.append({"path": path, "seed": first + k, "prompt": prompt, "character": character,
                         "idea": idea if sheet.parse_character(idea) is None else "", "template": template,
                         "reference": pictures[0] if pictures else None, "references": pictures[1:]})
            yield keep, keep, _results_json(made)
    yield (keep, status("ok", f"{len(made)} sheet{'s' if len(made) > 1 else ''} drawn: choose one on the right, name "
                              f"it and save it.{note}"), _results_json(made))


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

INTRO = ("Describe a character in any language, or give a reference picture: FLUX 3 Klein draws a consistent "
         "character sheet over the pose template. It shows on the right; save it, and send it anywhere from there. "
         "Needs FLUX 3 Klein selected at the top of the page.")


def build():
    with gr.Blocks(analytics_enabled=False) as tab:
        with gr.Tabs(elem_id="ch_tabs"):
            with gr.TabItem("🎭 Characters", id="characters", elem_id="ch_tab_characters"):
                with gr.Row(elem_id="ch_main"):
                    with gr.Column(scale=4, elem_id="ch_create_col"):
                        gr.Markdown(INTRO)
                        character = gr.Textbox(label="The character: who you want, in any language (🌐 writes it as a "
                                                     "character; Create does it too)", lines=7, elem_id="ch_character")
                        with gr.Row():
                            reference = gr.Image(label="Reference picture (optional): the character is made from it",
                                                 type="filepath", height=220, elem_id="ch_reference")
                            template = gr.Image(value=sheet.default_template(), type="filepath", height=220,
                                                label="Pose template (the sheet's layout)", elem_id="ch_template")
                        with gr.Accordion("📸 More pictures of the character: the face comes out exact", open=False,
                                          elem_id="ch_more_refs"):
                            gr.Markdown("A few photos or frames of the same character (different angles help). The "
                                        "best are picked by the face: sharp, large, a calm mouth, spread over the "
                                        "ways the head turns, other people left out. All of them go to FLUX 3 with the "
                                        "pose template.", elem_classes=["ch-note"])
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
                        with gr.Row():
                            template_default = gr.Button("Make this template the default", size="sm")
                            template_builtin = gr.Button("Back to the built-in template", size="sm")
                        with gr.Row():
                            count = gr.Slider(1, 4, value=1, step=1, label="Sheets to draw (choose the best)")
                            seed = gr.Number(value=-1, precision=0, label="Seed of the sheet (-1: random)")
                        with gr.Accordion("Sheet prompt (advanced)", open=False):
                            sheet_text = gr.Textbox(value=sheet.sheet_text(), lines=10, elem_id="ch_sheet_text",
                                                    label="The prompt around the character: {appearance}, {style}, "
                                                          "{avoid}, {reference} are filled in")
                            with gr.Row():
                                sheet_text_save = gr.Button("Save the sheet prompt", size="sm")
                                sheet_text_reset = gr.Button("Built-in sheet prompt", size="sm")
                        create_btn = gr.Button("✨ Create the character sheet", variant="primary", elem_id="ch_create")
                        info = gr.HTML(status("", "Ready"), elem_id="ch_info")
                        with gr.Accordion("🧊 A 3D model of the chosen character", open=False, elem_id="ch_3d"):
                            with gr.Row():
                                detail = gr.Dropdown(list(model3d.DETAIL), value="Fine", label="Detail of the shape",
                                                     elem_id="ch_model_detail")
                                make_model_btn = gr.Button("🧊 Make a 3D model", elem_id="ch_make_model")
                                sim_btn = gr.Button("🌍", elem_id="ch_to_sim360", min_width=48)
                            model_view = gr.Model3D(label="3D model", height=360, elem_id="ch_model", interactive=False)
                    with gr.Column(scale=6, elem_id="ch_view_col"):
                        gr.HTML('<div id="ch_app" class="ch-app"></div>')
                # the page's side: what it chose and asked for (hidden boxes + buttons, A1111's pattern)
                results_json = gr.Textbox(elem_id="ch_results_json", elem_classes=["ch-hidden"], show_label=False)
                selected = gr.Textbox(elem_id="ch_selected", elem_classes=["ch-hidden"], show_label=False)
                sel_go = gr.Button(elem_id="ch_sel_go", elem_classes=["ch-hidden"])
                edit_go = gr.Button(elem_id="ch_edit_go", elem_classes=["ch-hidden"])
                sim_payload = gr.Textbox(elem_id="ch_sim_payload", elem_classes=["ch-hidden"], show_label=False)
            with gr.TabItem("🎬 Storyboard", id="board", elem_id="ch_tab_board"):
                gr.HTML('<div id="ch_board" class="ch-board"></div>')

        create_btn.click(create, inputs=[character, reference, template, count, seed, sheet_text, more, folder, how_many,
                                         keep_turns],
                         outputs=[character, info, results_json])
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

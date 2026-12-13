"""⬇ Models: the routes of the download window (javascript/forge-models.js).

The token goes in through POST /forge-models/token and never comes out: the window learns only whether there is one
and whose it is. It is kept where download-models.bat keeps it (<HF_HOME>/token) and is sent to huggingface.co only."""

import os
import sys
import threading

from fastapi import Body
from fastapi.responses import JSONResponse

EXT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if EXT_DIR not in sys.path:
    sys.path.insert(0, EXT_DIR)

from forgemodels import catalog, jobs  # noqa: E402
from modules import script_callbacks  # noqa: E402

_account = {"token": None, "name": None}
_lock = threading.Lock()


def token():
    return os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN") or catalog.engine().saved_token()


def lists_again(group_id):
    """New files in Forge's own lists, without a restart (the page then presses the 🔄 buttons)."""
    from modules import sd_models, sd_vae
    sd_models.list_models()
    sd_vae.refresh_vae_list()
    networks = sys.modules.get("networks")
    if networks is not None and any("/Lora/" in f["dest"] for f in catalog.files(group_id)):
        networks.list_available_networks()


QUEUE = jobs.Queue(token, lists_again)


def access(group_id):
    """May this token fetch the group? "" yes, "token" there is none or Hugging Face refuses it, "license" its account
    has not accepted the license yet, "network"."""
    url = catalog.gated_url(group_id)
    if not url:
        return ""
    code, name = catalog.engine().token_state(token(), url)
    if name:
        with _lock:
            _account.update(token=token(), name=name)
    return {0: "", 2: "token", 3: "license"}.get(code, "network")


def state():
    # the queue first, the files after it: a download that ends in between then still says "now", and the window asks
    # once more. The other way round it got "nothing runs" with the list from before the end, and kept showing that.
    queue = QUEUE.state()
    used = token()
    with _lock:
        name = _account["name"] if used and _account["token"] == used else None
    return {"groups": [catalog.view(g) for g in catalog.load()["groups"]], "free": catalog.free_bytes(),
            "token": {"saved": bool(used), "account": name, "file": catalog.engine().token_files()[0]},
            **queue}


def start(group_id):
    view = catalog.view(catalog.group(group_id))
    if view["installed"]:
        return {"ok": True}
    need = access(group_id)
    if need:
        return {"ok": False, "need": need}
    bytes_needed = view["left"] + view["runtime_bytes"]
    free = catalog.free_bytes()
    if bytes_needed + catalog.MARGIN > free:
        return {"ok": False, "need": "space", "bytes": bytes_needed + catalog.MARGIN, "free": free}
    QUEUE.start(group_id)
    return {"ok": True}


def save(new_token, group_id):
    """Keeps a token that Hugging Face accepts; also when the license is still missing, so it is pasted only once."""
    new_token = "".join((new_token or "").split())
    engine = catalog.engine()
    code, name = engine.token_state(new_token, catalog.gated_url(group_id) if group_id else None)
    if code in (0, 3):
        engine.save_token(new_token)
        if os.environ.get("HF_TOKEN"):  # this Forge was started with another one: the new one counts from now on
            os.environ["HF_TOKEN"] = new_token
        with _lock:
            _account.update(token=new_token, name=name)
    return {"ok": code == 0, "need": {0: "", 2: "token", 3: "license"}.get(code, "network")}


def forget():
    """Removes the token Forge Studio keeps. A login made with Hugging Face's own tool is not ours to remove."""
    path = catalog.engine().token_files()[0]
    if os.path.isfile(path):
        os.remove(path)
    with _lock:
        _account.update(token=None, name=None)


def on_app_started(_demo, app):
    def answer(work):
        try:
            return JSONResponse(work(), headers={"Cache-Control": "no-store"})
        except catalog.NoCatalog as e:
            return JSONResponse({"error": str(e)}, status_code=404)
        except KeyError as e:
            return JSONResponse({"error": f"There is no model group {e}"}, status_code=404)

    @app.get("/forge-models/state")
    def models_state():
        return answer(state)

    @app.post("/forge-models/start")
    def models_start(data: dict = Body(...)):
        return answer(lambda: {**start(str(data.get("group"))), "state": state()})

    @app.post("/forge-models/stop")
    def models_stop(data: dict = Body(...)):
        QUEUE.stop(str(data.get("group")))
        return answer(lambda: {"ok": True, "state": state()})

    @app.post("/forge-models/token")
    def models_token(data: dict = Body(...)):
        return answer(lambda: {**save(data.get("token"), data.get("group")), "state": state()})

    @app.post("/forge-models/forget")
    def models_forget():
        forget()
        return answer(lambda: {"ok": True, "state": state()})


script_callbacks.on_app_started(on_app_started)

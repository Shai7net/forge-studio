"""One isolated subprocess per generation; exiting releases every CUDA allocation."""

from dataclasses import asdict
import json
import os
from pathlib import Path
import secrets
import subprocess
import threading
import uuid

from . import EXT_DIR, HOME_DIR, python_executable
from . import childguard, models


class Cancelled(RuntimeError):
    pass


class Runner:
    def __init__(self):
        self.lock = threading.Lock()
        self.cancel_event = threading.Event()
        self.process = None
        self.current_job = None
        self.last = {"stage": "idle"}

    def status(self):
        if self.current_job is not None:
            try:
                return json.loads((self.current_job / "progress.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {"stage": "starting"}
        return dict(self.last)

    def cancel(self):
        if not self.lock.locked():
            return {"cancelled": False, "stage": "idle"}
        self.cancel_event.set()
        return {"cancelled": True}

    def run(self, request, references=(), mask=None, loras=(), on_progress=None, items=None):
        """`items`: [{prompt, width, height}], several pictures with their own prompts and sizes in this one job
        (the model loads once): the request's prompt and size are then not used."""
        request = request.validated(references, mask)
        components = models.components()
        if not models.status()["runtime_installed"]:
            raise RuntimeError("Install/verify the Ideogram 4.6 runtime from the lower panel")
        if not self.lock.acquire(blocking=False):
            raise RuntimeError("An Ideogram 4.6 job is already running")
        self.cancel_event.clear()
        jobdir = HOME_DIR / "jobs" / uuid.uuid4().hex
        logpath = HOME_DIR / "logs" / f"{jobdir.name}.log"
        try:
            jobdir.mkdir(parents=True, exist_ok=False)
            logpath.parent.mkdir(parents=True, exist_ok=True)
            self.current_job = jobdir
            seed = secrets.randbelow(2**32) if request.seed == -1 else int(request.seed)
            ref_paths = []
            for index, image in enumerate(references):
                path = jobdir / f"reference-{index + 1}.png"
                image.convert("RGB").save(path)
                ref_paths.append(str(path))
            mask_path = None
            if mask is not None:
                mask_path = str(jobdir / "mask.png")
                mask.convert("L").save(mask_path)
            payload = {"request": asdict(request), "seed": seed, "references": ref_paths,
                       "mask": mask_path, "loras": list(loras), "components": components,
                       "output_dir": str(jobdir / "out"), "items": list(items or [])}
            job = jobdir / "request.json"
            job.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            env = os.environ.copy()
            for key in ("PYTHONPATH", "PYTHONHOME"):
                env.pop(key, None)
            env.update(PYTHONUTF8="1", PYTHONUNBUFFERED="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
            args = [str(python_executable()), "-u", str(EXT_DIR / "forge_ideogram46" / "worker.py"),
                    "--job", str(job)]
            with logpath.open("w", encoding="utf-8") as logfile:
                self.process = subprocess.Popen(args, cwd=str(HOME_DIR), env=env, stdout=logfile,
                                                stderr=subprocess.STDOUT,
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                childguard.bind(self.process)
                while self.process.poll() is None:
                    if self.cancel_event.wait(0.25):
                        self.process.terminate()
                        try:
                            self.process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            self.process.kill()
                            self.process.wait()
                        raise Cancelled("Ideogram 4.6 stopped; GPU memory released")
                    if on_progress:
                        on_progress(self.status())
                if self.process.returncode:
                    tail = logpath.read_text(encoding="utf-8", errors="replace")[-3500:]
                    code = self.process.returncode
                    raise RuntimeError(f"Ideogram 4.6 worker failed (exit {code}). Log: {logpath}\n{tail}")
            response = json.loads((jobdir / "result.json").read_text(encoding="utf-8"))
            response["log"] = str(logpath)
            self.last = {"stage": "done", **response}
            return response
        except Cancelled:
            self.last = {"stage": "cancelled", "log": str(logpath)}
            raise
        except Exception as exc:
            self.last = {"stage": "error", "error": str(exc), "log": str(logpath)}
            raise
        finally:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            self.process = None
            self.current_job = None
            self.lock.release()


runner = Runner()

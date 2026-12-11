"""Forge Studio installer steps for Linux (install.sh runs them with Forge's own Python). They do what
installer/install.ps1 does on Windows, step for step, from the same data files:

  python install_steps.py parts [--yes] [--parts X] [--choose]   which tabs are installed (parts.json)
  python install_steps.py extensions                             third-party extensions at their commits + patches
  python install_steps.py settings --ffmpeg PATH                 first settings, parts switched on/off in Forge
  python install_steps.py checkpoint                             a first checkpoint if none is chosen
  python install_steps.py preset-sizes                           the model menu's sizes (GB per preset)

Only the standard library is used, so the steps also run before Forge's packages are in.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

INSTALLER = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(INSTALLER)
WEBUI = os.path.join(ROOT, "forge", "webui")
SAVED_PARTS = os.path.join(WEBUI, "forge-studio-parts.json")
CHOSEN = os.path.join(ROOT, "system", "chosen-parts.json")   # what the later steps of this run read


def info(text):
    print(f"   {text}", flush=True)


def warn(text):
    print(f"   ! {text}", flush=True)


def fail(text):
    print(f"\nERROR: {text}", flush=True)
    sys.exit(1)


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path, data, indent=4):
    with open(path, "w", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)


# ------------------------------------------------------------------------------------------------------ parts
def parts(args):
    """The core is always there; each part is chosen in a menu (the tabs Forge Studio is built around come checked).
    The choice is kept for updates. Own extensions of a part not chosen stay on disk switched off; third-party ones
    are not fetched."""
    catalog = read_json(os.path.join(INSTALLER, "parts.json"))
    items = catalog["parts"]
    on = {p["id"]: bool(p.get("default")) for p in items}
    known = False
    if os.path.isfile(SAVED_PARTS):
        try:
            s = read_json(SAVED_PARTS)
            for p in items:
                on[p["id"]] = p["id"] in (s.get("chosen") or [])
                # a part added in a newer Forge Studio: its default, until it is chosen
                if p["id"] not in (s.get("offered") or []):
                    on[p["id"]] = bool(p.get("default"))
            known = True
        except Exception:
            warn("forge-studio-parts.json could not be read; showing the choice again")
    if args.parts:
        w = args.parts.strip().lower()
        if w == "all":
            on = {k: True for k in on}
        elif w == "default":
            on = {p["id"]: bool(p.get("default")) for p in items}
        elif w in ("core", "none"):
            on = {k: False for k in on}
        else:
            on = {k: False for k in on}
            for i in re.split(r"[,;\s]+", w):
                if i in on:
                    on[i] = True
                elif i:
                    warn(f"unknown part '{i}' (see installer/parts.json)")
    elif not args.yes and (not known or args.choose):
        print("\n== What to install", flush=True)
        info("Always: " + catalog["always"]["title"])
        while True:
            info("[x] = installed. The tabs Forge Studio is built around come checked; the others are optional:")
            for n, p in enumerate(items, 1):
                if n > 1 and not p.get("default") and items[n - 2].get("default"):
                    print("   ---- optional ----")
                print("   {:2}) [{}] {}".format(n, "x" if on[p["id"]] else " ", p["title"]))
            try:
                answer = input("   Numbers to switch on or off (e.g. 11 14), A = all, Enter = go on: ").strip()
            except EOFError:
                answer = ""
            if not answer:
                break
            if answer.lower() == "a":
                on = {k: True for k in on}
                continue
            for tok in re.split(r"[\s,]+", answer):
                if tok.isdigit() and 1 <= int(tok) <= len(items):
                    pid = items[int(tok) - 1]["id"]
                    on[pid] = not on[pid]
            print()
    chosen, offered, off_names = [], [], []
    on_names = list(catalog["always"].get("own", [])) + list(catalog["always"].get("third", []))
    for p in items:
        offered.append(p["id"])
        names = list(p.get("own", [])) + list(p.get("third", []))
        if on[p["id"]]:
            chosen.append(p["id"])
            on_names += names
        else:
            off_names += names
    os.makedirs(WEBUI, exist_ok=True)
    write_json(SAVED_PARTS, {"chosen": chosen, "offered": offered})
    os.makedirs(os.path.dirname(CHOSEN), exist_ok=True)
    write_json(CHOSEN, {"chosen": chosen, "off": off_names, "on": on_names})
    titles = [p["title"].split(" (")[0] for p in items if on[p["id"]]]
    info("Installing: " + ", ".join(titles))


def chosen():
    try:
        return read_json(CHOSEN)
    except Exception:
        fail("run the parts step first")


# ------------------------------------------------------------------------------------------------- extensions
def git(*a, cwd=None, what=""):
    r = subprocess.run(["git", *a], cwd=cwd)
    if r.returncode != 0:
        fail(f"{what} failed (exit code {r.returncode}). See installer/install.log")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def extensions(args):
    """Each extension Forge Studio put in place carries .forge-studio (the version it is at) and .forge-studio.patch
    (our changes, kept so an update can take them out before moving on). A fetch is made in "<name>.part" and renamed
    only when complete, so a half-done fetch never looks finished."""
    print("\n== Extensions by other authors (fetched at the exact versions Forge Studio uses)", flush=True)
    off = set(chosen()["off"])
    manifest = read_json(os.path.join(INSTALLER, "extensions.json"))
    for ext in manifest["extensions"]:
        name = ext["name"]
        d = os.path.join(WEBUI, "extensions", name)
        if name in off:
            info(f"off  {name} (not chosen: switched off, left on disk)" if os.path.isdir(d) else f"skip {name} (not chosen)")
            continue
        part = d + ".part"
        marker = os.path.join(d, ".forge-studio")
        applied = os.path.join(d, ".forge-studio.patch")
        patch, want = None, ext["commit"]
        if ext.get("patch"):
            patch = os.path.join(INSTALLER, ext["patch"])
            want += " " + sha256(patch)
        if os.path.isdir(part):
            shutil.rmtree(part)
        if os.path.isfile(marker):
            if open(marker, encoding="ascii", errors="replace").read().strip() == want:
                info(f"ok   {name}")
                continue
            # put in place by an older Forge Studio: take our old changes out, then move to the new version
            if os.path.isfile(applied):
                if subprocess.run(["git", "-C", d, "apply", "-R", "--check", applied], capture_output=True).returncode:
                    warn(f"{name} was changed by hand; left as it is")
                    continue
                git("-C", d, "apply", "-R", applied, what=f"Taking the old changes out of {name}")
                os.remove(applied)
            info(f"new  {name}")
            git("-C", d, "fetch", "--quiet", "origin", what=f"Fetching {name}")
            git("-C", d, "checkout", "--quiet", "-B", "forge-studio", ext["commit"], what=f"Checking out {name}")
            target = d
        elif os.path.isdir(d):
            warn(f"{name} is already there (not put there by this installer); left as it is")
            continue
        else:
            info(f"get  {name}")
            # files exactly as the author stored them (no line-ending conversion), so Forge Studio's patch fits
            git("-c", "core.autocrlf=false", "clone", "--quiet", ext["url"], part, what=f"Fetching {name}")
            git("-C", part, "config", "core.autocrlf", "false", what=f"Configuring {name}")
            git("-C", part, "checkout", "--quiet", "-B", "forge-studio", ext["commit"], what=f"Checking out {name}")
            with open(os.path.join(part, ".git", "info", "exclude"), "a", encoding="ascii") as f:
                f.write("\n/.forge-studio\n/.forge-studio.patch\n")
            target = part
        if patch:
            git("-C", target, "apply", "--whitespace=nowarn", patch, what=f"Applying Forge Studio's changes to {name}")
            shutil.copyfile(patch, os.path.join(target, ".forge-studio.patch"))
        with open(os.path.join(target, ".forge-studio"), "w", encoding="ascii", newline="") as f:
            f.write(want)
        if target == part:
            os.rename(part, d)


# --------------------------------------------------------------------------------------------------- settings
def posix_paths(d, webui):
    """Linux and macOS: the default settings of 0.1.0 to 0.1.13 named the output folders with Windows backslashes
    (`outputs\\txt2img-images`). Python made one folder with a backslash in its name, and the browser, which reads
    `\\` in a URL as `/`, could not load the pictures in it (issue #2). The settings get forward slashes and the
    pictures move to the real nested folders; a picture already there is never overwritten (the old folder then
    stays, with what is left in it). Returns (settings fixed, files moved, files left)."""
    fixed = [k for k, v in d.items() if k.startswith("outdir_") and isinstance(v, str) and "\\" in v]
    for k in fixed:
        d[k] = d[k].replace("\\", "/")
    moved = left = 0
    for name in sorted(os.listdir(webui)):
        old = os.path.join(webui, name)
        parts = [x for x in name.split("\\") if x]
        if ("\\" not in name or not parts or any(x in (".", "..") for x in parts)
                or not os.path.isdir(old) or os.path.islink(old)):
            continue
        new = os.path.join(webui, *parts)
        for root, _, files in os.walk(old):
            rel = os.path.relpath(root, old)
            target = new if rel == "." else os.path.join(new, rel)
            os.makedirs(target, exist_ok=True)
            for f in files:
                if os.path.lexists(os.path.join(target, f)):
                    left += 1
                else:
                    shutil.move(os.path.join(root, f), os.path.join(target, f))
                    moved += 1
        for root, _, _ in sorted(os.walk(old), key=lambda w: -len(w[0])):
            try:
                os.rmdir(root)
            except OSError:
                pass
    return fixed, moved, left


def settings(args):
    print("\n== Settings", flush=True)
    for name in ("config.json", "styles.csv", "forge-navigation-bookmarks.json"):
        dest = os.path.join(WEBUI, name)
        if not os.path.isfile(dest):
            shutil.copyfile(os.path.join(INSTALLER, "defaults", name), dest)
            info(f"default {name}")
        else:
            info(f"kept your {name}")
    p = os.path.join(WEBUI, "config.json")
    d = read_json(p)
    if os.sep == "/":
        fixed, moved, left = posix_paths(d, WEBUI)
        if fixed or moved or left:
            info(f"output folders with forward slashes: {len(fixed)} settings, {moved} files moved"
                 + (f", {left} kept in the old folders (a file of that name was already there)" if left else ""))
    if args.ffmpeg:
        d["deforum_ffmpeg_location"] = args.ffmpeg
    # the parts not chosen are switched off in Forge (Extensions tab); the chosen ones on
    c = chosen()
    on = set(c["on"])
    cur = [x for x in d.get("disabled_extensions", []) if x not in on]
    d["disabled_extensions"] = cur + [x for x in c["off"] if x not in cur]
    write_json(p, d)
    if c["off"]:
        info("switched off in Forge: " + ", ".join(c["off"]))


def checkpoint(args):
    p = os.path.join(WEBUI, "config.json")
    if not os.path.isfile(p):
        return
    d = read_json(p)
    if not d.get("sd_model_checkpoint"):
        models = os.path.join(WEBUI, "models", "Stable-diffusion")
        for name in ("CyberRealistic_FINAL_FP16.safetensors", "Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors",
                     "flux3-image-klein-int8-convrot.safetensors"):
            if os.path.isfile(os.path.join(models, name)):
                d["sd_model_checkpoint"] = name
                break
    write_json(p, d)


def preset_sizes(args):
    catalog = read_json(os.path.join(INSTALLER, "models.json"))
    mb = {}
    for f in catalog["files"]:
        mb[f["group"]] = mb.get(f["group"], 0.0) + float(f["mb"])
    for name, groups in catalog["presets"].items():
        print(f"{name}={round(sum(mb.get(g, 0) for g in groups) / 1024, 1)}")
    for g in catalog["groups"]:
        if not g.get("always"):
            print(f"group:{g['id']}={round(mb.get(g['id'], 0) / 1024, 1)}={g['title']}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("parts")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--parts", default="")
    p.add_argument("--choose", action="store_true")
    sub.add_parser("extensions")
    s = sub.add_parser("settings")
    s.add_argument("--ffmpeg", default="")
    sub.add_parser("checkpoint")
    sub.add_parser("preset-sizes")
    a = ap.parse_args()
    {"parts": parts, "extensions": extensions, "settings": settings, "checkpoint": checkpoint,
     "preset-sizes": preset_sizes}[a.step](a)


if __name__ == "__main__":
    main()

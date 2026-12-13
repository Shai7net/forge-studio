"""Forge Studio model downloader (standard library only).

  python download_models.py --list
  python download_models.py --preset recommended
  python download_models.py --groups sd15,controlnet,video
  python download_models.py --preset all --hf-token hf_xxx        (or set HF_TOKEN; needed for gated models)
  python download_models.py --check-token                          is the token good, and may it fetch FLUX 3?

The Hugging Face token (only FLUX 3 needs one) is taken from --hf-token, HF_TOKEN, then the one the installer saved
(<HF_HOME>/token, HF_HOME = _cache/hf in this folder), then the user's own Hugging Face login
(~/.cache/huggingface/token): it is given once and asked for never again.

Files land under forge/webui (paths in models.json). A finished file is checked against the size the server reports
and, for Hugging Face files, against their sha256; a broken download resumes where it stopped. aria2c is used when
it is on PATH (several connections: steadier on slow or unstable lines), otherwise Python downloads it itself.
The token is sent to huggingface.co only: aria2c, whose command line other programs can read, gets the file's own
signed link, which is good for this one file and about an hour.

The Models window inside Forge (extensions/sd-forge-models) downloads with the functions of this file, so there is
one list of models and one way to fetch them.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CATALOG = os.path.join(HERE, "models.json")
WEBUI = os.path.join(ROOT, "forge", "webui")
HUB = "https://huggingface.co/"
AGENT = "ForgeStudio-installer/1.0"
BIG = 64 * 2**20  # from this size on aria2c fetches a file, over several connections


class NotAllowed(RuntimeError):
    """Hugging Face did not give a gated file: `code` 401 (no token, or a wrong one) or 403 (license not accepted)."""

    def __init__(self, code, page):
        self.code, self.page = code, page
        super().__init__(f"not allowed ({code}). This model is gated: open {page} , accept its license with your "
                         "Hugging Face account, then run again with a token (HF_TOKEN or --hf-token).")


class Stopped(RuntimeError):
    """The user pressed Stop: what was downloaded stays and the next run goes on from there."""


def load_catalog(path=CATALOG):
    with open(path, encoding="utf8") as f:
        return json.load(f)


def full_url(catalog, url):
    return url if url.startswith("http") else catalog["hf"] + url


def human(n):
    return f"{n / 2**30:.1f} GB" if n >= 2**30 else f"{n / 2**20:.0f} MB"


def pick(catalog, groups):
    """The files of these groups (and the always-on ones), each destination once."""
    wanted = set(groups) | {g["id"] for g in catalog["groups"] if g.get("always")}
    seen, files = set(), []
    for f in catalog["files"]:
        if f["group"] in wanted and f["dest"] not in seen:
            seen.add(f["dest"])
            files.append(f)
    return files


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # keep the first answer: Hugging Face puts X-Linked-Size/-Etag on the redirect itself


def token_files():
    """Where a saved Hugging Face token can be: Forge Studio's own (the installer saves it there), then the user's
    own Hugging Face login (huggingface-cli login)."""
    home = os.environ.get("HF_HOME") or os.path.join(ROOT, "_cache", "hf")
    return [os.path.join(home, "token"), os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "token")]


def saved_token():
    for path in token_files():
        try:
            with open(path, encoding="utf8") as f:
                token = f.read().strip()
            if token:
                return token
        except OSError:
            continue
    return None


def save_token(token):
    """Keep the token for the next downloads, in Forge Studio's own folder (the first of token_files(); the second
    when that one cannot be written, as when HF_HOME is on a drive that is not connected)."""
    for path in token_files():
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="ascii", newline="") as f:
                f.write(token)
        except OSError as e:
            problem = e
            continue
        if os.name != "nt":
            os.chmod(path, 0o600)
        return path
    raise problem


def token_state(token, gated_url=None):
    """(code, account): 0 the token works (and may fetch `gated_url`), 2 Hugging Face refuses the token, 3 the token
    is good but its account has not accepted that model's license, 4 Hugging Face could not be reached."""
    if not token:
        return 2, None
    try:
        req = urllib.request.Request(HUB + "api/whoami-v2",
                                     headers={"User-Agent": AGENT, "Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=30) as r:
            name = json.load(r).get("name") or "?"
    except urllib.error.HTTPError as e:
        return (2 if e.code in (401, 403) else 4), None
    except ValueError:  # characters no token has (a line break, letters that are not ASCII)
        return 2, None
    except Exception:  # noqa: BLE001 - offline, DNS, proxy
        return 4, None
    if not gated_url:
        return 0, name
    try:
        remote_info(gated_url, token)
        return 0, name
    except urllib.error.HTTPError as e:
        return (3 if e.code in (401, 403) else 4), name
    except Exception:  # noqa: BLE001
        return 4, name


def check_token(catalog, token):
    """token_state() for the command line (the exit code; FLUX 3 is the gated model asked about). Prints the name."""
    gated = [f for f in catalog["files"] if f.get("gated")]
    code, name = token_state(token, full_url(catalog, gated[0]["url"]) if gated else None)
    if name:
        print(name)
    return code


def on_hub(url):
    """Is this huggingface.co itself (the only place the token is ever sent to)?"""
    return urllib.parse.urlsplit(url).netloc.lower() == urllib.parse.urlsplit(HUB).netloc.lower()


def remote_file(url, token):
    """{"size", "sha256" or None, "link"} from a HEAD request. Hugging Face gives an LFS file's sha256 as
    X-Linked-Etag, and answers with the file's own signed link: whoever holds that one needs no token (it works for
    an hour or so). "link" is None when the file has no address of its own."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": AGENT})
    if token and on_hub(url):
        req.add_header("Authorization", "Bearer " + token)
    link = None
    try:
        with urllib.request.build_opener(_Stay).open(req, timeout=60) as r:
            headers = r.headers
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            raise
        headers = e.headers
        link = urllib.parse.urljoin(url, headers.get("Location") or "")
        if not headers.get("X-Linked-Size"):  # a plain redirect (GitHub releases): ask where it leads
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers={"User-Agent": AGENT}),
                                        timeout=60) as r:
                headers = r.headers
    size = int(headers.get("X-Linked-Size") or headers.get("Content-Length") or 0)
    etag = (headers.get("X-Linked-Etag") or headers.get("ETag") or "").strip('"').replace("W/", "").strip('"')
    sha = etag if re.fullmatch(r"[0-9a-f]{64}", etag or "") else None
    return {"size": size, "sha256": sha, "link": None if link is None or on_hub(link) else link}


def remote_info(url, token):
    """(size, sha256 or None)"""
    found = remote_file(url, token)
    return found["size"], found["sha256"]


def sha256_of(path, report=None, stop=None):
    h = hashlib.sha256()
    done = 0
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(16 * 2**20), b""):
            h.update(block)
            done += len(block)
            if stop and stop():
                raise Stopped("stopped")
            if report:
                report("check", done)
    return h.hexdigest()


def download_python(url, part, size, token, report=None, stop=None):
    """urllib with resume (Range) and retries. `report(phase, bytes)` instead of printing, `stop()` ends it."""
    say = print if report is None else (lambda *a, **k: None)
    for attempt in range(1, 9):
        if stop and stop():
            raise Stopped("stopped")
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if size and have >= size:
            return
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        if have:
            req.add_header("Range", f"bytes={have}-")
        if token and on_hub(url):
            req.add_unredirected_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab" if have else "wb") as out:
                if have and r.status != 206:  # the server ignored the range: start over
                    out.seek(0)
                    out.truncate()
                    have = 0
                last = time.time()
                while True:
                    block = r.read((4 if report is None else 1) * 2**20)
                    if not block:
                        break
                    out.write(block)
                    have += len(block)
                    if stop and stop():
                        raise Stopped("stopped")
                    if report:
                        report("download", have)
                    if time.time() - last > 3:
                        pct = f"{100 * have / size:5.1f}%" if size else ""
                        say(f"\r      {human(have)} / {human(size)} {pct}   ", end="", flush=True)
                        last = time.time()
            if size and have < size:
                raise ConnectionError("the connection closed early")
            say(f"\r      {human(have)} / {human(size)}            ", flush=True)
            return
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404):
                raise
            say(f"\n      connection broke ({e}); retrying in {5 * attempt} s", flush=True)
            for _ in range(5 * attempt):
                if stop and stop():
                    raise Stopped("stopped")
                time.sleep(1)
    raise RuntimeError("download kept failing")


ARIA_LINE = re.compile(r"\[#\w+ (\d+)B?/(\d+)B?")   # aria2c's summary with --human-readable=false: bytes done / all


def fills_holes(folder):
    """Is this a Windows disk without sparse files (exFAT, FAT32: most external drives)? A write in the middle of a
    new file makes Windows fill everything before it with zeros first: the download of a 6 GB file stood still for
    45 seconds at its start, and the open file held 35 GB of the disk (measured 2026-12-13)."""
    if os.name != "nt":
        return False
    import ctypes
    flags = ctypes.c_ulong(0)
    root = ctypes.create_unicode_buffer(1024)
    kernel = ctypes.windll.kernel32
    if not kernel.GetVolumePathNameW(ctypes.c_wchar_p(os.path.realpath(folder)), root, 1024):
        return False
    if not kernel.GetVolumeInformationW(root, None, 0, None, None, ctypes.byref(flags), None, 0):
        return False
    return not flags.value & 0x40  # FILE_SUPPORTS_SPARSE_FILES


def download_aria2(aria, link, part, report=None, stop=None, started=None):
    """One run of aria2c on the file's own link. Returns its exit code. `started(process)`: Forge ties the process to
    itself with it. (Not through "-i -": reading the link there, aria2c 1.37 on Windows never puts its map of finished
    pieces in place, and a stopped download could not go on.)"""
    folder, name = os.path.split(part)
    cmd = [aria, "-x", "8", "-s", "8", "-k", "8M", "--file-allocation=none", "--continue=true", "--max-tries=5",
           "--retry-wait=5", "--connect-timeout=20", "--timeout=40", "--auto-save-interval=5",
           "--console-log-level=" + ("warn" if report is None else "error"),
           "--summary-interval=" + ("0" if report is None else "1"), "--auto-file-renaming=false",
           "--allow-overwrite=true", "-d", folder, "-o", name, link]
    if fills_holes(folder):  # eight places close together, from the start of the file on
        cmd.insert(1, "--stream-piece-selector=inorder")
    if report is not None:
        cmd[1:1] = ["--human-readable=false", "--enable-color=false", "--show-console-readout=false"]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, text=True, encoding="utf8", errors="replace",
                            stdout=None if report is None else subprocess.PIPE,
                            stderr=None if report is None else subprocess.STDOUT,
                            creationflags=0 if report is None else getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if started:
        started(proc)
    try:
        if report is not None:
            for line in proc.stdout:  # a line a second, also while nothing arrives
                m = ARIA_LINE.search(line)
                if m:
                    report("download", int(m.group(1)))
                if stop and stop():
                    raise Stopped("stopped")
        return proc.wait()
    finally:
        if proc.poll() is None:
            end(proc)


def end(proc):
    """Ends a process and what it started: Chocolatey's aria2c.exe, for one, only starts the real one, which would go
    on downloading by itself."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


def aria_notes(part):
    """aria2c's own files about an unfinished download."""
    return part + ".aria2", part + ".aria2__temp"


def _remove(path):
    """A small leftover nobody needs: gone if it can be (a virus scanner may hold it for a moment)."""
    for _ in range(5):
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.3)


def download_big(aria, url, part, size, token, report=None, stop=None, started=None):
    """aria2c until the file is whole. A signed link ends after about an hour, so a run that broke starts again with
    a new link, from where it stopped; five runs in a row that bring nothing more end it."""
    barren, before = 0, -1
    while barren < 5:
        link = remote_file(url, token)["link"]
        if link is None:  # the file has no address of its own: Python fetches it
            return download_python(url, part, size, token, report, stop)
        code = download_aria2(aria, link, part, report, stop, started)
        if code == 0:
            return None
        have = blocks_on_disk(part)
        barren, before = (0 if have > before else barren + 1), max(have, before)
        for _ in range(5 * barren + 1):
            if stop and stop():
                raise Stopped("stopped")
            time.sleep(1)
    raise RuntimeError(f"the download kept breaking (aria2c's code {code}); press again to go on from here")


def blocks_on_disk(part):
    """How much of a file aria2c left unfinished is really there (it writes several places at once, so the file's
    size says little): counted in its control file's map of finished pieces."""
    try:
        with open(part + ".aria2", "rb") as f:
            data = f.read()
        info = int.from_bytes(data[6:10], "big")
        at = 10 + info
        piece = int.from_bytes(data[at:at + 4], "big")
        total = int.from_bytes(data[at + 4:at + 12], "big")
        length = int.from_bytes(data[at + 20:at + 24], "big")
        field = data[at + 24:at + 24 + length]
        return min(total, piece * sum(bin(b).count("1") for b in field))
    except (OSError, IndexError, ValueError):
        try:
            return os.path.getsize(part)
        except OSError:
            return 0


def fetch(catalog, entry, token, aria, report=None, stop=None, started=None):
    """One file of the catalog, checked and put in its place. On the command line it prints; with `report(phase,
    bytes)` ("size", "download", "check") it is silent. `stop()` true: Stopped is raised, what is there stays."""
    say = print if report is None else (lambda *a, **k: None)
    url = full_url(catalog, entry["url"])
    dest = os.path.normpath(os.path.join(WEBUI, entry["dest"]))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        size, sha = remote_info(url, token)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise NotAllowed(e.code, url.split("/resolve/")[0])
        raise
    if os.path.isfile(dest) and (not size or os.path.getsize(dest) == size):
        say(f"   ok  {entry['dest']} (already there)")
        return
    if report:
        report("size", size)
    part = dest + ".part"
    say(f"   get {entry['dest']}  ({human(size)})", flush=True)
    if aria and size > BIG:
        download_big(aria, url, part, size, token, report, stop, started)
    else:
        if os.path.exists(part + ".aria2"):  # aria2c's pieces have holes between them: Python cannot go on from them
            for left in (part, *aria_notes(part)):
                _remove(left)
        download_python(url, part, size, token, report, stop)
    got = os.path.getsize(part)
    if size and got != size:
        raise RuntimeError(f"size {got} instead of {size}; run again to resume")
    if sha:
        say("      checking sha256...", flush=True)
        if sha256_of(part, report, stop) != sha:
            for left in (part, *aria_notes(part)):
                _remove(left)
            raise RuntimeError("the file came out damaged (its sha256 does not match) and was removed; run again")
    os.replace(part, dest)
    for left in aria_notes(part):
        _remove(left)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="show the groups and presets")
    ap.add_argument("--preset", help="minimal | recommended | video | all")
    ap.add_argument("--groups", help="comma-separated group ids")
    ap.add_argument("--hf-token", default=os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN"))
    ap.add_argument("--check-token", action="store_true", help="exit 0 ok, 2 bad token, 3 license not accepted, 4 offline")
    ap.add_argument("--catalog", default=CATALOG)
    ap.add_argument("--webui", default=WEBUI, help="where forge/webui is (default: beside this installer)")
    args = ap.parse_args()
    globals()["WEBUI"] = os.path.abspath(args.webui)
    catalog = load_catalog(args.catalog)
    args.hf_token = args.hf_token or saved_token()
    if args.check_token:
        return check_token(catalog, args.hf_token)
    sizes = {}
    for f in catalog["files"]:
        sizes[f["group"]] = sizes.get(f["group"], 0) + f.get("mb", 0)
    if args.list or not (args.preset or args.groups):
        for g in catalog["groups"]:
            flag = " (always)" if g.get("always") else ""
            print(f"  {g['id']:<17} {sizes.get(g['id'], 0) / 1024:5.1f} GB  {g['title']}{flag}")
        print("\n  presets: " + ", ".join(f"{k} = {'+'.join(v)}" for k, v in catalog["presets"].items()))
        return 0
    groups = list(catalog["presets"].get(args.preset, [])) if args.preset else []
    if args.preset and args.preset not in catalog["presets"]:
        print(f"unknown preset {args.preset}")
        return 2
    groups += [g.strip() for g in (args.groups or "").split(",") if g.strip()]
    known = {g["id"] for g in catalog["groups"]}
    unknown = [g for g in groups if g not in known]
    if unknown:
        print("unknown groups: " + ", ".join(unknown))
        return 2
    files = pick(catalog, groups)
    gated = [f for f in files if f.get("gated")]
    if gated and not args.hf_token:
        print("Gated and no Hugging Face token was given, skipped (see README, 'FLUX 3'): "
              + ", ".join(sorted({f["group"] for f in gated})))
        files = [f for f in files if not f.get("gated")]
    total = sum(f.get("mb", 0) for f in files) * 2**20
    free = shutil.disk_usage(WEBUI if os.path.isdir(WEBUI) else ROOT).free
    print(f"Models: {len(files)} files, up to {human(total)} (free on this drive: {human(free)})")
    aria = shutil.which("aria2c")
    failed = []
    for entry in files:
        try:
            fetch(catalog, entry, args.hf_token, aria)
        except Exception as e:  # noqa: BLE001 - one failed file must not stop the rest
            print(f"   FAILED {entry['dest']}: {e}")
            failed.append(entry["dest"])
    if failed:
        print(f"\n{len(failed)} file(s) did not download. Run the same command again to resume them.")
        return 1
    print("\nAll chosen models are in place.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

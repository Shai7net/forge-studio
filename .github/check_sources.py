"""Can a new user still install? `python .github/check_sources.py` (about 10 seconds, installs nothing; needs uv).

Everything the installer fetches lives at other people's places and may vanish: litelama left PyPI in December 2026 and
every new installation stopped, while updates and the PCs that had it went on as if nothing had happened. This asks each
place for what installer/ pins: every package of both locks (uv resolves them for an empty Python, Windows and Linux),
every extension's commit, and the tools' addresses. Without uv's cache: a copy kept here would hide what is gone.
GitHub runs it once a day (workflows/sources.yml). Exits 1 if anything is missing.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

REPO = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLER = os.path.join(REPO, "installer")


def run(*args, timeout=240):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"))
    return r.returncode, r.stdout + r.stderr


def patient(ask):
    """ask() -> (name, what is wrong or ""), up to three times: a place that is slow for a moment is not gone."""
    for wait in (5, 20, None):
        name, why = ask()
        if not why or wait is None:
            return name, why
        time.sleep(wait)


def packages(lock, platform):
    with tempfile.TemporaryDirectory() as t:
        code, out = run("uv", "pip", "install", "--dry-run", "--no-cache", "--no-deps", "--target", t,
                        "--python-version", "3.10", "--python-platform", platform,
                        "--index-strategy", "unsafe-best-match",
                        "--build-constraints", os.path.join(INSTALLER, "build-constraints.txt"),
                        "-r", os.path.join(INSTALLER, lock))
    n = len(re.findall(r"^ \+ ", out, re.M))
    return f"{lock}: {n} packages", "" if code == 0 and n else out.strip()[-600:]


def address(name, url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return name, "" if r.status == 200 else f"{r.status} {url}"
    except (urllib.error.URLError, OSError) as e:
        return name, f"{e} {url}"


def extensions():
    """Each one's exact commit, as the installer needs it (the web address answers 404 when the repository is gone)."""
    with open(os.path.join(INSTALLER, "extensions.json"), encoding="utf-8") as f:
        return [("extension " + e["name"], re.sub(r"\.git$", "", e["url"]) + "/commit/" + e["commit"])
                for e in json.load(f)["extensions"]]


def tools():
    """The programs install.ps1 and install.sh download: git, uv, ffmpeg, aria2, llama.cpp, DeforumationQT, FaceFusion."""
    with open(os.path.join(INSTALLER, "install.ps1"), encoding="utf-8") as f:
        s = f.read()
    urls = re.findall(r'\$(\w+)Url = "(https://[^"]+)"', s)
    urls += re.findall(r'\$(\w+) = @\{ url = "(https://[^"]+?)(?:\.git)?"', s)
    llama = "https://github.com/ggml-org/llama.cpp/releases/download/{0}/llama-{0}-bin-"
    urls.append(("llama.cpp", llama.format(re.search(r'\$LlamaRelease = "(\w+)"', s).group(1)) + "win-vulkan-x64.zip"))
    with open(os.path.join(INSTALLER, "install.sh"), encoding="utf-8") as f:
        s = f.read()
    urls += [(n + " (Linux)", u) for n, u in re.findall(r'(UV|FFMPEG)_URL="(https://[^"]+)"', s)]
    urls.append(("llama.cpp (Linux)",
                 llama.format(re.search(r'LLAMA_RELEASE="(\w+)"', s).group(1)) + "ubuntu-vulkan-x64.tar.gz"))
    return urls


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with ThreadPoolExecutor(8) as pool:
        jobs = [pool.submit(patient, lambda lock=lock, platform=platform: packages(lock, platform))
                for lock, platform in (("requirements-lock.txt", "x86_64-pc-windows-msvc"),
                                       ("requirements-lock-linux.txt", "x86_64-manylinux_2_39"))]
        jobs += [pool.submit(patient, lambda n=n, u=u: address(n, u)) for n, u in extensions() + tools()]
        results = [j.result() for j in jobs]
    bad = [r for r in results if r[1]]
    for name, _ in results[:2]:
        print(name)
    for name, why in bad:
        print(f"MISSING  {name}\n         {why}")
    print(f"{len(results)} sources checked, {len(bad)} missing")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

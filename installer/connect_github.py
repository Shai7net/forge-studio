"""A copy of Forge Studio that came from "Download ZIP" has no git folder, so `git pull` cannot update it. This makes it
the same as a clone, at the newest version; from then on update.bat / update.sh and the 🐸 button work as in any clone.

Called by update.bat and update.sh when the folder has no .git. Models, settings, pictures and extensions' data are not
part of the repository and are not touched. A program file changed by hand is copied to system/changed-files/<time>/
before the new version replaces it. Everything that can fail (the network, above all) happens before the first file is
replaced, in .git.part, so a try that stops halfway leaves the copy as it was and the next one starts again.
"""

import os
import re
import shutil
import stat
import subprocess
import sys
import time

URL = "https://github.com/Shai7net/forge-studio.git"
COMMIT_FILE = "installer/commit.txt"        # GitHub writes the commit into it when it makes a ZIP (export-subst)


def _writable(func, path, _):
    os.chmod(path, stat.S_IWRITE)           # git's object files are read-only, which stops rmtree on Windows
    func(path)


class Copy:
    def __init__(self, root, url=URL):
        self.root, self.url = os.path.abspath(root), url
        self.part = os.path.join(self.root, ".git.part")

    def git(self, *args, check=True):
        """git on this copy only, whatever repository the folder may lie in."""
        r = subprocess.run(["git", "--git-dir", self.part, "--work-tree", self.root, "-c", "core.quotePath=false",
                            "-c", "core.autocrlf=false", *args], cwd=self.root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if check and r.returncode:
            raise RuntimeError((r.stderr or r.stdout).strip() or f"git {args[0]} failed")
        return r.stdout if r.returncode == 0 else None

    def names(self, *args):
        return {n for n in self.git(*args, "-z").split("\0") if n}

    def read(self, name):
        try:
            with open(os.path.join(self.root, *name.split("/")), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return ""

    def base(self):
        """The commit this copy was made from, fetched; None when it cannot be told (then every file that differs from
        the new version counts as changed by hand: too many kept, never too few)."""
        commit, version = self.read(COMMIT_FILE), self.read("VERSION")
        wanted = [commit] if re.fullmatch(r"[0-9a-f]{40}", commit) else []
        if re.fullmatch(r"\d+(\.\d+)+", version):
            wanted.append(f"refs/tags/v{version}")
        for ref in wanted:
            if self.git("fetch", "--quiet", "--depth", "1", "origin", ref, check=False) is not None:
                return self.git("rev-parse", "FETCH_HEAD^{commit}").strip()
        return None

    def changed_by_hand(self, base, target):
        """Files here that the new version would replace or remove and that are not simply the old version's.
        Leaves the index at the version this copy was made from, so `reset --hard` also removes what is gone since."""
        differ = ("-c", "core.fileMode=false", "diff", "--name-only", "--no-renames")
        tree = ("ls-tree", "-r", "--name-only")
        self.git("read-tree", target)
        new = self.names(*tree, target)
        mine = self.names(*differ, target)                              # no base: all that differs from the new one
        if base:
            as_new = new - mine
            self.git("read-tree", base)
            mine = (self.names(*differ, base) | (new - self.names(*tree, base))) - as_new
        return sorted(n for n in mine if n != COMMIT_FILE and os.path.lexists(os.path.join(self.root, *n.split("/"))))

    def connect(self):
        """(version now, [files kept aside], the folder they are in)"""
        if os.path.isdir(self.part):
            shutil.rmtree(self.part, onerror=_writable)
        self.git("init", "--quiet")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("remote", "add", "origin", self.url)
        self.git("fetch", "--quiet", "--depth", "1", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
        target = self.git("rev-parse", "refs/remotes/origin/main").strip()
        mine = self.changed_by_hand(self.base(), target)
        aside = os.path.join(self.root, "system", "changed-files", time.strftime("%Y%m%d-%H%M%S"))
        for name in mine:
            to = os.path.join(aside, *name.split("/"))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(os.path.join(self.root, *name.split("/")), to)
        self.git("reset", "--quiet", "--hard", target)
        self.git("branch", "--quiet", "--set-upstream-to=origin/main", "main")
        self.git("config", "--unset", "core.worktree", check=False)     # written because of --work-tree; a clone has none
        os.replace(self.part, os.path.join(self.root, ".git"))
        return self.read("VERSION"), mine, aside


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.lexists(os.path.join(root, ".git")):
        return 0
    print("\n   This copy came from a ZIP. Connecting it to GitHub, once; from now on it updates like any other copy...",
          flush=True)
    try:
        version, mine, aside = Copy(root).connect()
    except (OSError, RuntimeError) as e:
        lines = str(e).splitlines() or [type(e).__name__]
        why = next((x for x in lines if x.startswith(("fatal:", "error:"))), lines[-1])
        print(f"\n   ! It did not work: {why}\n     Check the internet connection and run the update again.")
        return 1
    print(f"   Forge Studio {version} is in place.")
    if mine:
        print(f"   {len(mine)} program file(s) you had changed were replaced; your versions are kept in\n   {aside}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

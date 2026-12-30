# -*- coding: utf-8 -*-
"""Launcher self-update: compare HEAD with origin/main via git fetch.

Usage:
  python scripts/self_update.py            # ask before pulling (Enter = update)
  python scripts/self_update.py --check    # check only (prints NEW=<count>)

Always exits 0 (an update failure must never block startup).
All console messages are ASCII so they render identically in any terminal
codepage (the Windows launcher runs under chcp 936; Chinese text printed
from Python showed as mojibake there while the .bat's own echoes were fine).
"""
import os
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _git(*args, timeout=15):
    """Run git, return (ok, output). Network commands fail fast.

    Startup must never hang on the update check: plain `git fetch` retries
    internally and can block 40s+ when GitHub is unreachable, so network
    subcommands get http.lowSpeed* limits (curl gives up in ~6s) plus a
    short subprocess timeout on top.
    """
    git = shutil.which("git")
    if not git:
        return False, "git not found"
    try:
        net_args = list(args)
        if any(a in ("fetch", "pull", "ls-remote") for a in net_args[:2]):
            net_args = ["-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=6"] + net_args
        r = subprocess.run([git] + net_args, cwd=REPO, timeout=timeout,
                           capture_output=True)
        out = (r.stdout or b"") + (r.stderr or b"")
        text = out.decode("utf-8", "replace")
        if r.returncode != 0:
            return False, text.strip()[:200]
        return True, text
    except Exception as e:  # noqa: BLE001 - unreachable network / timeout all mean "skip update"
        return False, str(e)[:200]


def main():
    check_only = "--check" in sys.argv[1:]

    ok, out = _git("fetch", "origin", "main", timeout=10)
    if not ok:
        print("[update] cannot reach upstream (%s); starting local version"
              % (out.strip() or "network error"))
        return
    ok, out = _git("rev-list", "--count", "HEAD..origin/main")
    if not ok:
        print("[update] cannot compare versions; starting local version")
        return
    n = int((out or "0").strip() or "0")
    if check_only:
        print("NEW=%d" % n)
        return
    if n == 0:
        print("[update] already up to date")
        return

    ok, log = _git("log", "--oneline", "--no-decorate", "HEAD..origin/main")
    lines = [ln for ln in (log or "").splitlines() if ln.strip()][:5]
    print("[update] %d new commit(s) upstream:" % n)
    for ln in lines:
        print("   " + ln)
    if n > len(lines):
        print("   ...")
    try:
        ans = input("Update now? [Y/n] ").strip().lower()
    except Exception:
        ans = "n"
    if ans not in ("", "y", "yes"):
        print("[update] skipped; starting local version")
        return

    ok, out = _git("pull", "--ff-only", "origin", "main", timeout=180)
    if ok:
        print("[update] updated")
    else:
        print("[update] pull failed (local changes?); starting current version")
        print("   " + (out or "").strip()[:160])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 - never block startup
        print("[update] check error (%s); continuing startup" % str(e)[:100])

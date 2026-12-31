# -*- coding: utf-8 -*-
"""Launcher self-update: compare HEAD with origin/main via git fetch.

Designed for mainland-China networks where github.com is often slow or
unreachable (user report, 2026-12-31): the check must be fast, quiet and
never look like an error.

Strategy:
  1. `git fetch` with a 5s budget (curl low-speed abort + subprocess timeout).
  2. If that fails, retry ONCE through a GitHub mirror (ghproxy-style
     prefix) with the same budget — mirrors are checked in order and the
     first that works wins.
  3. If everything fails, print one short neutral line and continue startup.

Usage:
  python scripts/self_update.py            # ask before pulling (Enter = update)
  python scripts/self_update.py --check    # check only (prints NEW=<count>)
  python scripts/self_update.py --quiet    # no output unless an update exists

Always exits 0. All console messages are ASCII (chcp 936 safe).
"""
import os
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGIN = "origin"
BRANCH = "main"
FETCH_BUDGET = 5          # seconds per attempt
# Mirrors tried when the direct fetch fails. Keep the list short and ordered
# by reliability; each is a URL prefix that proxies github.com.
MIRRORS = [
    "https://ghfast.top/",
    "https://gh-proxy.com/",
    "https://mirror.ghproxy.com/",
]


def _git(*args, timeout=15, env=None):
    """Run git, return (ok, output). Network subcommands get low-speed aborts."""
    git = shutil.which("git")
    if not git:
        return False, "git not found"
    try:
        net_args = list(args)
        if any(a in ("fetch", "pull", "ls-remote") for a in net_args[:2]):
            net_args = ["-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=4"] + net_args
        r = subprocess.run([git] + net_args, cwd=REPO, timeout=timeout,
                           capture_output=True, env=env)
        out = (r.stdout or b"") + (r.stderr or b"")
        text = out.decode("utf-8", "replace")
        if r.returncode != 0:
            return False, text.strip()[:160]
        return True, text
    except Exception as e:  # noqa: BLE001 - network / timeout all mean "skip"
        return False, str(e)[:160]


def _remote_url():
    ok, out = _git("remote", "get-url", ORIGIN, timeout=5)
    return out.strip() if ok and out.strip() else ""


def _fetch_via_mirror(github_url):
    """Try each mirror as a one-off remote URL (no config change)."""
    if not github_url:
        return False, "no remote"
    for prefix in MIRRORS:
        mirrored = prefix + github_url
        ok, out = _git("fetch", mirrored, BRANCH, timeout=FETCH_BUDGET + 2)
        if ok:
            # The fetch above updated FETCH_HEAD, not origin/main. Count against it.
            ok2, out2 = _git("rev-list", "--count", "HEAD..FETCH_HEAD", timeout=5)
            if ok2:
                return True, out2.strip()
    return False, "mirrors unreachable"


def check():
    """Return (new_commits:int|None, reason:str). None = could not check."""
    ok, _ = _git("fetch", ORIGIN, BRANCH, timeout=FETCH_BUDGET)
    if ok:
        ok2, out2 = _git("rev-list", "--count", "HEAD..origin/%s" % BRANCH, timeout=5)
        if ok2:
            try:
                return int((out2 or "0").strip() or "0"), ""
            except ValueError:
                return None, "bad count"
        return None, "cannot compare"
    # Direct fetch failed → mirror fallback (mainland-friendly)
    ok_m, out_m = _fetch_via_mirror(_remote_url())
    if ok_m:
        try:
            return int((out_m or "0").strip() or "0"), ""
        except ValueError:
            return None, "bad count"
    return None, "unreachable"


def main():
    args = sys.argv[1:]
    check_only = "--check" in args
    quiet = "--quiet" in args

    n, reason = check()
    if n is None:
        if check_only:
            print("NEW=unknown")
        elif not quiet:
            print("[update] check skipped (network); starting local version")
        return
    if check_only:
        print("NEW=%d" % n)
        return
    if n == 0:
        if not quiet:
            print("[update] already up to date")
        return

    ok, log = _git("log", "--oneline", "--no-decorate", "HEAD..origin/%s" % BRANCH, timeout=5)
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
    ok, out = _git("pull", "--ff-only", ORIGIN, BRANCH, timeout=180)
    if ok:
        print("[update] updated")
    else:
        print("[update] pull failed (local changes?); starting current version")
        print("   " + (out or "").strip()[:120])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 - never block startup
        print("[update] check error (%s); continuing startup" % str(e)[:80])

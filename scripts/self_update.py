# -*- coding: utf-8 -*-
"""启动器自更新：git fetch 对比 origin/main，有更新时询问是否拉取。

用法：
  python scripts/self_update.py            # 有更新则询问（回车=更新）
  python scripts/self_update.py --check    # 只检查不询问（输出 NEW=<数量>）

返回码恒为 0（更新失败不阻塞启动，启动器不判断返回码）。
"""
import os
import shutil
import subprocess
import sys

# 控制台编码跟随 bat 的 chcp 936（Python 3.15 默认 UTF-8 模式会乱码）
try:
    sys.stdout.reconfigure(encoding="gbk", errors="replace")
    sys.stdin.reconfigure(encoding="gbk", errors="replace")
except Exception:
    pass

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _git(*args, timeout=60):
    """跑 git 命令，返回 (成功, 输出)；git 不存在或失败返回 (False, 原因)。"""
    git = shutil.which("git")
    if not git:
        return False, "未找到 git，跳过更新检查"
    try:
        r = subprocess.run([git] + list(args), cwd=REPO, timeout=timeout,
                           capture_output=True)
        out = (r.stdout or b"") + (r.stderr or b"")
        text = out.decode("utf-8", "replace")
        if r.returncode != 0:
            return False, text.strip()[:200]
        return True, text
    except Exception as e:  # noqa: BLE001 — 网络不通/超时等都属于"跳过更新"
        return False, str(e)[:200]


def main():
    check_only = "--check" in sys.argv[1:]

    ok, out = _git("fetch", "origin", "main", timeout=45)
    if not ok:
        print("[更新] 无法连接上游（%s），使用本地版本启动" % out.strip() or "网络问题")
        return
    ok, out = _git("rev-list", "--count", "HEAD..origin/main")
    if not ok:
        print("[更新] 无法对比版本，使用本地版本启动")
        return
    n = int((out or "0").strip() or "0")
    if check_only:
        print("NEW=%d" % n)
        return
    if n == 0:
        print("[更新] 已是最新版本")
        return

    ok, log = _git("log", "--oneline", "--no-decorate", "HEAD..origin/main")
    lines = [ln for ln in (log or "").splitlines() if ln.strip()][:5]
    print("[更新] 上游有 %d 个新提交：" % n)
    for ln in lines:
        print("   " + ln)
    if n > len(lines):
        print("   ...")
    try:
        ans = input("是否更新？[Y/n] ").strip().lower()
    except Exception:
        ans = "n"
    if ans not in ("", "y", "yes"):
        print("[更新] 跳过，使用本地版本启动")
        return

    ok, out = _git("pull", "--ff-only", "origin", "main", timeout=180)
    if ok:
        print("[更新] 更新完成")
    else:
        print("[更新] 拉取失败（本地可能有改动），使用当前版本启动")
        print("   " + (out or "").strip()[:160])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 — 任何意外都不能阻塞启动
        print("[更新] 检查出错（%s），继续启动" % str(e)[:100])

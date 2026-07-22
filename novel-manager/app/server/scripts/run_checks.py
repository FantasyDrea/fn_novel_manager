# -*- coding: utf-8 -*-
"""按 AGENTS.md 第五节路由，对“发生改动的文件”自动运行相应测试。

本脚本是检查路由的**执行入口**：由 Makefile 的 ``make check`` 与 git 的
``pre-commit`` 钩子调用，也可在 Windows 上直接运行：

    cd novel-manager/app/server
    .venv/Scripts/python.exe scripts/run_checks.py            # 相对 HEAD 的本地改动
    .venv/Scripts/python.exe scripts/run_checks.py --staged   # 仅暂存改动（钩子用）
    .venv/Scripts/python.exe scripts/run_checks.py --list     # 只打印路由，不运行
    .venv/Scripts/python.exe scripts/run_checks.py --all      # 忽略路由，跑完整套件
    .venv/Scripts/python.exe scripts/run_checks.py --changed utils/security.py ...

路由映射见同目录 ``check_routing.py``（纯函数、可被单测锁定）。本脚本只负责：
收集改动 → 计算计划 → 打印 → 调用 pytest。不改变任何业务/运行时行为。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

# 让本脚本无论从何处调用都能 import 同目录的 check_routing
_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_SCRIPTS_DIR)  # novel-manager/app/server
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from check_routing import route_paths, describe_plan  # noqa: E402


def _git(root, *args):
    """在指定仓库根运行 git，返回按行拆分的输出（失败返回空列表）。"""
    try:
        out = subprocess.check_output(
            ["git", "-C", root, *args],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return []
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def _repo_root():
    """解析 git 仓库根；若当前不在 git 仓库中返回 None。"""
    try:
        out = subprocess.check_output(
            ["git", "-C", _SERVER_DIR, "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None
    root = out.strip()
    return root or None


def _gather_changed(args):
    """按参数收集“发生改动的文件”（仓库根相对路径）。"""
    if args.changed:
        return list(args.changed)

    root = _repo_root()
    if root is None:
        print("[run_checks] 当前不是 git 仓库；请用 --changed 显式给出改动文件，"
              "或先 `git init`。", file=sys.stderr)
        return None

    if args.staged:
        return _git(root, "diff", "--cached", "--name-only")

    if args.diff is not None:
        ref = args.diff or "HEAD"
        return _git(root, "diff", "--name-only", ref)

    # 默认：相对 HEAD 的已跟踪改动（暂存+未暂存）+ 新增未跟踪文件
    changed = _git(root, "diff", "--name-only", "HEAD")
    if not changed and not _git(root, "rev-parse", "--verify", "HEAD"):
        # 尚无任何提交（HEAD 不存在）：把全部已暂存文件视为改动
        changed = _git(root, "diff", "--cached", "--name-only")
    untracked = _git(root, "ls-files", "--others", "--exclude-standard")
    # 去重保持顺序
    seen, merged = set(), []
    for p in changed + untracked:
        if p not in seen:
            seen.add(p)
            merged.append(p)
    return merged


def _run_pytest(pytest_args):
    """在 server 目录用当前解释器运行 pytest，返回退出码。"""
    cmd = [sys.executable, "-m", "pytest", *pytest_args]
    print("[run_checks] 执行：" + " ".join(cmd))
    return subprocess.call(cmd, cwd=_SERVER_DIR)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="按 AGENTS.md 第五节路由，对改动文件运行相应测试。")
    parser.add_argument("--changed", nargs="*", metavar="PATH",
                        help="显式给出改动文件（仓库根相对或 server 相对）。")
    parser.add_argument("--staged", action="store_true",
                        help="仅收集 git 暂存区改动（pre-commit 钩子使用）。")
    parser.add_argument("--diff", nargs="?", const="", metavar="REF",
                        help="收集相对 REF 的改动（默认 HEAD）。")
    parser.add_argument("--all", action="store_true",
                        help="忽略路由，直接运行完整测试套件。")
    parser.add_argument("--list", action="store_true", dest="list_only",
                        help="只打印路由决策，不运行 pytest。")
    args = parser.parse_args(argv)

    if args.all:
        print("[run_checks] --all：运行完整测试套件")
        return 0 if args.list_only else _run_pytest([])

    changed = _gather_changed(args)
    if changed is None:
        return 2
    if not changed:
        print("[run_checks] 未检测到改动文件，无需运行测试。")
        return 0

    plan = route_paths(changed)
    print(describe_plan(plan))

    if args.list_only:
        return 0

    pytest_args = plan.pytest_args()
    if pytest_args is None:
        print("[run_checks] 本次改动未映射到任何测试（可能仅涉及文档或打包，"
              "打包类改动请走 fnpack/appcenter-cli）。")
        return 0
    return _run_pytest(pytest_args)


if __name__ == "__main__":
    raise SystemExit(main())

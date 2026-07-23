# -*- coding: utf-8 -*-
"""按 AGENTS.md 第五节路由，对“发生改动的文件”自动运行相应测试。

本脚本是检查路由的**执行入口**：由 Makefile 的 ``make check`` 与 git 的
``pre-commit`` 钩子调用，也可在 Windows 上直接运行：

    cd novel-manager/app/server
    .venv/Scripts/python.exe scripts/run_checks.py            # 相对 HEAD 的本地改动
    .venv/Scripts/python.exe scripts/run_checks.py --staged   # 仅暂存改动（钩子用）
    .venv/Scripts/python.exe scripts/run_checks.py --list     # 只打印路由，不运行
    .venv/Scripts/python.exe scripts/run_checks.py --all      # 忽略路由，跑完整套件
    .venv/Scripts/python.exe scripts/run_checks.py --lint-only  # 只跑改动文件的 ruff 门禁
    .venv/Scripts/python.exe scripts/run_checks.py --changed utils/security.py ...

路由映射见同目录 ``check_routing.py``（纯函数、可被单测锁定）。本脚本负责：
收集改动 →（对改动源码运行 ruff 门禁）→ 计算计划 → 调用 pytest。lint 采用
**ratchet** 策略：仅对本次改动、位于 utils/services/routes/models 下的 .py 运行
``ruff check`` 与 ``ruff format --check``，使新写/改动的代码保持干净，同时不因存量
债务卡死提交。本脚本不改变任何业务/运行时行为。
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


# ── Lint 门禁（ratchet：只检查“本次改动”的源码，存量债务被豁免）───────────────
# 覆盖 utils/services/routes/models（对齐 Makefile 的 `make lint` 范围）。之所以
# 只检查改动文件而非全树：现有代码尚未整体符合 ruff（存在大量存量告警/格式差异），
# 全树门禁会立刻卡死所有提交；ratchet 只要求“新写/改动的代码”干净，让存量债务随
# 触碰逐步偿还，同时保证不会有新的 lint/格式问题进入仓库。
_LINT_DIRS = ("utils/", "services/", "routes/", "models/")


def _lint_targets(changed):
    """从改动文件里挑出需要 lint 的 server 相对 .py（位于 _LINT_DIRS 之下）。

    兼容三种输入：仓库根相对（git diff 输出）、``app/server/`` 前缀，以及从 server
    目录传入的裸相对路径（如 ``utils/security.py``）。去重并保持顺序。
    """
    key = "app/server/"
    seen, targets = set(), []
    for raw in changed:
        p = (raw or "").replace("\\", "/").strip()
        while p.startswith("./"):
            p = p[2:]
        p = p.lstrip("/")
        i = p.find(key)
        if i != -1:
            srel = p[i + len(key):]
        elif p.startswith("novel-manager/"):
            continue  # FPK 层路径（cmd/ config/ wizard/ ...），非 server 源码
        else:
            srel = p  # 裸 / server 相对
        if srel.endswith(".py") and srel.startswith(_LINT_DIRS) and srel not in seen:
            seen.add(srel)
            targets.append(srel)
    return targets


def _ruff_available():
    """探测当前解释器能否运行 ruff（不可用时门禁降级跳过，与 pytest 策略一致）。"""
    try:
        rc = subprocess.call(
            [sys.executable, "-m", "ruff", "--version"],
            cwd=_SERVER_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return rc == 0


def _lint_changed(changed):
    """对“本次改动”的源码运行 ruff 静态检查 + 格式检查（ratchet 门禁）。

    稳健性策略与 pre-commit 钩子对 pytest 的处理一致：未安装 ruff 的机器不硬阻断
    （打印提示后跳过），一旦就绪即强制执行；ruff 报告 lint / 格式问题时返回非零，
    从而阻断提交。只检查位于 utils/services/routes/models 下的改动 .py；无此类改动
    则直接跳过。
    """
    targets = _lint_targets(changed)
    if not targets:
        print("[run_checks] 本次改动未涉及 utils/services/routes/models 下的源码，跳过 lint。")
        return 0
    if not _ruff_available():
        print("[run_checks] 未安装 ruff，跳过静态检查（make test-install 可一并安装）。")
        return 0
    for sub in (["check"], ["format", "--check"]):
        cmd = [sys.executable, "-m", "ruff", *sub, *targets]
        print("[run_checks] 执行：" + " ".join(cmd))
        rc = subprocess.call(cmd, cwd=_SERVER_DIR)
        if rc != 0:
            print(
                "[run_checks] ruff 未通过——修复后再提交："
                "`ruff check --fix <file>` / `ruff format <file>`。",
                file=sys.stderr,
            )
            return rc
    return 0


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
    parser.add_argument("--lint-only", action="store_true",
                        help="只运行 ruff 静态/格式检查（对改动文件），不运行 pytest（CI lint 步骤使用）。")
    args = parser.parse_args(argv)

    # --lint-only：只跑 ratchet lint（CI 独立 lint 步骤 / 手动 `make lint-changed` 使用）。
    if args.lint_only:
        changed = _gather_changed(args)
        if changed is None:
            return 2
        return _lint_changed(changed)

    if args.all:
        print("[run_checks] --all：运行完整测试套件")
        return 0 if args.list_only else _run_pytest([])

    changed = _gather_changed(args)
    if changed is None:
        return 2
    if not changed:
        print("[run_checks] 未检测到改动文件，无需运行测试。")
        return 0

    # Lint 门禁（ratchet）：在 pytest 之前，对本次改动位于 utils/services/routes/models
    # 下的源码运行 ruff（静态检查 + 格式检查）。--list 为纯干跑，不触发实际检查。
    if not args.list_only:
        lint_rc = _lint_changed(changed)
        if lint_rc != 0:
            return lint_rc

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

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
    .venv/Scripts/python.exe scripts/run_checks.py --strict  # 依赖缺失导致门禁被跳过即非零退出
    .venv/Scripts/python.exe scripts/run_checks.py --changed utils/security.py ...

路由映射见同目录 ``check_routing.py``（纯函数、可被单测锁定）。本脚本负责：
收集改动 →（对改动源码运行 ruff / eslint 门禁）→ 计算计划 → 调用 pytest。lint 采用
**ratchet** 策略：仅对本次改动、位于 utils/services/routes/models 下的 .py 运行
``ruff check`` 与 ``ruff format --check``，使新写/改动的代码保持干净，同时不因存量
债务卡死提交。前端脚本（static/js 下的 .js）另走 eslint 门禁（目标取 check_routing 的
``js_lint_targets``），降级策略与 ruff 一致：未装 node/eslint 则跳过。所有“因依赖缺失
被跳过”的门禁都会在运行结束的摘要中显式留痕（门禁名 + 原因）；默认不影响退出码，
``--strict`` 下任一门禁被如此跳过即返回非零（供 CI / pre-commit 按需启用）。本脚本不
改变任何业务/运行时行为。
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


def _note_skip(skipped, gate, reason):
    """登记一次“因依赖缺失被跳过”的门禁（供运行结束的摘要与 --strict 使用）。

    仅登记依赖缺失导致的跳过；“本次改动无对应目标”属正常路由结果，不留痕。
    """
    if skipped is not None:
        skipped.append((gate, reason))


def _lint_changed(changed, skipped=None):
    """对“本次改动”的源码运行 ruff 静态检查 + 格式检查（ratchet 门禁）。

    稳健性策略与 pre-commit 钩子对 pytest 的处理一致：未安装 ruff 的机器不硬阻断
    （打印提示后跳过，并向 ``skipped`` 留痕），一旦就绪即强制执行；ruff 报告 lint /
    格式问题时返回非零，从而阻断提交。只检查位于 utils/services/routes/models 下的
    改动 .py；无此类改动则直接跳过（不留痕）。
    """
    targets = _lint_targets(changed)
    if not targets:
        print("[run_checks] 本次改动未涉及 utils/services/routes/models 下的源码，跳过 lint。")
        return 0
    if not _ruff_available():
        print("[run_checks] 未安装 ruff，跳过静态检查（make test-install 可一并安装）。")
        _note_skip(skipped, "ruff", "未安装 ruff（make test-install 可一并安装）")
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


# ── JS Lint 门禁（eslint，最小可行前端静态检查）───────────────────────
# 与 Python 侧 ruff ratchet 门禁并行：仅对本次改动中位于 static/js 下的 .js 运行
# eslint（目标由 check_routing 的 ``js_lint_targets`` 给出）。通过 ``node`` 直接调用
# 本地 node_modules 下的 eslint，不依赖 npm/npx（兼容 Windows 上 npm .ps1 被执行策略
# 拦截的情形）。稳健性策略与 ruff 一致：未装 node / eslint 依赖的机器降级跳过（打印
# 提示），一旦就绪即强制执行；eslint 报告问题时返回非零，从而阻断提交。
# eslint 配置见同目录上层（server）的 eslint.config.mjs / package.json。
_ESLINT_BIN = os.path.join("node_modules", "eslint", "bin", "eslint.js")


def _node_available():
    """探测 node 是否可用（不可用时 JS 门禁降级跳过，与 ruff 策略一致）。"""
    try:
        rc = subprocess.call(
            ["node", "--version"],
            cwd=_SERVER_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return rc == 0


def _eslint_installed():
    """eslint 是否已安装（server 目录下 node_modules 就绪）。"""
    return os.path.isfile(os.path.join(_SERVER_DIR, _ESLINT_BIN))


def _lint_js(targets, skipped=None):
    """对本次改动的 static/js 前端脚本运行 eslint（最小可行 JS 门禁）。

    降级策略与 ruff 一致：无改动目标时直接跳过；未装 node / eslint 的机器打印提示后
    跳过（返回 0，并向 ``skipped`` 留痕），一旦依赖就绪即强制执行；eslint 报告问题时
    返回其非零退出码。
    """
    if not targets:
        return 0
    if not _node_available():
        print("[run_checks] 未检测到 node，跳过前端 eslint 检查（安装 Node.js 后生效）。")
        _note_skip(skipped, "eslint", "未检测到 node（安装 Node.js 后生效）")
        return 0
    if not _eslint_installed():
        print("[run_checks] 未安装 eslint 依赖，跳过前端检查"
              "（在 server 目录运行 `npm install` 后生效）。")
        _note_skip(skipped, "eslint", "未安装 eslint 依赖（server 目录 `npm install` 后生效）")
        return 0
    cmd = ["node", _ESLINT_BIN, *targets]
    print("[run_checks] 执行：" + " ".join(cmd))
    rc = subprocess.call(cmd, cwd=_SERVER_DIR)
    if rc != 0:
        print(
            "[run_checks] eslint 未通过——修复后再提交："
            "`node node_modules/eslint/bin/eslint.js --fix <file>`。",
            file=sys.stderr,
        )
    return rc


# ── JS 行为测试门禁（node:test + jsdom）─────────────────────────────────────
# 对有专门行为测试覆盖的前端页面脚本（如 upload.js），在 eslint 之外额外运行
# node:test 验证核心交互逻辑。降级策略与 eslint 一致：未装 node / jsdom 的机器
# 跳过（返回 0），一旦就绪即强制执行。

def _jsdom_installed():
    """jsdom 是否已安装（server 目录下 node_modules/jsdom 就绪）。"""
    return os.path.isdir(os.path.join(_SERVER_DIR, "node_modules", "jsdom"))


def _run_js_tests(targets, skipped=None):
    """对本次改动涉及的前端页面脚本运行 node:test 行为验证。

    降级策略与 eslint / ruff 一致：无目标时跳过；未装 node / jsdom 时打印提示后跳过
    （并向 ``skipped`` 留痕）；测试失败时返回非零退出码，从而阻断提交。
    """
    if not targets:
        return 0
    if not _node_available():
        print("[run_checks] 未检测到 node，跳过前端行为测试（安装 Node.js 后生效）。")
        _note_skip(skipped, "node:test", "未检测到 node（安装 Node.js 后生效）")
        return 0
    if not _jsdom_installed():
        print("[run_checks] 未安装 jsdom 依赖，跳过前端行为测试"
              "（在 server 目录运行 `npm install` 后生效）。")
        _note_skip(skipped, "node:test", "未安装 jsdom 依赖（server 目录 `npm install` 后生效）")
        return 0
    cmd = ["node", "--test", *targets]
    print("[run_checks] 执行：" + " ".join(cmd))
    rc = subprocess.call(cmd, cwd=_SERVER_DIR)
    if rc != 0:
        print(
            "[run_checks] 前端行为测试未通过——请修复后再提交。",
            file=sys.stderr,
        )
    return rc


def _finish(rc, skipped, strict):
    """运行结束的统一收尾：打印“被跳过门禁”摘要，并按 --strict 决定退出码。

    - 默认（非 strict）：跳过仅显式留痕，不改变退出码（保持既有降级语义）；
    - ``--strict``：任一门禁因依赖缺失被跳过即返回非零（退出码 3），供 CI /
      pre-commit 在“依赖必须就绪”的环境按需启用；
    - ``rc`` 非零时原样透传（真实失败优先于跳过升级）。
    """
    if skipped:
        print("[run_checks] 摘要——本次因依赖缺失被跳过的门禁：")
        for gate, reason in skipped:
            print(f"[run_checks]   - {gate}：{reason}")
        if strict and rc == 0:
            print("[run_checks] --strict：存在因依赖缺失被跳过的门禁，退出码置为 3。",
                  file=sys.stderr)
            return 3
        if not strict:
            print("[run_checks] （默认降级：跳过不影响退出码；CI / pre-commit 可加 --strict 强制依赖就绪。）")
    return rc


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
                        help="只运行 lint 门禁（ruff + eslint，对改动文件），不运行 pytest（CI lint 步骤使用）。")
    parser.add_argument("--strict", action="store_true",
                        help="任一门禁（ruff / eslint / node:test）因依赖缺失被跳过即返回非零"
                             "（CI / pre-commit 按需启用；默认仅留痕不影响退出码）。")
    args = parser.parse_args(argv)

    # --lint-only：只跑 ratchet lint（CI 独立 lint 步骤 / 手动 `make lint-changed` 使用）。
    # 同时覆盖 Python（ruff）与前端（eslint）两条门禁，使其成为完整的"lint 所有改动"命令。
    if args.lint_only:
        changed = _gather_changed(args)
        if changed is None:
            return 2
        skipped = []
        rc = _lint_changed(changed, skipped)
        if rc != 0:
            return _finish(rc, skipped, args.strict)
        plan = route_paths(changed)
        rc = _lint_js(plan.js_lint_targets, skipped)
        if rc != 0:
            return _finish(rc, skipped, args.strict)
        rc = _run_js_tests(plan.js_test_targets, skipped)
        return _finish(rc, skipped, args.strict)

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

    # Lint 门禁（ratchet，均在 pytest 之前）：
    #   - Python：对改动的 utils/services/routes/models 下 .py 跑 ruff（静态 + 格式）；
    #   - 前端：对改动的 static/js 下 .js 跑 eslint（目标取 plan.js_lint_targets）；
    #   - 前端行为：对有专门测试的页面脚本跑 node:test（目标取 plan.js_test_targets）。
    # --list 为纯干跑，不触发任何实际检查。因依赖缺失被跳过的门禁记入 skipped，
    # 由 _finish 在运行结束统一留痕（--strict 下升级为非零退出）。
    skipped = []
    if not args.list_only:
        lint_rc = _lint_changed(changed, skipped)
        if lint_rc != 0:
            return _finish(lint_rc, skipped, args.strict)
        js_rc = _lint_js(plan.js_lint_targets, skipped)
        if js_rc != 0:
            return _finish(js_rc, skipped, args.strict)
        js_test_rc = _run_js_tests(plan.js_test_targets, skipped)
        if js_test_rc != 0:
            return _finish(js_test_rc, skipped, args.strict)

    print(describe_plan(plan))

    if args.list_only:
        return 0

    pytest_args = plan.pytest_args()
    if pytest_args is None:
        print("[run_checks] 本次改动未映射到任何测试（可能仅涉及文档或打包，"
              "打包类改动请走 fnpack/appcenter-cli）。")
        return _finish(0, skipped, args.strict)
    return _finish(_run_pytest(pytest_args), skipped, args.strict)


if __name__ == "__main__":
    raise SystemExit(main())

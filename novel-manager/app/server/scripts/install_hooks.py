# -*- coding: utf-8 -*-
"""把版本控制内的 git 钩子安装到 ``.git/hooks/``（跨平台，供 ``make install-hooks``）。

钩子本体位于 ``scripts/hooks/``（受版本控制、可评审、随仓库分发）；本安装器把它
复制到当前 git 仓库的 ``.git/hooks/`` 并赋可执行位。之所以用“复制安装”而非改写
``core.hooksPath``，是为了不修改任何 git 配置（对用户环境零侵入）。

用法：
    cd novel-manager/app/server
    .venv/Scripts/python.exe scripts/install_hooks.py
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
_HOOKS_SRC_DIR = os.path.join(_SCRIPTS_DIR, "hooks")
_HOOKS = ["pre-commit"]


def _git_dir():
    """解析当前仓库的 .git 目录（兼容 worktree）。"""
    try:
        out = subprocess.check_output(
            ["git", "-C", _SCRIPTS_DIR, "rev-parse", "--git-dir"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None
    git_dir = out.strip()
    if not git_dir:
        return None
    if not os.path.isabs(git_dir):
        git_dir = os.path.join(_SCRIPTS_DIR, git_dir)
    return os.path.abspath(git_dir)


def main():
    git_dir = _git_dir()
    if git_dir is None:
        print("[install-hooks] 当前不是 git 仓库；请先在仓库根执行 `git init`。",
              file=sys.stderr)
        return 1

    hooks_dst = os.path.join(git_dir, "hooks")
    os.makedirs(hooks_dst, exist_ok=True)

    installed = []
    for name in _HOOKS:
        src = os.path.join(_HOOKS_SRC_DIR, name)
        if not os.path.isfile(src):
            print(f"[install-hooks] 缺少钩子源文件：{src}", file=sys.stderr)
            return 1
        dst = os.path.join(hooks_dst, name)
        # 归一化为 LF 写入：无论工作区源文件是 CRLF 还是 LF，安装到 .git/hooks 的
        # 钩子始终使用 LF，避免 `#!/bin/sh\r` 在 Linux/fnOS 上 “bad interpreter”。
        with open(src, "r", encoding="utf-8", newline="") as f:
            content = f.read().replace("\r\n", "\n").replace("\r", "\n")
        with open(dst, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        mode = os.stat(dst).st_mode
        os.chmod(dst, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        installed.append(dst)

    print("[install-hooks] 已安装：")
    for p in installed:
        print(f"  {p}")
    print("[install-hooks] 提交时将按 AGENTS.md 第五节路由自动运行相应测试。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

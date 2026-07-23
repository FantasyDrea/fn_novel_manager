#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doctor.py — NovelManager 启动前健康检查（只读诊断）。

用途
    在「本地开发」或「fnOS 生产」环境下，快速排查启动所需的环境变量、
    数据目录、Python 依赖与端口是否就绪，并给出可读的通过/警告/失败报告。
    另附一项只读的本地开发门禁提示：检测 git pre-commit 快速反馈钩子是否已安装
    （可选、非阻塞；WARN 不影响退出码，亦不改变任何运行时/启动行为）。

设计原则（重要）
    - 只读：本脚本不创建目录、不写入密钥、不修改任何运行脚本的行为。
    - 无副作用：不导入 server.config（其在导入期会生成并持久化 SECRET_KEY、
      创建数据目录）。环境变量解析规则在此独立复刻，仅用于「报告」。
    - 与 server/config.py、cmd/main 的解析优先级保持一致。

用法（在 novel-manager/app/server/ 目录下执行）
    python doctor.py                 # 依据当前环境变量检查
    python doctor.py --dev           # 模拟本地开发默认（DATA_DIR=../test_data）
    python doctor.py --port 8080     # 指定要检查的端口
    # Windows venv:  .venv\\Scripts\\python.exe doctor.py
    # 也可从 novel-manager/app/ 目录以模块方式运行： python -m server.doctor

退出码
    存在任一 FAIL 时返回 1；否则返回 0（WARN 不影响退出码）。
"""

import argparse
import importlib
import os
import platform
import socket
import subprocess
import sys
from contextlib import closing

# ── 状态标记（ASCII，确保各终端/编码下可读）──────────────────────────────────
OK = "OK"
WARN = "WARN"
FAIL = "FAIL"
INFO = "INFO"

# ── 路径锚点（doctor.py 与 config.py 同级，位于 app/server/）───────────────────
SERVER_DIR = os.path.dirname(os.path.abspath(__file__))          # .../app/server
APP_DIR = os.path.dirname(SERVER_DIR)                            # .../app
# 与 config.py 一致的回退默认数据目录：<repo>/novel-manager/var
FALLBACK_DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(SERVER_DIR)))),
    "var",
)
# 本地开发默认数据目录（与 dev_config.setup_dev_env 一致）
DEV_DATA_DIR = os.path.join(APP_DIR, "test_data")

# 已知的开发/测试用示例密钥（不应用于生产）
SAMPLE_SECRET_KEYS = {
    "dev-secret-key-not-for-production",
    "pytest-secret-key-not-for-production-0000000000",
    "change-me-to-a-long-random-string-at-least-32-characters",
}

# 运行期必需依赖：缺失将导致 create_app() 失败。
# (import 名称, pip 包名)
CORE_DEPS = [
    ("flask", "Flask"),
    ("flask_sqlalchemy", "Flask-SQLAlchemy"),
    ("sqlalchemy", "SQLAlchemy"),
    ("ebooklib", "ebooklib"),
    ("chardet", "chardet"),
    ("PIL", "Pillow"),
    ("lxml", "lxml"),
    ("bs4", "beautifulsoup4"),
    ("markupsafe", "markupsafe"),
    ("pypinyin", "pypinyin"),
    # upload_service 在导入期即 `import magic`，故为运行期必需依赖
    ("magic", "python-magic"),
]
# 仅 fnOS/Linux 生产运行需要；本地开发使用 Flask 内置服务器，缺失不影响开发
PROD_ONLY_DEPS = [
    ("gunicorn", "gunicorn"),
]


class Report:
    """收集检查结果并统计 WARN / FAIL 数量。"""

    def __init__(self):
        self.rows = []
        self.fail = 0
        self.warn = 0
        self.ok = 0

    def add(self, status, name, detail=""):
        self.rows.append((status, name, detail))
        if status == FAIL:
            self.fail += 1
        elif status == WARN:
            self.warn += 1
        elif status == OK:
            self.ok += 1

    def section(self, title):
        self.rows.append((None, title, None))

    def render(self):
        names = [n for s, n, _ in self.rows if s is not None]
        width = max((len(n) for n in names), default=0)
        for status, name, detail in self.rows:
            if status is None:  # 分节标题
                print()
                print(f"── {name} " + "─" * max(0, 60 - len(name)))
                continue
            tag = f"[{status:^4}]"
            line = f"  {tag} {name.ljust(width)}"
            if detail:
                line += f"  {detail}"
            print(line.rstrip())


def resolve_env(args):
    """按 config.py 的优先级解析环境变量（只读，不产生副作用）。"""
    env = os.environ
    custom = env.get("CUSTOM_DATA_DIR")
    explicit = env.get("DATA_DIR")

    if custom:
        data_dir, data_source = custom, "CUSTOM_DATA_DIR"
    elif explicit:
        data_dir, data_source = explicit, "DATA_DIR"
    elif args.dev:
        data_dir, data_source = DEV_DATA_DIR, "--dev 默认 (app/test_data)"
    else:
        data_dir, data_source = FALLBACK_DATA_DIR, "回退默认 (<仓库根>/var，与 novel-manager/ 同级)"

    return {
        "DATA_DIR": data_dir,
        "DATA_SOURCE": data_source,
        "DB_PATH": env.get("DB_PATH", os.path.join(data_dir, "novel_manager.db")),
        "UPLOAD_DIR": env.get("UPLOAD_DIR", os.path.join(data_dir, "uploads")),
        "LIBRARY_DIR": env.get("LIBRARY_DIR", os.path.join(data_dir, "library")),
        "SECRET_KEY": env.get("SECRET_KEY"),
        "DEV_MODE": env.get("DEV_MODE", "").lower() in ("true", "1", "yes") or args.dev,
    }


def resolve_port(args):
    """按 cmd/main 的优先级解析端口：--port > PORT > TRIM_SERVICE_PORT > 5000。"""
    if args.port:
        return args.port, "--port 参数"
    if os.environ.get("PORT"):
        return _to_int(os.environ["PORT"], 5000), "环境变量 PORT"
    if os.environ.get("TRIM_SERVICE_PORT"):
        return _to_int(os.environ["TRIM_SERVICE_PORT"], 5000), "环境变量 TRIM_SERVICE_PORT"
    return 5000, "默认 5000"


def _to_int(value, default):
    try:
        return int(str(value).strip())
    except (ValueError, TypeError):
        return default


def check_python(report):
    ver = platform.python_version()
    if sys.version_info[:2] == (3, 12):
        report.add(OK, "Python 版本", f"{ver}")
    else:
        report.add(
            WARN,
            "Python 版本",
            f"{ver}（建议 3.12，与 fnOS python312 运行时及 CI 保持一致）",
        )


def check_env(report, resolved):
    report.add(INFO, "数据目录来源", resolved["DATA_SOURCE"])
    report.add(INFO, "DATA_DIR", resolved["DATA_DIR"])
    report.add(INFO, "DB_PATH", resolved["DB_PATH"])
    report.add(
        INFO,
        "DEV_MODE",
        "true（跳过网关认证；仅限本地开发）" if resolved["DEV_MODE"] else "false（生产/网关认证生效）",
    )

    # SECRET_KEY：环境变量 > DATA_DIR/.secret_key 文件 > 首次启动自动生成
    secret_env = resolved["SECRET_KEY"]
    secret_file = os.path.join(resolved["DATA_DIR"], ".secret_key")
    if secret_env:
        if secret_env in SAMPLE_SECRET_KEYS or len(secret_env) < 32:
            report.add(
                WARN,
                "SECRET_KEY",
                "已设置，但疑似示例值或长度 < 32；生产请使用足够长的随机值",
            )
        else:
            report.add(OK, "SECRET_KEY", "已通过环境变量提供")
    elif os.path.isfile(secret_file):
        report.add(OK, "SECRET_KEY", f"将复用持久化密钥文件 {secret_file}")
    else:
        report.add(
            WARN,
            "SECRET_KEY",
            "未设置且无持久化文件；首次启动将自动生成（生产建议显式设置）",
        )


def check_dir(report, label, path):
    """检查目录是否存在且可写；缺失但父目录可写时给出 WARN（启动可自动创建）。"""
    if os.path.isdir(path):
        if os.access(path, os.W_OK):
            report.add(OK, label, path)
        else:
            report.add(FAIL, label, f"{path}（存在但不可写）")
        return
    parent = os.path.dirname(os.path.abspath(path))
    if os.path.isdir(parent) and os.access(parent, os.W_OK):
        report.add(WARN, label, f"{path}（不存在，启动时将自动创建）")
    else:
        report.add(FAIL, label, f"{path}（缺失，且父目录不存在或不可写，无法自动创建）")


def _probe(modname):
    try:
        importlib.import_module(modname)
        return True, None
    except Exception as exc:  # ImportError / OSError(libmagic 缺失) 等
        return False, exc


def check_deps(report):
    is_windows = os.name == "nt"
    for modname, pipname in CORE_DEPS:
        ok, exc = _probe(modname)
        if ok:
            report.add(OK, pipname, f"import {modname}")
        else:
            hint = f"pip install {pipname}"
            if modname == "magic" and is_windows:
                hint = "Windows 需安装本地库：pip install python-magic-bin"
            report.add(FAIL, pipname, f"无法 import {modname} — {hint}")

    for modname, pipname in PROD_ONLY_DEPS:
        ok, _ = _probe(modname)
        if ok:
            report.add(OK, pipname, f"import {modname}（生产运行用）")
        else:
            report.add(
                WARN,
                pipname,
                "缺失；仅 fnOS/Linux 生产（gunicorn）需要，本地开发用 Flask 内置服务器",
            )


def check_port(report, port, source):
    host = "127.0.0.1"
    label = f"端口 {port}"
    if _port_listening(host, port):
        report.add(
            WARN,
            label,
            f"{host}:{port} 已被占用（来源：{source}）——服务可能已在运行或端口冲突",
        )
    else:
        report.add(OK, label, f"{host}:{port} 空闲，可绑定（来源：{source}）")


def _port_listening(host, port):
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _git_hooks_dir():
    """解析当前仓库 .git/hooks 目录（只读，兼容 worktree）；无法确定时返回 None。

    复用与 scripts/install_hooks.py 相同的 `git rev-parse --git-dir` 解析方式，
    确保 doctor 探测的钩子位置与 `make install-hooks` 实际安装位置一致。
    非 git 仓库（如 fnOS 生产部署）或无 git 可用时返回 None（本检查随之跳过）。
    """
    try:
        out = subprocess.check_output(
            ["git", "-C", SERVER_DIR, "rev-parse", "--git-dir"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None
    git_dir = out.strip()
    if not git_dir:
        return None
    if not os.path.isabs(git_dir):
        git_dir = os.path.join(SERVER_DIR, git_dir)
    return os.path.join(os.path.abspath(git_dir), "hooks")


def check_precommit_hook(report):
    """检测本地 pre-commit 快速反馈门禁是否已安装（只读；不安装、不改任何 git 配置）。

    - 非 git 仓库或无 git 可用：INFO 跳过（CI 为权威变更接收门禁，pre-commit 仅本地可选）。
    - git 仓库但未安装钩子：WARN，提示 `make install-hooks`（可选、非阻塞）。
    - 已安装：OK。
    仅产出报告行；WARN/INFO 均不影响退出码，故不改变 doctor 与 cmd/main 的启动行为。
    """
    hooks_dir = _git_hooks_dir()
    if hooks_dir is None:
        report.add(
            INFO,
            "pre-commit 钩子",
            "非 git 仓库或无 git 可用（如生产部署），跳过——CI 为权威变更接收门禁",
        )
        return
    if os.path.isfile(os.path.join(hooks_dir, "pre-commit")):
        report.add(
            OK, "pre-commit 钩子", "已安装（提交前自动 lint + 按路由跑对应测试）"
        )
    else:
        report.add(
            WARN,
            "pre-commit 钩子",
            "未安装（可选快速反馈）：`make install-hooks` 可启用；CI 为权威变更接收门禁",
        )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="NovelManager 启动前健康检查（只读诊断，不改动运行脚本行为）",
    )
    parser.add_argument(
        "--dev",
        action="store_true",
        help="模拟本地开发默认：未显式设置时 DATA_DIR=app/test_data 且 DEV_MODE=true",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="指定要检查的端口（默认按 PORT > TRIM_SERVICE_PORT > 5000 解析）",
    )
    args = parser.parse_args(argv)

    # 保持终端本地编码（Windows 控制台 gbk / Linux·fnOS utf-8 均能正确显示），
    # 仅追加 errors="replace" 兜底，确保任何终端下都不会因编码抛异常中断。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass

    resolved = resolve_env(args)
    port, port_source = resolve_port(args)

    report = Report()
    print("NovelManager 健康检查 (doctor) — 只读诊断")
    print("运行方式参考：本地开发 run_dev.py / fnOS 生产 cmd/main（python312 运行时）")

    report.section("运行时")
    check_python(report)

    report.section("环境变量")
    check_env(report, resolved)

    report.section("数据目录")
    check_dir(report, "DATA_DIR", resolved["DATA_DIR"])
    check_dir(report, "UPLOAD_DIR", resolved["UPLOAD_DIR"])
    check_dir(report, "LIBRARY_DIR", resolved["LIBRARY_DIR"])

    report.section("依赖")
    check_deps(report)

    report.section("端口")
    check_port(report, port, port_source)

    report.section("开发门禁（本地快速反馈，可选）")
    check_precommit_hook(report)

    report.render()

    print()
    print(
        f"汇总：{report.ok} 项通过，{report.warn} 项警告，{report.fail} 项失败"
    )
    if report.fail:
        print("结果：存在阻塞问题（FAIL），请先修复后再启动。")
        return 1
    if report.warn:
        print("结果：可启动，但存在提醒项（WARN），建议关注。")
        return 0
    print("结果：全部通过，可以启动。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""检查路由表 —— 把 AGENTS.md 第五节“改动 X → 跑 Y”落成可执行映射。

本模块是**纯函数 / 无副作用**的单一事实来源（single source of truth）：
给定一组“发生改动的文件路径”，计算出应当运行哪些 pytest 目标。它不读取 git、
不执行 pytest、不打印，从而可被 ``tests/test_check_routing.py`` 直接断言，
使这份“文档化路由”获得**可回归验证**的守护（改动路由表即被测试锁定）。

真正的执行与 git 集成在同目录的 ``run_checks.py``（CLI）与 ``hooks/pre-commit``
（钩子）中；三者共用本模块，保证 Makefile 目标、pre-commit 钩子、单元测试对同一
份映射达成一致。

映射依据（相对仓库根，见 AGENTS.md）：
- 第五节“任务 → 检查路由”表；
- 第四节“高风险区”（文件上传覆盖 test_chapter_split + test_ad_filter +
  test_upload_validation——后者直接回归 _validate_upload_file 与 process_upload 的
  python-magic MIME 闸门，并把 routes/books.py 也映射到该用例；网关鉴权 →
  test_security；网关 socket 绑定 cmd/main + app/ui/config → test_gateway_binding）。

设计原则：**保守优先**——凡是“可能影响全局”的改动（模型、应用工厂、共享 fixture、
依赖清单，或任何未单独建档的 server 端 Python 源码）一律回退到 **完整测试套件**，
宁可多跑也不漏跑；仅在已建立直接回归用例的高风险区（如 routes/books.py 的上传校验）
才映射到对应子集。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Tuple

# ── 决策类型 ─────────────────────────────────────────────────────────────────
KIND_SPECIFIC = "specific"   # 命中具体映射：运行给定的 test 目标子集
KIND_FULL = "full"           # 触发完整测试套件（保守回退）
KIND_PACKAGING = "packaging"  # 需外部工具（fnpack / appcenter-cli），无自动化测试
KIND_IGNORE = "ignore"       # 文档 / 图标 / 报告等，不触发任何测试

# ── 具体文件 → 测试子集（server 相对路径为键，值为 server 相对 test 路径）──────
# 键：相对 novel-manager/app/server/ 的路径；值：可直接交给 pytest 的 test 路径。
SPECIFIC_ROUTES = {
    # 文件上传高风险区（AGENTS.md 第四节 #1）：
    # - 分章 + 广告清洗随上传触发；
    # - 上传校验（扩展名/大小 + python-magic 真实 MIME）由 test_upload_validation 直接回归。
    "services/upload_service.py": [
        "tests/test_chapter_split.py",
        "tests/test_ad_filter.py",
        "tests/test_upload_validation.py",
    ],
    # 书籍上传路由 _validate_upload_file（扩展名/大小白名单）→ 上传校验直接回归
    "routes/books.py": ["tests/test_upload_validation.py"],
    "utils/ad_filter.py": ["tests/test_ad_filter.py"],
    # 导出（第五节）：EPUB 构建 + 导出服务共用同一套用例
    "utils/epub_builder.py": ["tests/test_epub_builder.py"],
    "services/export_service.py": ["tests/test_epub_builder.py"],
    # CSRF / 网关认证（第四节 #3、第五节）
    "utils/security.py": ["tests/test_security.py"],
    # 文本工具（第五节）
    "utils/text_utils.py": ["tests/test_text_utils.py"],
    # 检查路由载体自守护：改动路由/执行脚本即跑其回归测试
    "scripts/check_routing.py": ["tests/test_check_routing.py"],
    "scripts/run_checks.py": ["tests/test_check_routing.py"],
}

# 网关 socket 绑定一致性（AGENTS.md 第四节 #4）：cmd/main 与 app/ui/config 任一处
# 改动都要同步——两者均映射到 test_gateway_binding.py。键为“FPK 根相对”路径尾。
FPK_GATEWAY_ROUTES = {
    "cmd/main": ["tests/test_gateway_binding.py"],
    "app/ui/config": ["tests/test_gateway_binding.py"],
}

# 生命周期数据安全闸门（最高危、不可逆）：卸载删数据 / 升级备份与完整性判定。
# 这些脚本的判定条件与环境变量名一旦回归即造成删库或恢复失灵，故由
# test_lifecycle_guard.py 从脚本提取纯逻辑并断言（同网关绑定两端契约的做法）。
FPK_LIFECYCLE_ROUTES = {
    "cmd/uninstall_callback": ["tests/test_lifecycle_guard.py"],
    "cmd/upgrade_init": ["tests/test_lifecycle_guard.py"],
    "cmd/upgrade_callback": ["tests/test_lifecycle_guard.py"],
}

# server 端强制完整套件的非 .py 文件
_SERVER_FULL_FILES = {"requirements.txt", "requirements-dev.txt", "pytest.ini"}

# 被视为“server 相对”的顶层目录（用于裸路径/手动 --changed 的稳健识别）
_SERVER_DIRS = ("utils/", "services/", "routes/", "models/", "tests/", "scripts/")


@dataclass
class Decision:
    """单个文件的路由决策。"""

    path: str
    kind: str
    targets: List[str] = field(default_factory=list)
    hint: str = ""


@dataclass
class RoutingPlan:
    """一组改动文件的聚合执行计划。"""

    mode: str  # "full" | "targeted" | "noop"
    test_targets: List[str]
    decisions: List[Decision]

    @property
    def packaging_notes(self) -> List[Decision]:
        return [d for d in self.decisions if d.kind == KIND_PACKAGING]

    @property
    def ignored(self) -> List[Decision]:
        return [d for d in self.decisions if d.kind == KIND_IGNORE]

    def pytest_args(self) -> Optional[List[str]]:
        """返回应传给 ``pytest`` 的路径参数。

        - full     → ``[]``（不加过滤，运行完整套件）；
        - targeted → 具体 test 路径列表；
        - noop     → ``None``（无需运行）。
        """
        if self.mode == "full":
            return []
        if self.mode == "targeted":
            return list(self.test_targets)
        return None


# ── 路径归一 ─────────────────────────────────────────────────────────────────
def _norm(path: str) -> str:
    p = path.replace("\\", "/").strip()
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def _server_rel(norm: str) -> Optional[str]:
    """把路径转换为 ``novel-manager/app/server/`` 相对形式；非 server 路径返回 None。

    同时兼容三种输入：仓库根相对（git diff 输出）、``app/server/`` 前缀、以及从
    server 目录手动传入的裸相对路径（如 ``utils/security.py``）。
    """
    key = "app/server/"
    i = norm.find(key)
    if i != -1:
        return norm[i + len(key):]
    if norm.startswith("novel-manager/"):
        return None  # FPK 层路径（cmd/ config/ wizard/ manifest / app/ui ...）
    # 裸路径：仅当命中已知 server 顶层目录时才视为 server 相对，避免误判
    if norm.startswith(_SERVER_DIRS):
        return norm
    return None


def _suffix_match(norm: str, tail: str) -> bool:
    """尾段匹配：兼容“仓库根相对”与“裸/短”两种输入。"""
    return norm == tail or norm.endswith("/" + tail) or tail.endswith("/" + norm)


# ── 单文件决策 ───────────────────────────────────────────────────────────────
def _decide(path: str) -> Decision:
    norm = _norm(path)
    srel = _server_rel(norm)

    if srel is not None:
        return _decide_server(path, srel)
    return _decide_fpk(path, norm)


def _decide_server(path: str, srel: str) -> Decision:
    # 1) 命中具体映射
    if srel in SPECIFIC_ROUTES:
        return Decision(path, KIND_SPECIFIC, list(SPECIFIC_ROUTES[srel]),
                        f"具体路由 → {', '.join(SPECIFIC_ROUTES[srel])}")
    # 2) 测试文件：改动测试自身即重跑该测试；conftest 影响全局 → 完整套件
    m = re.match(r"tests/(test_[^/]+\.py)$", srel)
    if m:
        return Decision(path, KIND_SPECIFIC, [f"tests/{m.group(1)}"], "改动测试自身 → 重跑该用例")
    if srel == "tests/conftest.py":
        return Decision(path, KIND_FULL, [], "共享 fixture 影响全局 → 完整套件")
    # 3) 依赖/pytest 配置 → 完整套件
    if srel in _SERVER_FULL_FILES:
        return Decision(path, KIND_FULL, [], "依赖/测试配置变更 → 完整套件")
    # 4) 任何未单独建档的 server 端 Python 源码（app.py/config.py/models/routes/…）
    #    保守回退到完整套件
    if srel.endswith(".py"):
        return Decision(path, KIND_FULL, [], "未单独建档的源码改动 → 完整套件（保守）")
    # 5) 其余（Makefile / .env.example / 文档等）不触发测试
    return Decision(path, KIND_IGNORE, [], "非测试相关（server）")


def _decide_fpk(path: str, norm: str) -> Decision:
    # 网关 socket 绑定一致性
    for tail, targets in FPK_GATEWAY_ROUTES.items():
        if _suffix_match(norm, tail):
            return Decision(path, KIND_SPECIFIC, list(targets),
                            "网关绑定一致性 → tests/test_gateway_binding.py")
    # 生命周期数据安全闸门（卸载删数据 / 升级备份与完整性判定）
    for tail, targets in FPK_LIFECYCLE_ROUTES.items():
        if _suffix_match(norm, tail):
            return Decision(path, KIND_SPECIFIC, list(targets),
                            "生命周期数据安全闸门 → tests/test_lifecycle_guard.py")
    # 其余生命周期脚本：需 appcenter-cli 全流程，无自动化测试
    if norm.startswith("cmd/") or "/cmd/" in norm:
        return Decision(path, KIND_PACKAGING, [], "生命周期脚本 → 需 appcenter-cli 安装/升级/卸载全流程")
    # 打包清单 / 权限资源 / 向导 / 桌面入口资源：需 fnpack 重新打包并走安装向导
    if _suffix_match(norm, "manifest"):
        return Decision(path, KIND_PACKAGING, [], "打包清单 → 需 fnpack 重新打包")
    if norm.startswith("config/") or "/config/" in norm:
        return Decision(path, KIND_PACKAGING, [], "权限/资源配置 → 需 fnpack 重新打包")
    if norm.startswith("wizard/") or "/wizard/" in norm:
        return Decision(path, KIND_PACKAGING, [], "安装/卸载向导 → 需 fnpack 重新打包")
    if "/app/ui/" in norm or norm.startswith("app/ui/"):
        return Decision(path, KIND_PACKAGING, [], "桌面入口资源 → 需 fnpack 重新打包")
    # 文档 / 图标 / 报告 / 许可证等
    return Decision(path, KIND_IGNORE, [], "非测试相关（文档/资源）")


# ── 聚合 ─────────────────────────────────────────────────────────────────────
def route_paths(paths: Iterable[str]) -> RoutingPlan:
    """把一组改动路径聚合成执行计划。

    规则：任一文件触发 ``full`` 则整体运行完整套件（覆盖具体子集）；否则取所有
    具体目标的并集；若无任何可测目标（仅文档/打包/忽略）则为 ``noop``。
    """
    decisions: List[Decision] = []
    targets: List[str] = []
    seen = set()
    has_full = False

    for p in paths:
        if not p or not p.strip():
            continue
        d = _decide(p)
        decisions.append(d)
        if d.kind == KIND_FULL:
            has_full = True
        elif d.kind == KIND_SPECIFIC:
            for t in d.targets:
                if t not in seen:
                    seen.add(t)
                    targets.append(t)

    if has_full:
        return RoutingPlan("full", [], decisions)
    if targets:
        return RoutingPlan("targeted", sorted(targets), decisions)
    return RoutingPlan("noop", [], decisions)


def describe_plan(plan: RoutingPlan) -> str:
    """把计划渲染成人类可读的多行文本（供 CLI / 钩子打印）。"""
    lines: List[str] = []
    for d in plan.decisions:
        lines.append(f"  {d.path}\n      → {d.hint}")
    header: List[str] = []
    if plan.mode == "full":
        header.append("[路由] 触发完整测试套件（存在全局性/未建档改动）")
    elif plan.mode == "targeted":
        header.append("[路由] 目标用例：" + " ".join(plan.test_targets))
    else:
        header.append("[路由] 无匹配测试（仅文档/打包/非代码改动）")
    return "\n".join(header + lines)


def _self_check(argv: Optional[List[str]] = None) -> int:
    """便捷入口：``python check_routing.py path...`` 打印路由，不运行测试。"""
    import sys

    args = argv if argv is not None else sys.argv[1:]
    plan = route_paths(args)
    print(describe_plan(plan))
    return 0


if __name__ == "__main__":  # pragma: no cover - 便捷手测
    raise SystemExit(_self_check())

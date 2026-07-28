# -*- coding: utf-8 -*-
"""检查路由表 —— 把 AGENTS.md 第五节“改动 X → 跑 Y”落成可执行映射。

本模块是**纯函数 / 无副作用**的单一事实来源（single source of truth）：
给定一组“发生改动的文件路径”，计算出应当运行哪些 pytest 目标（以及 static/js 下的
前端脚本应交给 eslint 的 JS lint 目标——独立于 pytest 的轻量前端门禁）。它不读取 git、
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
from typing import Dict, Iterable, List, Optional, Set

# ── 决策类型 ─────────────────────────────────────────────────────────────────
KIND_SPECIFIC = "specific"   # 命中具体映射：运行给定的 test 目标子集
KIND_FULL = "full"           # 触发完整测试套件（保守回退）
KIND_PACKAGING = "packaging"  # 需外部工具（fnpack / appcenter-cli），无自动化测试
KIND_IGNORE = "ignore"       # 文档 / 图标 / 报告等，不触发任何测试
KIND_JS_LINT = "js-lint"     # 前端脚本（static/js/*.js）→ eslint 静态检查（非 pytest）
KIND_JS_TEST = "js-test"     # 前端页面脚本 → node:test 行为验证（非 pytest）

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
    # 书籍路由双闸门：
    # - 上传校验 _validate_upload_file（扩展名/大小白名单）→ test_upload_validation 直接回归；
    # - 授权/删除端点（DELETE /api/books/<id> 的 @require_admin 接线）→
    #   test_security 的 TestBooksDeleteEndpointAuthorization 直接回归。
    "routes/books.py": [
        "tests/test_upload_validation.py",
        "tests/test_security.py",
    ],
    "utils/ad_filter.py": ["tests/test_ad_filter.py"],
    # 导出（第四节 #2、第五节）：EPUB 构建 → test_epub_builder；
    # 导出服务（EPUB/TXT(zip) 生成与格式分发）另有 test_export 直接回归，两者并跑。
    "utils/epub_builder.py": ["tests/test_epub_builder.py"],
    "services/export_service.py": [
        "tests/test_epub_builder.py",
        "tests/test_export.py",
    ],
    # 阅读进度（第五节）：路由 + 服务由 test_progress 端到端回归
    "routes/progress.py": ["tests/test_progress.py"],
    "services/reading_service.py": ["tests/test_progress.py"],
    # CSRF / 网关认证（第四节 #3、第五节）
    "utils/security.py": ["tests/test_security.py"],
    # 文本工具（第五节）
    "utils/text_utils.py": ["tests/test_text_utils.py"],
    # 搜索增强（关键词拆分/拼音/同义词，第五节）
    "utils/search_utils.py": ["tests/test_search_utils.py"],
    # 检查路由载体自守护：改动路由/执行脚本即跑其回归测试
    "scripts/check_routing.py": ["tests/test_check_routing.py"],
    "scripts/run_checks.py": ["tests/test_check_routing.py"],
}

# 网关 socket 绑定一致性（AGENTS.md 第四节 #4）：cmd/main 与 app/ui/config 任一处
# 改动都要同步——两者均映射到 test_gateway_binding.py。键为“FPK 根相对”路径尾。
# cmd/main 另承载三级端口优先级链（settings.conf PORT > TRIM_SERVICE_PORT > 5000），
# 故并跑 test_port_contract.py（键在各具体路由表间须唯一，目标合并在此登记）。
FPK_GATEWAY_ROUTES = {
    "cmd/main": [
        "tests/test_gateway_binding.py",
        "tests/test_port_contract.py",
    ],
    "app/ui/config": ["tests/test_gateway_binding.py"],
}

# 打包面跨文件端口一致性契约：manifest 的 service_port 与 cmd/install_callback /
# cmd/config_callback 写入 settings.conf 的 PORT 键、向导缺省值两端对齐，任一处漂移
# 即监听错端口或配置覆盖失效——由 test_port_contract.py 从清单/脚本提取纯逻辑断言
# （同网关绑定/生命周期闸门的做法），缩小“仅提示（需外部工具）”路由的盲区。
# manifest 键取仓库根相对形式（文档表路径记号须含“/”方可被漂移守护解析）。
FPK_PORT_ROUTES = {
    "novel-manager/manifest": ["tests/test_port_contract.py"],
    "cmd/install_callback": ["tests/test_port_contract.py"],
    "cmd/config_callback": ["tests/test_port_contract.py"],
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

# 前端页面脚本行为验证路由：具有专门 node:test 用例的页面脚本。
# 键：server 相对路径；值：node --test 可接受的测试文件路径（server 相对）。
# 这些文件仍同时走 eslint 门禁（KIND_JS_LINT），但额外路由到行为测试。
JS_TEST_ROUTES: Dict[str, List[str]] = {
    "static/js/pages/upload.js": ["tests/js/test_upload.mjs"],
    "static/js/pages/reader.js": ["tests/js/test_reader.mjs"],
}

# 被视为“server 相对”的顶层目录（用于裸路径/手动 --changed 的稳健识别）。
# 含 static/：使裸路径 static/js/*.js 也能被识别为 server 相对并路由到 eslint。
_SERVER_DIRS = ("utils/", "services/", "routes/", "models/", "tests/", "scripts/", "static/")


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

    @property
    def js_lint_targets(self) -> List[str]:
        """本次改动涉及的 static/js 前端脚本（server 相对路径，供 eslint 使用）。

        独立于 ``test_targets``（pytest）：前端脚本走 eslint 而非 pytest，故单列一路。
        去重并保持出现顺序。
        """
        seen: Set[str] = set()
        out: List[str] = []
        for d in self.decisions:
            if d.kind in (KIND_JS_LINT, KIND_JS_TEST):
                for t in d.targets:
                    if t not in seen and t.startswith("static/"):
                        seen.add(t)
                        out.append(t)
        return out

    @property
    def js_test_targets(self) -> List[str]:
        """本次改动涉及的前端行为测试文件（server 相对路径，供 node --test 使用）。

        独立于 ``test_targets``（pytest）和 ``js_lint_targets``（eslint）。
        去重并保持出现顺序。
        """
        seen: Set[str] = set()
        out: List[str] = []
        for d in self.decisions:
            if d.kind == KIND_JS_TEST:
                for t in d.targets:
                    if t not in seen and not t.startswith("static/"):
                        seen.add(t)
                        out.append(t)
        return out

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


# ── 复发失败 → 路由/规则更新 台账（纵向可核查）─────────────────────────────────
# 目的：在“检查路由”之上建立**最小且归属明确**的纵向审计线索。每当某类失败（或反复
# 出现的诊断摩擦 / 文档-代码漂移）在多次改动中复发，并因此促成一次路由/规则更新
# （新增或改写 SPECIFIC_ROUTES / FPK_*_ROUTES，或收敛保守回退边界），即在此登记一条：
#   复发失败症状  →  对应的路由/规则更新  →  命中的真实路由键 + 落地窗口。
#
# 归属与校验：本台账与路由表同居 check_routing.py（单一事实来源），并由
# tests/test_check_routing.py 锁定——每条 route_key 必须命中当前真实路由表并与实际路由
# 一致，使“台账 = 可核查事实”而非自由文本；路由被删除/改写而台账未同步时测试即失败，
# 从而在“路由更新后仍锁定映射”。据 window 字段，下一评审窗口可比对“复发失败被路由
# 收敛”的条数与效果。
#
# 边界：这是既有路由的**审计线索**，不是新增的评审维度，也不绕过既有路由；新增条目时
# 请沿用真实 route_key，不要在此展开新的分类体系。
@dataclass(frozen=True)
class LedgerEntry:
    """一条“复发失败 → 路由/规则更新”登记。

    - ``window``：落地窗口标识（评审/迭代，如 ``2026-07``），用于跨窗口可比统计；
    - ``recurring_failure``：反复出现的失败 / 诊断摩擦症状（人类可读）；
    - ``rule_update``：为收敛该失败所做的路由/规则更新（人类可读）；
    - ``route_key``：更新命中的真实路由键（须存在于路由表；由自锁测试校验）。
    """

    window: str
    recurring_failure: str
    rule_update: str
    route_key: str


ROUTING_LEDGER: List[LedgerEntry] = [
    LedgerEntry(
        window="2026-07",
        recurring_failure=(
            "上传校验（扩展名/大小/真实 MIME）回归时被保守回退到完整套件，"
            "反复出现“失败定位慢、反馈冗长”的诊断摩擦"
        ),
        rule_update=(
            "补齐 test_upload_validation 直接回归 _validate_upload_file，"
            "并把 routes/books.py 由回退全量收敛为具体路由"
        ),
        route_key="routes/books.py",
    ),
    LedgerEntry(
        window="2026-07",
        recurring_failure=(
            "AGENTS.md 第五节文档表与 check_routing.py 代码映射易被单方面改动而悄然漂移"
        ),
        rule_update=(
            "check_routing 载体自守护 + test_check_routing 双向漂移比对，路由载体改动即回归"
        ),
        route_key="scripts/check_routing.py",
    ),
    LedgerEntry(
        window="2026-07",
        recurring_failure=(
            "routes/books.py 的授权/删除端点（DELETE /api/books/<id> 的 require_admin）"
            "改动仅路由到上传校验用例，授权接线回归在本地检查路由中无直接反馈"
        ),
        rule_update=(
            "test_security 补 TestBooksDeleteEndpointAuthorization 直接回归真实删除端点的"
            "401/403/200 授权接线，并把 routes/books.py 路由扩为上传校验 + 安全用例双目标"
        ),
        route_key="routes/books.py",
    ),
    LedgerEntry(
        window="2026-07",
        recurring_failure=(
            "manifest service_port 与 cmd/* 端口写入/三级优先级契约跨文件漂移时，"
            "路由仅给“需 fnpack/appcenter-cli”提示，无自动化回归，本地检查存在盲区"
        ),
        rule_update=(
            "新增 test_port_contract 从清单/脚本提取纯逻辑断言端口契约"
            "（settings.conf PORT > TRIM_SERVICE_PORT > 5000），并把 manifest 与"
            "cmd/install_callback、cmd/config_callback 由打包提示收敛为具体路由，"
            "cmd/main 并跑网关绑定 + 端口契约双目标"
        ),
        route_key="novel-manager/manifest",
    ),
]


def known_route_map() -> Dict[str, List[str]]:
    """当前所有“具体路由”键 → 测试目标（四张具体路由表的并集）。"""
    merged: Dict[str, List[str]] = {}
    for table in (SPECIFIC_ROUTES, FPK_GATEWAY_ROUTES, FPK_LIFECYCLE_ROUTES,
                  FPK_PORT_ROUTES):
        for key, targets in table.items():
            merged[key] = list(targets)
    return merged


def known_route_keys() -> Set[str]:
    """当前真实存在的具体路由键集合（台账 route_key 的合法取值域）。"""
    return set(known_route_map())


def ledger_route_keys() -> Set[str]:
    """台账中引用的非空 route_key 集合（供自锁测试校验其均命中真实路由）。"""
    return {e.route_key for e in ROUTING_LEDGER if e.route_key}


def ledger_windows() -> List[str]:
    """台账去重后的落地窗口（保持出现顺序），供下一评审窗口做可比统计。"""
    seen: Set[str] = set()
    windows: List[str] = []
    for e in ROUTING_LEDGER:
        if e.window not in seen:
            seen.add(e.window)
            windows.append(e.window)
    return windows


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
    # 4.5) 前端脚本：static/js 下的 .js
    #      a) 有专门行为测试的页面脚本 → eslint + node:test（KIND_JS_TEST）
    #      b) 无专门测试的脚本 → 仅 eslint 静态检查（KIND_JS_LINT）
    if srel.startswith("static/js/") and srel.endswith(".js"):
        if srel in JS_TEST_ROUTES:
            # targets 同时包含源文件路径（供 eslint）和测试文件路径（供 node --test）
            targets = [srel] + list(JS_TEST_ROUTES[srel])
            return Decision(path, KIND_JS_TEST, targets,
                            f"前端脚本 → eslint + node:test（{srel}）")
        return Decision(path, KIND_JS_LINT, [srel], f"前端脚本 → eslint（{srel}）")
    # 5) 其余（Makefile / .env.example / 文档等）不触发测试
    return Decision(path, KIND_IGNORE, [], "非测试相关（server）")


def _decide_fpk(path: str, norm: str) -> Decision:
    # 网关 socket 绑定一致性（cmd/main 另含端口优先级契约，目标已合并登记）
    for tail, targets in FPK_GATEWAY_ROUTES.items():
        if _suffix_match(norm, tail):
            return Decision(path, KIND_SPECIFIC, list(targets),
                            f"网关绑定/端口契约 → {', '.join(targets)}")
    # 生命周期数据安全闸门（卸载删数据 / 升级备份与完整性判定）
    for tail, targets in FPK_LIFECYCLE_ROUTES.items():
        if _suffix_match(norm, tail):
            return Decision(path, KIND_SPECIFIC, list(targets),
                            "生命周期数据安全闸门 → tests/test_lifecycle_guard.py")
    # 打包面端口一致性契约（manifest service_port ↔ cmd/* 端口写入/优先级）
    for tail, targets in FPK_PORT_ROUTES.items():
        if _suffix_match(norm, tail):
            return Decision(path, KIND_SPECIFIC, list(targets),
                            "打包端口契约 → tests/test_port_contract.py")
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
        header.append("[路由] 无匹配 pytest 用例（仅文档/打包/前端/非代码改动）")
    if plan.js_lint_targets:
        header.append("[路由] 前端脚本 eslint：" + " ".join(plan.js_lint_targets))
    if plan.js_test_targets:
        header.append("[路由] 前端行为测试 node:test：" + " ".join(plan.js_test_targets))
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

# -*- coding: utf-8 -*-
"""检查路由载体的回归测试 —— 锁定 AGENTS.md 第五节“改动 X → 跑 Y”映射。

这些用例把“文档化的检查路由”变成**可回归验证**的契约：一旦有人改动
``scripts/check_routing.py`` 的映射而偏离 AGENTS.md 第四/五节，本测试即失败，
从而守护“检查路由载体”本身。它们是纯断言，不运行子进程、不触碰 git。
"""
import os
import re
import sys

# 让 `import check_routing` 可用（scripts/ 不是包，直接加入 sys.path）
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)
_SCRIPTS_DIR = os.path.join(_SERVER_DIR, "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

# AGENTS.md 位于仓库根（server 目录上溯三层：server → app → novel-manager → 仓库根）
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_SERVER_DIR)))
_AGENTS_MD = os.path.join(_REPO_ROOT, "AGENTS.md")

from check_routing import (  # noqa: E402
    FPK_GATEWAY_ROUTES,
    FPK_LIFECYCLE_ROUTES,
    FPK_PORT_ROUTES,
    JS_TEST_ROUTES,
    KIND_JS_LINT,
    KIND_JS_TEST,
    ROUTING_LEDGER,
    SPECIFIC_ROUTES,
    known_route_keys,
    known_route_map,
    ledger_route_keys,
    ledger_windows,
    route_paths,
)


def _targets(*paths):
    return set(route_paths(list(paths)).test_targets)


def _mode(*paths):
    return route_paths(list(paths)).mode


def _js_targets(*paths):
    return list(route_paths(list(paths)).js_lint_targets)


# ── 具体映射（第五节逐行）──────────────────────────────────────────────────────
def test_upload_service_routes_to_chapter_split_and_ad_filter():
    # 文件上传高风险区（第四节 #1）：分章 + 广告清洗 + 上传/MIME 校验直接回归
    t = _targets("novel-manager/app/server/services/upload_service.py")
    assert t == {
        "tests/test_chapter_split.py",
        "tests/test_ad_filter.py",
        "tests/test_upload_validation.py",
    }


def test_ad_filter_routes_to_ad_filter_test():
    assert _targets("novel-manager/app/server/utils/ad_filter.py") == {"tests/test_ad_filter.py"}


def test_routes_books_routes_to_upload_validation_and_security():
    # 第四节 #1/#3 / 第五节：routes/books.py 双闸门——上传校验（_validate_upload_file）
    # 由 test_upload_validation 直接回归；授权/删除端点（DELETE /api/books/<id> 的
    # @require_admin 接线）由 test_security 的 TestBooksDeleteEndpointAuthorization
    # 直接回归，两者并跑而非回退全量。
    t = "novel-manager/app/server/routes/books.py"
    assert _targets(t) == {"tests/test_upload_validation.py", "tests/test_security.py"}
    assert _mode(t) == "targeted"


def test_epub_builder_routes_to_epub_test():
    assert _targets("novel-manager/app/server/utils/epub_builder.py") == {"tests/test_epub_builder.py"}


def test_export_service_routes_to_epub_and_export_tests():
    # 导出服务（高风险区 #2）：EPUB 构建用例之外，另有 test_export 直接回归
    # EPUB/TXT(zip) 生成与格式分发，两者并跑。
    assert _targets("novel-manager/app/server/services/export_service.py") == {
        "tests/test_epub_builder.py",
        "tests/test_export.py",
    }


def test_progress_route_and_reading_service_route_to_progress_test():
    # 阅读进度：路由 + 服务由 test_progress 端到端回归，不再回退全量。
    assert _targets("novel-manager/app/server/routes/progress.py") == {"tests/test_progress.py"}
    assert _targets("novel-manager/app/server/services/reading_service.py") == {"tests/test_progress.py"}
    assert _mode("novel-manager/app/server/routes/progress.py") == "targeted"


def test_security_routes_to_security_test():
    assert _targets("novel-manager/app/server/utils/security.py") == {"tests/test_security.py"}


def test_text_utils_routes_to_text_utils_test():
    assert _targets("novel-manager/app/server/utils/text_utils.py") == {"tests/test_text_utils.py"}


def test_search_utils_routes_to_search_utils_test():
    # 搜索增强（关键词拆分/拼音/同义词）：已建立直接回归用例。
    assert _targets("novel-manager/app/server/utils/search_utils.py") == {"tests/test_search_utils.py"}


def test_cmd_main_routes_to_gateway_binding_and_port_contract():
    # 网关 socket 绑定一致性（第四节 #4）+ 三级端口优先级契约（settings.conf PORT >
    # TRIM_SERVICE_PORT > 5000）：cmd/main 同时承载两份跨文件契约，双目标并跑。
    assert _targets("novel-manager/cmd/main") == {
        "tests/test_gateway_binding.py",
        "tests/test_port_contract.py",
    }


def test_ui_config_routes_to_gateway_binding_test():
    assert _targets("novel-manager/app/ui/config") == {"tests/test_gateway_binding.py"}


# ── 生命周期数据安全闸门（卸载删数据 / 升级备份与完整性判定）──────────────────────
def test_uninstall_callback_routes_to_lifecycle_guard():
    assert _targets("novel-manager/cmd/uninstall_callback") == {"tests/test_lifecycle_guard.py"}


def test_upgrade_init_routes_to_lifecycle_guard():
    assert _targets("novel-manager/cmd/upgrade_init") == {"tests/test_lifecycle_guard.py"}


def test_upgrade_callback_routes_to_lifecycle_guard():
    assert _targets("novel-manager/cmd/upgrade_callback") == {"tests/test_lifecycle_guard.py"}


# ── 打包面端口一致性契约（manifest service_port ↔ cmd/* 端口写入/优先级）────────
def test_manifest_routes_to_port_contract():
    # manifest 的 service_port 不再只是“仅提示（需 fnpack）”盲区：改动即跑端口契约回归。
    assert _targets("novel-manager/manifest") == {"tests/test_port_contract.py"}
    assert _mode("novel-manager/manifest") == "targeted"


def test_install_callback_routes_to_port_contract():
    assert _targets("novel-manager/cmd/install_callback") == {"tests/test_port_contract.py"}


def test_config_callback_routes_to_port_contract():
    assert _targets("novel-manager/cmd/config_callback") == {"tests/test_port_contract.py"}


def test_other_lifecycle_scripts_remain_packaging_only():
    # 未建档的其余生命周期脚本仍回退到「需 appcenter-cli」打包提示（无自动化测试）
    plan = route_paths(["novel-manager/cmd/install_init"])
    assert plan.mode == "noop"
    assert len(plan.packaging_notes) == 1


# ── 保守回退到完整套件 ─────────────────────────────────────────────────────────
def test_models_change_triggers_full_suite():
    assert _mode("novel-manager/app/server/models/book.py") == "full"


def test_app_factory_change_triggers_full_suite():
    assert _mode("novel-manager/app/server/app.py") == "full"


def test_requirements_change_triggers_full_suite():
    assert _mode("novel-manager/app/server/requirements.txt") == "full"


def test_conftest_change_triggers_full_suite():
    assert _mode("novel-manager/app/server/tests/conftest.py") == "full"


def test_unmapped_service_triggers_full_suite():
    # 未单独建档的服务源码（保守）
    assert _mode("novel-manager/app/server/services/book_service.py") == "full"


# ── 载体自守护：改动路由脚本即跑其回归测试 ─────────────────────────────────────
def test_routing_scripts_guard_themselves():
    assert _targets("novel-manager/app/server/scripts/check_routing.py") == {"tests/test_check_routing.py"}
    assert _targets("novel-manager/app/server/scripts/run_checks.py") == {"tests/test_check_routing.py"}


# ── 改动测试自身 → 重跑该测试 ──────────────────────────────────────────────────
def test_editing_a_test_reruns_itself():
    assert _targets("novel-manager/app/server/tests/test_security.py") == {"tests/test_security.py"}


# ── 聚合语义 ───────────────────────────────────────────────────────────────────
def test_union_of_specific_targets():
    t = _targets(
        "novel-manager/app/server/utils/security.py",
        "novel-manager/app/server/utils/ad_filter.py",
    )
    assert t == {"tests/test_security.py", "tests/test_ad_filter.py"}


def test_full_supersedes_specific():
    # 任一文件触发 full，则整体运行完整套件
    plan = route_paths([
        "novel-manager/app/server/utils/security.py",
        "novel-manager/app/server/models/book.py",
    ])
    assert plan.mode == "full"
    assert plan.pytest_args() == []  # 空参数 = 完整套件


# ── 文档 / 打包 / 无关改动 ─────────────────────────────────────────────────────
def test_docs_only_change_is_noop():
    assert _mode("AGENTS.md") == "noop"
    assert _mode("README.md") == "noop"


def test_report_artifacts_are_noop():
    assert _mode(".qoder/better-loop/2026-07-22/135840-fn_novel_manager/findings.json") == "noop"


def test_packaging_change_is_noop_but_noted():
    # manifest 已收敛为具体路由（见端口契约用例）；权限/资源与向导仍为打包提示。
    plan = route_paths(["novel-manager/config/privilege", "novel-manager/wizard/install"])
    assert plan.mode == "noop"
    assert len(plan.packaging_notes) == 2  # 有打包提示，但无自动化测试


def test_no_changes_is_noop():
    assert _mode() == "noop"


# ── 输入形态稳健性：裸/server 相对路径应与仓库根相对路径同解 ────────────────────
def test_bare_server_relative_paths_supported():
    assert _targets("utils/security.py") == {"tests/test_security.py"}
    assert _mode("models/book.py") == "full"


# ── 前端脚本 static/js → eslint（KIND_JS_LINT，独立于 pytest 路由）────────────
def test_static_js_routes_to_eslint_not_pytest():
    # 前端脚本改动不映射到 pytest（无 test 目标、mode 为 noop），而是进入 js_lint_targets。
    p = "novel-manager/app/server/static/js/common/modal.js"
    assert _targets(p) == set()          # 不触发任何 pytest 用例
    assert _mode(p) == "noop"            # 没有 pytest 目标
    assert _js_targets(p) == ["static/js/common/modal.js"]
    kinds = {d.kind for d in route_paths([p]).decisions}
    assert KIND_JS_LINT in kinds


def test_upload_js_is_a_js_lint_target():
    # 高风险区优先覆盖对象：上传交互脚本 upload.js 必须被 eslint 路由收编。
    p = "novel-manager/app/server/static/js/pages/upload.js"
    assert _js_targets(p) == ["static/js/pages/upload.js"]


def test_bare_static_js_path_supported():
    # 裸 server 相对路径与仓库根相对路径同解。
    assert _js_targets("static/js/pages/reader.js") == ["static/js/pages/reader.js"]


def test_js_lint_and_full_pytest_are_independent_axes():
    # 前端脚本 + 触发完整套件的 Python 改动：pytest 走完整套件，eslint 目标仍保留。
    plan = route_paths([
        "novel-manager/app/server/static/js/pages/upload.js",
        "novel-manager/app/server/models/book.py",
    ])
    assert plan.mode == "full"
    assert plan.pytest_args() == []       # 完整套件
    assert plan.js_lint_targets == ["static/js/pages/upload.js"]


def test_js_lint_targets_dedupe_and_keep_order():
    # 多个前端脚本：去重并保持出现顺序。
    plan = route_paths([
        "novel-manager/app/server/static/js/pages/upload.js",
        "novel-manager/app/server/static/js/common/modal.js",
        "novel-manager/app/server/static/js/pages/upload.js",
    ])
    assert plan.js_lint_targets == [
        "static/js/pages/upload.js",
        "static/js/common/modal.js",
    ]


def test_non_js_static_asset_is_ignored():
    # static 下非 .js 资源（如 css）不触发 pytest、也不进入 eslint。
    p = "novel-manager/app/server/static/css/base.css"
    assert _mode(p) == "noop"
    assert _js_targets(p) == []


def test_static_js_not_in_specific_route_keys():
    # KIND_JS_LINT 独立于 SPECIFIC_ROUTES：前端脚本不得污染台账 route_key 值域，
    # 以免被 ROUTING_LEDGER 自锁测试误当作 pytest 具体路由。
    assert "static/js/pages/upload.js" not in known_route_keys()


# ── 前端页面脚本 → node:test 行为验证（KIND_JS_TEST，eslint 之外的行为反馈层）────
def _js_test_targets(*paths):
    return list(route_paths(list(paths)).js_test_targets)


def test_upload_js_routes_to_behavior_test():
    # 上传交互脚本：eslint 静态兜底之外，还须路由到 node:test 行为用例。
    p = "novel-manager/app/server/static/js/pages/upload.js"
    plan = route_paths([p])
    assert plan.js_test_targets == ["tests/js/test_upload.mjs"]
    assert plan.js_lint_targets == ["static/js/pages/upload.js"]  # eslint 门禁保留
    assert plan.mode == "noop"                                    # 不映射 pytest
    assert {d.kind for d in plan.decisions} == {KIND_JS_TEST}


def test_reader_js_routes_to_behavior_test():
    # 阅读器交互脚本（进度保存 / AJAX 章节导航 / popstate）：同样必须有行为反馈层。
    p = "novel-manager/app/server/static/js/pages/reader.js"
    plan = route_paths([p])
    assert plan.js_test_targets == ["tests/js/test_reader.mjs"]
    assert plan.js_lint_targets == ["static/js/pages/reader.js"]
    assert plan.mode == "noop"
    assert {d.kind for d in plan.decisions} == {KIND_JS_TEST}


def test_bare_js_test_route_path_supported():
    # 裸 server 相对路径与仓库根相对路径同解（与 eslint 路由一致）。
    assert _js_test_targets("static/js/pages/reader.js") == ["tests/js/test_reader.mjs"]


def test_js_test_routes_point_to_real_files():
    # 路由两端都必须真实存在：源脚本与 node:test 用例任一缺失（未入库 / 改名未同步）
    # 都会让 run_checks 的降级策略静默跳过——本断言把该漂移钉成回归失败。
    for src, targets in JS_TEST_ROUTES.items():
        assert os.path.isfile(os.path.join(_SERVER_DIR, src)), (
            f"JS_TEST_ROUTES 源脚本不存在：{src}"
        )
        for t in targets:
            assert os.path.isfile(os.path.join(_SERVER_DIR, t)), (
                f"JS_TEST_ROUTES 测试文件不存在：{t}（路由指向不存在的文件会被静默跳过）"
            )


def test_js_test_routes_not_in_specific_route_keys():
    # KIND_JS_TEST 同样独立于 SPECIFIC_ROUTES：行为测试路由不得污染 pytest 路由值域。
    assert not (set(JS_TEST_ROUTES) & known_route_keys())


def test_all_pytest_route_targets_point_to_real_files():
    # 所有 pytest 路由目标必须真实存在（与 JS_TEST_ROUTES 的存在性守护同构）：
    # 新建路由忘提交测试文件 / 改名未同步时，本地路由会指向不存在的用例，
    # 而 CI 的 make check-all（全量、忽略路由）会静默地“少跑一份套件”——本断言
    # 在 CI 检出（checkout 仅含受版本控制文件，存在即已提交）与本地都把该
    # 漂移钉成回归失败。遵循本文件约定：纯断言、不运行子进程、不触碰 git。
    for key, targets in known_route_map().items():
        for t in targets:
            assert os.path.isfile(os.path.join(_SERVER_DIR, t)), (
                f"路由 {key} 指向不存在的测试文件：{t}（未入库/改名未同步？）"
            )


def test_static_js_doc_row_not_parsed_as_pytest_route():
    # AGENTS.md 第五节的 static/js 行故意不含 test_*.py，故不会被解析成 pytest 具体路由；
    # 若有人给该行加了 test_*.py，本断言失败，提醒同步在 check_routing 建立对应 pytest 路由。
    doc_map = parse_doc_specific_routes(_read_agents_md())
    assert not any(k.startswith("static/js") for k in doc_map), (
        "static/js 行不应被解析为 pytest 具体路由（前端走 eslint，不映射 test_*.py）。"
    )


# ══════════════════════════════════════════════════════════════════════════════
# AGENTS.md 第五节文档表 ↔ check_routing.py 具体路由 双向漂移守护
# ══════════════════════════════════════════════════════════════════════════════
# 第五节“具体路由”行（第三列标记 ✅ `make check`）与 check_routing.py 的
# SPECIFIC_ROUTES / FPK_GATEWAY_ROUTES 是同一份映射的两种表述：文档给人看、代码被
# make check / pre-commit / CI 执行。二者一旦不同步（改了代码没改文档，或反之），
# 下面的用例即失败，把“文档 = 可执行事实”钉成可回归契约。
#
# 解析策略（纯文本、无副作用，便于用合成表格回归“漂移必失败”）：
#   - 定位表头同时含“改动位置”“自动路由”的表格；
#   - 仅取第三列含“make check”的行（具体路由；“回退全量 / 仅提示”行不属于两张
#     具体路由表，跳过）；
#   - 第一列反引号中含“/”的记号视为源码/配置路径（排除 `CHAPTER_PATTERNS` 等非路径）；
#   - 第二列所有 `test_*.py` 记号归一为 `tests/test_*.py` 作为测试目标（第五节把附带
#     用例写成不带 tests/ 前缀，须统一后才能与 SPECIFIC_ROUTES 对齐）。

_MAKE_CHECK_MARK = "make check"
_BACKTICK_TOKEN_RE = re.compile(r"`([^`]+)`")
_TEST_FILE_RE = re.compile(r"test_[A-Za-z0-9_]+\.py")


def _read_agents_md():
    with open(_AGENTS_MD, encoding="utf-8") as f:
        return f.read()


def _iter_section5_rows(markdown_text):
    """产出第五节路由表的数据行 ``(col1, col2, col3)``（跳过表头与分隔行）。"""
    in_table = False
    for line in markdown_text.splitlines():
        s = line.strip()
        if not in_table:
            if s.startswith("|") and "改动位置" in s and "自动路由" in s:
                in_table = True
            continue
        if not s.startswith("|"):
            break  # 表格结束
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        if set("".join(cells)) <= set("-: "):
            continue  # 分隔行 | --- | --- | --- |
        yield cells[0], cells[1], cells[2]


def _doc_source_paths(col1):
    """第一列里反引号包裹且含 ``/`` 的记号 = 源码/配置路径。"""
    return [tok.strip() for tok in _BACKTICK_TOKEN_RE.findall(col1) if "/" in tok]


def _doc_test_targets(col2):
    """第二列所有 ``test_*.py`` 记号，归一为 ``tests/test_*.py``。"""
    return {f"tests/{name}" for name in _TEST_FILE_RE.findall(col2)}


def parse_doc_specific_routes(markdown_text):
    """把第五节文档表解析成 ``{源码路径: frozenset(测试目标)}``（仅具体路由行）。"""
    doc_map = {}
    for col1, col2, col3 in _iter_section5_rows(markdown_text):
        if _MAKE_CHECK_MARK not in col3:
            continue  # 仅 ✅ make check 具体路由行；回退全量 / 仅提示行跳过
        targets = _doc_test_targets(col2)
        if not targets:
            continue
        for path in _doc_source_paths(col1):
            doc_map.setdefault(path, set()).update(targets)
    return {path: frozenset(targets) for path, targets in doc_map.items()}


def code_specific_routes():
    """把 check_routing.py 的具体路由表合并成 ``{路径: frozenset(测试目标)}``。"""
    merged = {}
    for path, targets in {
        **SPECIFIC_ROUTES,
        **FPK_GATEWAY_ROUTES,
        **FPK_LIFECYCLE_ROUTES,
        **FPK_PORT_ROUTES,
    }.items():
        merged[path] = frozenset(targets)
    return merged


def compare_routes(doc_map, code_map):
    """双向比对，返回 ``(代码有文档缺, 文档有代码缺, 目标不一致)``。"""
    doc_keys, code_keys = set(doc_map), set(code_map)
    missing_in_doc = code_keys - doc_keys
    missing_in_code = doc_keys - code_keys
    mismatched = {
        path: (doc_map[path], code_map[path])
        for path in doc_keys & code_keys
        if doc_map[path] != code_map[path]
    }
    return missing_in_doc, missing_in_code, mismatched


def routes_in_sync(doc_map, code_map):
    missing_in_doc, missing_in_code, mismatched = compare_routes(doc_map, code_map)
    return not (missing_in_doc or missing_in_code or mismatched)


# ── 真实文件：AGENTS.md 第五节必须与 check_routing.py 完全一致（无漂移则通过）──────
def test_doc_table_matches_code_specific_routes():
    doc_map = parse_doc_specific_routes(_read_agents_md())
    code_map = code_specific_routes()

    assert doc_map, (
        "未能从 AGENTS.md 第五节解析出任何 ✅ `make check` 具体路由——表格格式可能已变"
        "（检查表头“改动位置/运行 / 验证/自动路由”以及第一列反引号路径）。"
    )

    missing_in_doc, missing_in_code, mismatched = compare_routes(doc_map, code_map)
    assert not missing_in_doc, (
        "check_routing.py 定义了具体路由，但 AGENTS.md 第五节未记录（缺文档）："
        f"{sorted(missing_in_doc)}——请在第五节补上对应行，或同步删除代码映射。"
    )
    assert not missing_in_code, (
        "AGENTS.md 第五节记录了具体路由，但 check_routing.py 未实现（缺代码）："
        f"{sorted(missing_in_code)}——请更新 SPECIFIC_ROUTES/FPK_GATEWAY_ROUTES，或修正文档。"
    )
    assert not mismatched, (
        "AGENTS.md 第五节与 check_routing.py 的测试目标不一致："
        + "；".join(
            f"{path}: 文档={sorted(doc_t)} vs 代码={sorted(code_t)}"
            for path, (doc_t, code_t) in sorted(mismatched.items())
        )
    )


# ── 解析器正确性：具体路由行入表、回退全量 / 仅提示行忽略 ─────────────────────────
_MAKE_CHECK_CELL = "✅ `make check`"


def _make_section5(rows, trailer="\n## 下一节\n"):
    """用 (col1, col2, col3) 行构造一张最小的第五节风格表格文本。"""
    header = "| 改动位置 | 运行 / 验证 | 自动路由 |\n| --- | --- | --- |\n"
    body = "".join(f"| {c1} | {c2} | {c3} |\n" for c1, c2, c3 in rows)
    return header + body + trailer


def test_parser_extracts_specific_rows_and_ignores_fallback_rows():
    text = _make_section5([
        ("`utils/security.py`（CSRF / 网关认证）",
         "`pytest tests/test_security.py`", _MAKE_CHECK_CELL),
        ("`cmd/main` / `app/ui/config`（网关绑定）",
         "`pytest tests/test_gateway_binding.py`", _MAKE_CHECK_CELL),
        ("`models/*` 或 `app.py` 迁移逻辑", "删库重启验证幂等", "✅ 回退全量"),
        ("`manifest` / `config/*` / `wizard/*`", "fnpack 重新打包", "⚠️ 仅提示（需外部工具）"),
    ])
    assert parse_doc_specific_routes(text) == {
        "utils/security.py": frozenset({"tests/test_security.py"}),
        "cmd/main": frozenset({"tests/test_gateway_binding.py"}),
        "app/ui/config": frozenset({"tests/test_gateway_binding.py"}),
    }


def test_parser_normalizes_bare_test_names_in_prose():
    # 第五节 upload_service 行把附带用例写成不带 tests/ 前缀（`test_ad_filter.py`）——
    # 解析须统一归一到 tests/ 前缀，才能与 SPECIFIC_ROUTES 对齐。
    text = _make_section5([
        (
            "`services/upload_service.py`（分章 `CHAPTER_PATTERNS` / MIME 校验）",
            "`pytest tests/test_chapter_split.py`（含 `test_ad_filter.py`、`test_upload_validation.py`）",
            _MAKE_CHECK_CELL,
        ),
    ])
    assert parse_doc_specific_routes(text) == {
        "services/upload_service.py": frozenset({
            "tests/test_chapter_split.py",
            "tests/test_ad_filter.py",
            "tests/test_upload_validation.py",
        }),
    }


# ── 漂移场景：双向比对必须拦截（守护“有漂移即阻断”）─────────────────────────────
def test_drift_blocks_when_doc_omits_a_code_route():
    # 文档漏记某代码路由 → 报“缺文档”，routes_in_sync 为 False。
    code = {
        "utils/security.py": frozenset({"tests/test_security.py"}),
        "utils/text_utils.py": frozenset({"tests/test_text_utils.py"}),
    }
    doc = {"utils/security.py": frozenset({"tests/test_security.py"})}
    missing_in_doc, missing_in_code, mismatched = compare_routes(doc, code)
    assert missing_in_doc == {"utils/text_utils.py"}
    assert not missing_in_code and not mismatched
    assert routes_in_sync(doc, code) is False


def test_drift_blocks_when_doc_invents_a_route():
    # 文档虚构一条代码里不存在的路由 → 报“缺代码”。
    code = {"utils/security.py": frozenset({"tests/test_security.py"})}
    doc = {
        "utils/security.py": frozenset({"tests/test_security.py"}),
        "utils/ghost.py": frozenset({"tests/test_ghost.py"}),
    }
    missing_in_doc, missing_in_code, mismatched = compare_routes(doc, code)
    assert missing_in_code == {"utils/ghost.py"}
    assert not missing_in_doc and not mismatched
    assert routes_in_sync(doc, code) is False


def test_drift_blocks_when_target_set_differs():
    # 文档把测试目标写错 → 报“目标不一致”。
    code = {"utils/security.py": frozenset({"tests/test_security.py"})}
    doc = {"utils/security.py": frozenset({"tests/test_text_utils.py"})}
    missing_in_doc, missing_in_code, mismatched = compare_routes(doc, code)
    assert set(mismatched) == {"utils/security.py"}
    assert not missing_in_doc and not missing_in_code
    assert routes_in_sync(doc, code) is False


def test_end_to_end_drift_on_synthetic_doc_vs_real_code():
    # 端到端：从“少了一行”的合成文档表解析出的映射，与真实代码比对必失败——
    # 等价于“临时改动文档表 → 用例失败”，无需改动真实 AGENTS.md 即可回归该行为。
    real_code = code_specific_routes()
    rows = []
    for path in sorted(real_code):
        if path == "utils/security.py":
            continue  # 故意从文档里删掉这一路由
        targets = " ".join(f"`{t}`" for t in sorted(real_code[path]))
        rows.append((f"`{path}`", f"pytest {targets}", _MAKE_CHECK_CELL))
    doc_map = parse_doc_specific_routes(_make_section5(rows))

    assert routes_in_sync(doc_map, real_code) is False
    missing_in_doc, _, _ = compare_routes(doc_map, real_code)
    assert "utils/security.py" in missing_in_doc


# ══════════════════════════════════════════════════════════════════════════════
# 复发失败 → 路由/规则更新 台账（纵向可核查）：锁定“台账 = 可核查事实”
# ══════════════════════════════════════════════════════════════════════════════
# ROUTING_LEDGER 记录“复发失败 → 路由/规则更新”的对应关系（见 check_routing.py）。
# 下列用例把它钉成可回归契约：每条登记必须字段完整、其 route_key 命中当前真实路由表，
# 且经 route_paths 的实际路由与路由表一致——若某路由被删除/改写而台账未同步，本测试即
# 失败，从而在“路由更新后仍锁定映射”，并让下一评审窗口能按 window 做可比统计。


def _full_path_for_route_key(key):
    """把台账 route_key 还原为 route_paths 可识别的仓库根相对路径。

    仓库根相对键（``novel-manager/`` 前缀，如 manifest）直接使用；FPK 层键
    （``cmd/`` 、``app/ui/``）挂在 ``novel-manager/`` 下；其余为 server 相对键，
    需补 ``novel-manager/app/server/`` 前缀。
    """
    if key.startswith("novel-manager/"):
        return key
    if key.startswith(("cmd/", "app/ui/")):
        return f"novel-manager/{key}"
    return f"novel-manager/app/server/{key}"


def test_ledger_is_non_empty():
    # 纵向审计台账至少需一条基线登记，否则“可核查”无从谈起。
    assert ROUTING_LEDGER, "ROUTING_LEDGER 不应为空——至少保留一条基线登记。"


def test_ledger_entries_are_well_formed():
    # 每条登记四个字段均须非空，保证“复发失败 → 规则更新”的对应关系完整可读。
    for e in ROUTING_LEDGER:
        assert e.window.strip(), f"台账登记缺少 window：{e}"
        assert e.recurring_failure.strip(), f"台账登记缺少 recurring_failure：{e}"
        assert e.rule_update.strip(), f"台账登记缺少 rule_update：{e}"
        assert e.route_key.strip(), f"台账登记缺少 route_key：{e}"


def test_ledger_route_keys_resolve_to_real_routes():
    # 核心锁：台账引用的每个 route_key 必须命中当前真实路由表。
    unknown = ledger_route_keys() - known_route_keys()
    assert not unknown, (
        f"台账引用了不存在的路由键：{sorted(unknown)}——路由被删除/改名时"
        "请同步更新 ROUTING_LEDGER（台账须与真实路由一致）。"
    )


def test_ledger_entries_match_live_routing():
    # 更强的锁：台账 route_key 经 route_paths 实际路由到的测试目标，必须与该键在路由表
    # 中的登记一致——把台账钉到“活的路由行为”上，路由更新后台账仍锁定映射。
    route_map = known_route_map()
    for e in ROUTING_LEDGER:
        expected = set(route_map[e.route_key])
        actual = set(route_paths([_full_path_for_route_key(e.route_key)]).test_targets)
        assert actual == expected, (
            f"台账键 {e.route_key} 的实际路由 {sorted(actual)} "
            f"与路由表 {sorted(expected)} 不一致。"
        )


def test_ledger_windows_are_comparable():
    # window 字段支撑“下一评审窗口可比”：去重窗口非空且可数。
    windows = ledger_windows()
    assert windows, "台账应至少含一个落地窗口，供跨窗口可比统计。"
    assert len(windows) == len(set(windows))  # ledger_windows 已按出现顺序去重

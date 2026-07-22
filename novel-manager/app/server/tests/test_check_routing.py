# -*- coding: utf-8 -*-
"""检查路由载体的回归测试 —— 锁定 AGENTS.md 第五节“改动 X → 跑 Y”映射。

这些用例把“文档化的检查路由”变成**可回归验证**的契约：一旦有人改动
``scripts/check_routing.py`` 的映射而偏离 AGENTS.md 第四/五节，本测试即失败，
从而守护“检查路由载体”本身。它们是纯断言，不运行子进程、不触碰 git。
"""
import os
import sys

# 让 `import check_routing` 可用（scripts/ 不是包，直接加入 sys.path）
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)
_SCRIPTS_DIR = os.path.join(_SERVER_DIR, "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from check_routing import route_paths  # noqa: E402


def _targets(*paths):
    return set(route_paths(list(paths)).test_targets)


def _mode(*paths):
    return route_paths(list(paths)).mode


# ── 具体映射（第五节逐行）──────────────────────────────────────────────────────
def test_upload_service_routes_to_chapter_split_and_ad_filter():
    # 文件上传高风险区（第四节 #1）：分章 + 广告清洗
    t = _targets("novel-manager/app/server/services/upload_service.py")
    assert t == {"tests/test_chapter_split.py", "tests/test_ad_filter.py"}


def test_ad_filter_routes_to_ad_filter_test():
    assert _targets("novel-manager/app/server/utils/ad_filter.py") == {"tests/test_ad_filter.py"}


def test_epub_builder_routes_to_epub_test():
    assert _targets("novel-manager/app/server/utils/epub_builder.py") == {"tests/test_epub_builder.py"}


def test_export_service_routes_to_epub_test():
    assert _targets("novel-manager/app/server/services/export_service.py") == {"tests/test_epub_builder.py"}


def test_security_routes_to_security_test():
    assert _targets("novel-manager/app/server/utils/security.py") == {"tests/test_security.py"}


def test_text_utils_routes_to_text_utils_test():
    assert _targets("novel-manager/app/server/utils/text_utils.py") == {"tests/test_text_utils.py"}


def test_cmd_main_routes_to_gateway_binding_test():
    # 网关 socket 绑定一致性（第四节 #4）
    assert _targets("novel-manager/cmd/main") == {"tests/test_gateway_binding.py"}


def test_ui_config_routes_to_gateway_binding_test():
    assert _targets("novel-manager/app/ui/config") == {"tests/test_gateway_binding.py"}


# ── 保守回退到完整套件 ─────────────────────────────────────────────────────────
def test_models_change_triggers_full_suite():
    assert _mode("novel-manager/app/server/models/book.py") == "full"


def test_app_factory_change_triggers_full_suite():
    assert _mode("novel-manager/app/server/app.py") == "full"


def test_routes_books_triggers_full_suite():
    # 第五节：routes/books.py → pytest（完整）+ 手测
    assert _mode("novel-manager/app/server/routes/books.py") == "full"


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
    plan = route_paths(["novel-manager/manifest"])
    assert plan.mode == "noop"
    assert len(plan.packaging_notes) == 1  # 有打包提示，但无自动化测试


def test_no_changes_is_noop():
    assert _mode() == "noop"


# ── 输入形态稳健性：裸/server 相对路径应与仓库根相对路径同解 ────────────────────
def test_bare_server_relative_paths_supported():
    assert _targets("utils/security.py") == {"tests/test_security.py"}
    assert _mode("models/book.py") == "full"

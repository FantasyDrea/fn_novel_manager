# -*- coding: utf-8 -*-
"""打包面跨文件端口一致性契约回归守护（manifest ↔ cmd/* ↔ wizard/install）。

fnOS 的服务端口由四处协同决定，任一处单独漂移都会让应用监听错误端口、
settings.conf 覆盖失效或安装向导默认值与清单脱节（缩小 AGENTS.md 第五节
“仅提示（需外部工具）”路由的盲区）：

1. **manifest** 的 ``service_port``——fnOS 注册的默认服务端口
   （``TRIM_SERVICE_PORT`` 之源），须与下述各处默认值一致；
2. **cmd/main** 的三级端口优先级链 ``PORT="${PORT:-${TRIM_SERVICE_PORT:-5000}}"``——
   契约为 **settings.conf PORT > TRIM_SERVICE_PORT > 字面默认 5000**；且
   settings.conf 必须在该回退表达式**之前**被 source（受 ``[ -f ... ]`` 保护），
   否则第一优先级形同虚设；
3. **cmd/install_callback**——把向导 ``wizard_port``（缺省字面值须与 manifest
   一致）以 ``PORT=`` 键写入 settings.conf（cmd/main source 的正是该键名）；
4. **cmd/config_callback**——配置变更时以同一 ``PORT=`` 键更新/追加 settings.conf
   并消费同名向导字段 ``wizard_port``（与 ``wizard/install`` 声明两端对齐）。

本模块沿用 test_gateway_binding.py / test_lifecycle_guard.py 的范式：**从清单/
脚本/向导提取纯逻辑并断言**——既断言真实文件的现有正确契约，又用合成的
「分歧」输入回归「一旦漂移即失败」。不执行脚本、不触碰 git、不改动任何脚本行为。
"""
import json
import os
import re

# ── 路径锚点（本文件位于 novel-manager/app/server/tests/）──────────────────────
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)                    # .../app/server
_APP_DIR = os.path.dirname(_SERVER_DIR)                      # .../app
_FPK_ROOT = os.path.dirname(_APP_DIR)                        # .../novel-manager

_MANIFEST = os.path.join(_FPK_ROOT, "manifest")                       # 打包清单
_CMD_MAIN = os.path.join(_FPK_ROOT, "cmd", "main")                    # 启停脚本
_INSTALL_CALLBACK = os.path.join(_FPK_ROOT, "cmd", "install_callback")  # 安装写端口
_CONFIG_CALLBACK = os.path.join(_FPK_ROOT, "cmd", "config_callback")    # 变更写端口
_WIZARD_INSTALL = os.path.join(_FPK_ROOT, "wizard", "install")          # 安装向导


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ══════════════════════════════════════════════════════════════════════════════
# 解析器（纯函数）
# ══════════════════════════════════════════════════════════════════════════════
_MANIFEST_PORT_RE = re.compile(r"^service_port\s*=\s*(\d+)\s*$", re.M)
_SETTINGS_FILE_RE = re.compile(r'SETTINGS_FILE="([^"]+)"')
# 三级优先级链：PORT="${A:-${B:-字面默认}}"
_PRIORITY_RE = re.compile(r'PORT="\$\{(\w+):-\$\{(\w+):-(\d+)\}\}"')
# 向导字段带字面默认：PORT="${wizard_port:-5000}"
_WIZARD_DEFAULT_RE = re.compile(r'PORT="\$\{(\w+):-(\d+)\}"')


def extract_manifest_service_port(manifest_text):
    """从 ``manifest`` 解析 ``service_port`` 声明值（缺失/非数字返回 None）。"""
    m = _MANIFEST_PORT_RE.search(manifest_text)
    return m.group(1) if m else None


def parse_cmd_main_port(script_text):
    """从 ``cmd/main`` 解析三级端口优先级链结构。

    返回字典：
      - ``first`` / ``second`` / ``default``：回退表达式的三级来源
        （期望 ``PORT`` / ``TRIM_SERVICE_PORT`` / manifest 同值字面默认）；
      - ``settings_file``：settings.conf 路径模板（期望 ``${TRIM_PKGETC}/settings.conf``）；
      - ``sources_settings``：是否 ``. "${SETTINGS_FILE}"`` 载入配置；
      - ``settings_guarded``：source 是否受 ``[ -f "${SETTINGS_FILE}" ]`` 保护；
      - ``sources_before_priority``：source 是否发生在回退表达式**之前**
        （否则 settings.conf PORT 的第一优先级失效）。
    任一环节缺失即返回 None/False，使契约检查失败（而非误判为一致）。
    """
    m = _PRIORITY_RE.search(script_text)
    sf = _SETTINGS_FILE_RE.search(script_text)
    src = re.search(r'\.\s+"\$\{SETTINGS_FILE\}"', script_text)
    return {
        "first": m.group(1) if m else None,
        "second": m.group(2) if m else None,
        "default": m.group(3) if m else None,
        "settings_file": sf.group(1) if sf else None,
        "sources_settings": bool(src),
        "settings_guarded": bool(
            re.search(r'\[\s+-f\s+"\$\{SETTINGS_FILE\}"\s+\]', script_text)
        ),
        "sources_before_priority": bool(m and src and src.start() < m.start()),
    }


def priority_chain_ok(info):
    """三级端口优先级契约整体判定：settings.conf PORT > TRIM_SERVICE_PORT > 默认。"""
    return (
        info["first"] == "PORT"
        and info["second"] == "TRIM_SERVICE_PORT"
        and bool(info["default"])
        and info["sources_settings"]
        and info["settings_guarded"]
        and info["sources_before_priority"]
    )


def resolve_port(settings_port, trim_service_port, default):
    """模拟 shell ``${PORT:-${TRIM_SERVICE_PORT:-default}}`` 语义（空串视为未设置）。"""
    if settings_port:
        return settings_port
    if trim_service_port:
        return trim_service_port
    return default


def ports_consistent(manifest_port, other_port):
    """跨文件默认端口一致性：两端均存在且相等时为 True。"""
    return bool(manifest_port) and manifest_port == other_port


def parse_install_callback(script_text):
    """从 ``cmd/install_callback`` 解析安装后端口写入契约。

    返回字典：
      - ``wizard_field``：消费的向导字段名（期望 ``wizard_port``）；
      - ``default``：向导缺省字面值（期望与 manifest ``service_port`` 一致）；
      - ``writes_port_key``：是否以 ``PORT=`` 键写入 settings.conf
        （heredoc 行 ``PORT=${PORT}`` 且目标为 ``cat > "${SETTINGS_FILE}"``）；
      - ``settings_file``：settings.conf 路径模板（须与 cmd/main 同处）。
    """
    m = _WIZARD_DEFAULT_RE.search(script_text)
    sf = _SETTINGS_FILE_RE.search(script_text)
    writes_key = bool(re.search(r"^PORT=\$\{PORT\}$", script_text, re.M))
    to_settings = bool(re.search(r'cat\s+>\s+"\$\{SETTINGS_FILE\}"', script_text))
    return {
        "wizard_field": m.group(1) if m else None,
        "default": m.group(2) if m else None,
        "writes_port_key": writes_key and to_settings,
        "settings_file": sf.group(1) if sf else None,
    }


def parse_config_callback(script_text):
    """从 ``cmd/config_callback`` 解析配置变更端口写入契约。

    返回字典：
      - ``wizard_field``：消费的向导字段名（期望与 install_callback 同为 ``wizard_port``）；
      - ``updates_port_key``：已有 ``PORT=`` 行时是否用 sed 原位更新该键；
      - ``appends_port_key``：无 ``PORT=`` 行时是否追加该键到 settings.conf；
      - ``settings_file``：settings.conf 路径模板（须与 cmd/main 同处）。
    """
    m = re.search(r'PORT_VAL="\$\{(\w+):-\}"', script_text)
    sf = _SETTINGS_FILE_RE.search(script_text)
    return {
        "wizard_field": m.group(1) if m else None,
        "updates_port_key": bool(
            re.search(r'sed\s+-i\s+"s\|\^PORT=\.\*\|PORT=\$\{PORT_VAL\}\|"', script_text)
        ),
        "appends_port_key": bool(
            re.search(r'echo\s+"PORT=\$\{PORT_VAL\}"\s+>>\s+"\$\{SETTINGS_FILE\}"', script_text)
        ),
        "settings_file": sf.group(1) if sf else None,
    }


def parse_wizard_text_fields(wizard_text):
    """从安装向导 JSON 解析所有 text 输入项：``{字段名: initValue}``。"""
    data = json.loads(wizard_text)
    fields = {}
    for step in data:
        for item in step.get("items", []):
            if item.get("type") == "text" and item.get("field"):
                fields[item["field"]] = item.get("initValue")
    return fields


# ══════════════════════════════════════════════════════════════════════════════
# 真实文件：现有正确契约必须成立
# ══════════════════════════════════════════════════════════════════════════════
def test_manifest_declares_service_port():
    port = extract_manifest_service_port(_read(_MANIFEST))
    assert port == "5000", f"manifest 未按预期声明 service_port=5000（实为 {port!r}）"


def test_cmd_main_priority_chain_structure():
    info = parse_cmd_main_port(_read(_CMD_MAIN))
    assert info["first"] == "PORT", (
        f"三级优先级第一级应为 settings.conf 的 PORT，实为 {info['first']!r}"
    )
    assert info["second"] == "TRIM_SERVICE_PORT", (
        f"三级优先级第二级应为 TRIM_SERVICE_PORT，实为 {info['second']!r}"
    )
    assert info["sources_settings"], "cmd/main 未 source settings.conf——第一优先级失效"
    assert info["settings_guarded"], "source settings.conf 未受 [ -f ... ] 保护"
    assert info["sources_before_priority"], (
        "settings.conf 必须在回退表达式之前被 source，否则 PORT 覆盖不生效"
    )
    assert priority_chain_ok(info)


def test_cmd_main_default_matches_manifest_service_port():
    manifest_port = extract_manifest_service_port(_read(_MANIFEST))
    info = parse_cmd_main_port(_read(_CMD_MAIN))
    assert ports_consistent(manifest_port, info["default"]), (
        f"manifest service_port={manifest_port!r} 与 cmd/main 字面默认端口="
        f"{info['default']!r} 不一致；改动任一处都必须同步"
    )


def test_settings_file_paths_agree_across_cmd_scripts():
    # cmd/main source 的、install/config 回调写入的必须是同一个 settings.conf
    main_sf = parse_cmd_main_port(_read(_CMD_MAIN))["settings_file"]
    install_sf = parse_install_callback(_read(_INSTALL_CALLBACK))["settings_file"]
    config_sf = parse_config_callback(_read(_CONFIG_CALLBACK))["settings_file"]
    assert main_sf == "${TRIM_PKGETC}/settings.conf"
    assert install_sf == main_sf, (
        f"install_callback 写入 {install_sf!r}，但 cmd/main source {main_sf!r}"
    )
    assert config_sf == main_sf, (
        f"config_callback 写入 {config_sf!r}，但 cmd/main source {main_sf!r}"
    )


def test_resolve_port_priority_semantics():
    # 以真实 cmd/main 的字面默认值模拟三级优先级语义
    default = parse_cmd_main_port(_read(_CMD_MAIN))["default"]
    assert resolve_port("8080", "9090", default) == "8080"   # settings.conf 最优先
    assert resolve_port("", "9090", default) == "9090"       # 次之 TRIM_SERVICE_PORT
    assert resolve_port("", "", default) == default          # 最后字面默认
    assert resolve_port(None, None, default) == default      # 未设置同空串处理


def test_install_callback_port_contract():
    manifest_port = extract_manifest_service_port(_read(_MANIFEST))
    info = parse_install_callback(_read(_INSTALL_CALLBACK))
    assert info["wizard_field"] == "wizard_port"
    assert ports_consistent(manifest_port, info["default"]), (
        f"install_callback 向导缺省端口={info['default']!r} 与 manifest "
        f"service_port={manifest_port!r} 不一致"
    )
    assert info["writes_port_key"], (
        "install_callback 未以 PORT= 键写入 settings.conf——cmd/main source 后读不到端口"
    )


def test_config_callback_port_contract():
    install_field = parse_install_callback(_read(_INSTALL_CALLBACK))["wizard_field"]
    info = parse_config_callback(_read(_CONFIG_CALLBACK))
    assert info["wizard_field"] == install_field, (
        f"config_callback 消费 {info['wizard_field']!r}，install_callback 消费 "
        f"{install_field!r}——向导字段两端漂移"
    )
    assert info["updates_port_key"], "config_callback 未原位更新已有 PORT= 键"
    assert info["appends_port_key"], "config_callback 未在缺键时追加 PORT= 键"


def test_wizard_declares_port_field_matching_manifest():
    manifest_port = extract_manifest_service_port(_read(_MANIFEST))
    fields = parse_wizard_text_fields(_read(_WIZARD_INSTALL))
    install_field = parse_install_callback(_read(_INSTALL_CALLBACK))["wizard_field"]
    assert install_field in fields, (
        f"回调消费的向导字段 {install_field!r} 未在 wizard/install 声明：{sorted(fields)}"
    )
    assert ports_consistent(manifest_port, fields[install_field]), (
        f"wizard/install 端口 initValue={fields[install_field]!r} 与 manifest "
        f"service_port={manifest_port!r} 不一致"
    )


# ══════════════════════════════════════════════════════════════════════════════
# 分歧场景：一旦端口契约漂移，守护必须失败
# ══════════════════════════════════════════════════════════════════════════════
def test_contract_fails_when_manifest_port_drifts():
    # manifest 改 8080 而 cmd/main 字面默认仍是 5000 → 一致性判定失败
    divergent_manifest = "appname = NovelManager\nservice_port = 8080\n"
    drifted = extract_manifest_service_port(divergent_manifest)
    real_default = parse_cmd_main_port(_read(_CMD_MAIN))["default"]
    assert drifted == "8080"
    assert ports_consistent(drifted, real_default) is False


def test_priority_fails_when_order_flipped():
    # 优先级链写反（TRIM_SERVICE_PORT 优先于 settings.conf PORT）→ 契约失败
    divergent = (
        'SETTINGS_FILE="${TRIM_PKGETC}/settings.conf"\n'
        'if [ -f "${SETTINGS_FILE}" ]; then\n'
        '  . "${SETTINGS_FILE}"\n'
        "fi\n"
        'PORT="${TRIM_SERVICE_PORT:-${PORT:-5000}}"\n'
    )
    info = parse_cmd_main_port(divergent)
    assert info["first"] == "TRIM_SERVICE_PORT"
    assert priority_chain_ok(info) is False


def test_priority_fails_when_settings_sourced_after_fallback():
    # settings.conf 在回退表达式之后才 source → PORT 覆盖不生效 → 契约失败
    divergent = (
        'SETTINGS_FILE="${TRIM_PKGETC}/settings.conf"\n'
        'PORT="${PORT:-${TRIM_SERVICE_PORT:-5000}}"\n'
        'if [ -f "${SETTINGS_FILE}" ]; then\n'
        '  . "${SETTINGS_FILE}"\n'
        "fi\n"
    )
    info = parse_cmd_main_port(divergent)
    assert info["sources_before_priority"] is False
    assert priority_chain_ok(info) is False


def test_priority_fails_when_settings_source_missing():
    # 干脆不 source settings.conf → 第一优先级整体失效 → 契约失败
    divergent = (
        'SETTINGS_FILE="${TRIM_PKGETC}/settings.conf"\n'
        'PORT="${PORT:-${TRIM_SERVICE_PORT:-5000}}"\n'
    )
    info = parse_cmd_main_port(divergent)
    assert info["sources_settings"] is False
    assert priority_chain_ok(info) is False


def test_install_callback_fails_when_settings_key_drifts():
    # 写入键名漂移为 SERVICE_PORT= → cmd/main source 后读不到 PORT → 契约失败
    divergent = (
        '#!/bin/bash\n'
        'PORT="${wizard_port:-5000}"\n'
        'SETTINGS_FILE="${TRIM_PKGETC}/settings.conf"\n'
        'cat > "${SETTINGS_FILE}" <<EOF\n'
        "SERVICE_PORT=${PORT}\n"
        "EOF\n"
    )
    info = parse_install_callback(divergent)
    assert info["writes_port_key"] is False


def test_install_callback_fails_when_wizard_default_drifts():
    # 向导缺省字面值改 8080，manifest 仍 5000 → 默认端口两端漂移
    divergent = '#!/bin/bash\nPORT="${wizard_port:-8080}"\n'
    info = parse_install_callback(divergent)
    real_manifest = extract_manifest_service_port(_read(_MANIFEST))
    assert info["default"] == "8080"
    assert ports_consistent(real_manifest, info["default"]) is False


def test_config_callback_fails_when_sed_key_drifts():
    # sed 更新键改成 SERVICE_PORT= → 原有 PORT= 行永不更新 → 契约失败
    divergent = (
        '#!/bin/bash\n'
        'SETTINGS_FILE="${TRIM_PKGETC}/settings.conf"\n'
        'PORT_VAL="${wizard_port:-}"\n'
        'sed -i "s|^SERVICE_PORT=.*|SERVICE_PORT=${PORT_VAL}|" "${SETTINGS_FILE}"\n'
    )
    info = parse_config_callback(divergent)
    assert info["updates_port_key"] is False
    assert info["appends_port_key"] is False


def test_wizard_field_rename_breaks_contract():
    # 向导字段改名 wizard_service_port，回调仍消费 wizard_port → 两端契约断裂
    divergent_wizard = json.dumps([
        {"stepTitle": "端口", "items": [
            {"type": "text", "field": "wizard_service_port", "initValue": "5000"}
        ]}
    ])
    fields = parse_wizard_text_fields(divergent_wizard)
    real_install_field = parse_install_callback(_read(_INSTALL_CALLBACK))["wizard_field"]
    assert real_install_field not in fields

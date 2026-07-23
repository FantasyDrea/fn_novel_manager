# -*- coding: utf-8 -*-
"""FPK 生命周期数据安全闸门回归守护（最高危：卸载删数据 / 升级备份与恢复判定）。

飞牛安装/升级/卸载由 ``cmd/*`` 生命周期脚本驱动，其中两处属**不可逆的数据安全边界**：

1. **卸载删数据闸门** —— ``cmd/uninstall_callback`` 依据向导字段 ``wizard_data_action``
   决定是否 ``rm -rf`` 全部应用数据。向导（``wizard/uninstall``）声明该字段与
   ``delete`` 选项值，回调脚本消费同一字段名/值——**任一端漂移**（字段改名、比较值
   改字、或 ``rm -rf`` 脱离闸门变成无条件执行）都会导致「用户选保留却被删库」或
   「用户选删除却删不掉」，与网关 socket 两端契约同理（见 test_gateway_binding.py）。
2. **升级备份 + 完整性判定** —— ``cmd/upgrade_init`` 在升级前备份
   ``${TRIM_PKGVAR}/novel_manager.db``；``cmd/upgrade_callback`` 对**同一** DB 跑
   ``PRAGMA integrity_check``，并按结果字面值 ``ok`` 判定 PASSED/FAILED。备份源与校验
   目标一旦指向不同 DB（环境变量名或库名漂移），或判定字面值/结果变量漂移，恢复路径
   即失灵（备份了 A 却校验 B，或健康库被误判损坏）。

本模块沿用 test_gateway_binding.py 的做法：**从生命周期脚本提取纯逻辑并断言**——用纯
文本/JSON 解析出脚本的判定要素与跨端契约，既断言真实脚本的现有正确行为，又用合成的
「分歧」输入回归「一旦回归即失败」。不执行脚本、不触碰 git、不改动任何脚本行为。
"""
import json
import os
import re

# ── 路径锚点（本文件位于 novel-manager/app/server/tests/）──────────────────────
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)                    # .../app/server
_APP_DIR = os.path.dirname(_SERVER_DIR)                      # .../app
_FPK_ROOT = os.path.dirname(_APP_DIR)                        # .../novel-manager
_CMD_DIR = os.path.join(_FPK_ROOT, "cmd")
_WIZARD_DIR = os.path.join(_FPK_ROOT, "wizard")

_UNINSTALL_CALLBACK = os.path.join(_CMD_DIR, "uninstall_callback")  # 卸载后删/留数据
_UPGRADE_INIT = os.path.join(_CMD_DIR, "upgrade_init")             # 升级前备份 DB
_UPGRADE_CALLBACK = os.path.join(_CMD_DIR, "upgrade_callback")     # 升级后完整性校验
_WIZARD_UNINSTALL = os.path.join(_WIZARD_DIR, "uninstall")         # 卸载向导（声明字段）


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ══════════════════════════════════════════════════════════════════════════════
# 解析器（纯函数）：卸载删数据闸门
# ══════════════════════════════════════════════════════════════════════════════
_COND_RE = re.compile(r'\[\s+"\$\{(\w+)\}"\s+=\s+"([^"]*)"\s+\]')
_RM_RE = re.compile(r'^rm\s+-rf\s+"?\$\{(\w+)\}"?')


def parse_wizard_data_action(wizard_text):
    """从 ``wizard/uninstall`` 解析数据处理单选项：返回 ``(field, values)``。

    - ``field``：单选控件的字段名（期望 ``wizard_data_action``），安装器据此把用户选择
      导出为同名环境变量供 ``uninstall_callback`` 读取；
    - ``values``：所有可选值集合（期望包含 ``keep`` 与 ``delete``）。
    找不到单选控件时返回 ``(None, set())``，使契约一致性检查失败（而非误判为一致）。
    """
    data = json.loads(wizard_text)
    for step in data:
        for item in step.get("items", []):
            if item.get("type") == "radio":
                field = item.get("field")
                values = {opt.get("value") for opt in item.get("options", [])}
                return field, values
    return None, set()


def parse_uninstall_gate(script_text):
    """从 ``cmd/uninstall_callback`` 解析删数据闸门结构。

    返回字典：
      - ``guard_var``：``if`` 条件里比较的环境变量名（期望 ``wizard_data_action``）；
      - ``guard_value``：触发删除的字面值（期望 ``delete``）；
      - ``rm_targets``：所有 ``rm -rf ${VAR}`` 目标变量名；
      - ``unguarded_rm``：**位于闸门 then 分支之外**（即无条件执行）的 ``rm -rf`` 目标。
    ``unguarded_rm`` 非空即意味着删库脱离了用户选择——最危险的回归。
    """
    guard_var = guard_value = None
    rm_targets = []
    unguarded_rm = []
    depth = "outside"      # outside | then | else
    pending_then = False

    for raw in script_text.splitlines():
        line = raw.strip()
        cond = _COND_RE.search(line)
        if cond and line.startswith("if"):
            guard_var, guard_value = cond.group(1), cond.group(2)
            # 兼容 `; then` 同行或 `then` 另起一行两种写法
            if re.search(r";\s*then\b", line) or line.endswith("then"):
                depth = "then"
            else:
                pending_then = True
            continue
        if pending_then and line == "then":
            depth = "then"
            pending_then = False
            continue
        if line == "else":
            depth = "else"
            continue
        if line == "fi":
            depth = "outside"
            continue
        rm = _RM_RE.match(line)
        if rm:
            rm_targets.append(rm.group(1))
            if depth != "then":
                unguarded_rm.append(rm.group(1))

    return {
        "guard_var": guard_var,
        "guard_value": guard_value,
        "rm_targets": rm_targets,
        "unguarded_rm": unguarded_rm,
    }


def gate_matches_wizard(gate, wizard_field, wizard_values):
    """跨端契约一致性：回调闸门比较的变量名/值必须与向导声明对齐。"""
    return (
        bool(gate["guard_var"])
        and gate["guard_var"] == wizard_field
        and gate["guard_value"] in wizard_values
    )


def uninstall_deletes_data(gate, action_value):
    """模拟脚本语义：给定用户选择的动作值，是否会删除数据。

    - 若存在越过闸门的无条件 ``rm -rf``（``unguarded_rm`` 非空）→ 恒删（危险回归）；
    - 否则仅当动作值等于闸门比较值时才删除。
    """
    if gate["unguarded_rm"]:
        return True
    if not gate["guard_var"]:
        return False
    return action_value == gate["guard_value"]


# ══════════════════════════════════════════════════════════════════════════════
# 解析器（纯函数）：升级备份 + 完整性校验判定
# ══════════════════════════════════════════════════════════════════════════════
_DB_PATH_RE = re.compile(r'DB_PATH="([^"]+)"')


def parse_upgrade_init(script_text):
    """从 ``cmd/upgrade_init`` 解析升级前备份逻辑。

    返回字典：
      - ``db_path``：被备份的数据库路径模板（期望 ``${TRIM_PKGVAR}/novel_manager.db``）；
      - ``guarded``：备份是否受 ``[ -f "${DB_PATH}" ]`` 保护（无库则跳过）；
      - ``backs_up``：是否真正执行 ``cp "${DB_PATH}" "${BACKUP_PATH}"``（否则只是空转）。
    """
    m = _DB_PATH_RE.search(script_text)
    return {
        "db_path": m.group(1) if m else None,
        "guarded": bool(re.search(r'\[\s+-f\s+"\$\{DB_PATH\}"\s+\]', script_text)),
        "backs_up": bool(
            re.search(r'cp\s+"\$\{DB_PATH\}"\s+"\$\{BACKUP_PATH\}"', script_text)
        ),
    }


def parse_upgrade_callback(script_text):
    """从 ``cmd/upgrade_callback`` 解析升级后完整性校验判定。

    返回字典：
      - ``db_path``：被校验的数据库路径模板（须与 upgrade_init 备份目标一致）；
      - ``runs_check``：是否调用 ``PRAGMA integrity_check;``；
      - ``result_var``：承接检查结果的变量名（期望 ``integrity_result``）；
      - ``compared_var``：``if`` 分支实际比较的变量名（须与 ``result_var`` 相同）；
      - ``pass_literal``：判定「通过」的字面值（期望 ``ok``——sqlite 成功返回小写 ok）。
    """
    m = _DB_PATH_RE.search(script_text)
    assign = re.search(
        r'(\w+)=\$\(sqlite3\s+"\$\{DB_PATH\}"\s+"PRAGMA integrity_check;"',
        script_text,
    )
    branch = _COND_RE.search(script_text)
    return {
        "db_path": m.group(1) if m else None,
        "runs_check": "PRAGMA integrity_check;" in script_text,
        "result_var": assign.group(1) if assign else None,
        "compared_var": branch.group(1) if branch else None,
        "pass_literal": branch.group(2) if branch else None,
    }


def upgrade_paths_consistent(init_info, callback_info):
    """备份源与校验目标必须是同一个数据库，否则恢复路径失灵。"""
    return bool(init_info["db_path"]) and init_info["db_path"] == callback_info["db_path"]


def integrity_verdict(pass_literal, integrity_result):
    """模拟 upgrade_callback 判定：结果等于通过字面值 → PASSED，否则 FAILED。"""
    if pass_literal is not None and integrity_result == pass_literal:
        return "passed"
    return "failed"


# ══════════════════════════════════════════════════════════════════════════════
# 真实脚本：现有正确行为必须成立
# ══════════════════════════════════════════════════════════════════════════════
def test_wizard_declares_data_action_field():
    field, values = parse_wizard_data_action(_read(_WIZARD_UNINSTALL))
    assert field == "wizard_data_action", "wizard/uninstall 未按预期声明 wizard_data_action 字段"
    assert {"keep", "delete"} <= values, f"卸载向导缺少 keep/delete 选项：{values!r}"


def test_uninstall_gate_parses_real_script():
    gate = parse_uninstall_gate(_read(_UNINSTALL_CALLBACK))
    assert gate["guard_var"] == "wizard_data_action"
    assert gate["guard_value"] == "delete"
    # rm -rf 必须存在，且全部位于 delete 分支内（无越过闸门的无条件删除）
    assert "TRIM_PKGVAR" in gate["rm_targets"], "卸载脚本未清理 ${TRIM_PKGVAR}"
    assert gate["unguarded_rm"] == [], (
        f"检测到越过删数据闸门的无条件 rm -rf：{gate['unguarded_rm']}；"
        "数据将不受用户选择保护"
    )


def test_uninstall_gate_matches_wizard_contract():
    # 卸载回调消费的变量名/值必须与向导声明两端一致（同 test_gateway_binding.py 的两端契约）
    field, values = parse_wizard_data_action(_read(_WIZARD_UNINSTALL))
    gate = parse_uninstall_gate(_read(_UNINSTALL_CALLBACK))
    assert gate_matches_wizard(gate, field, values), (
        f"卸载删数据契约不一致：wizard 字段={field!r} 值={sorted(values)} "
        f"vs 回调比较 {gate['guard_var']!r}=={gate['guard_value']!r}；改动任一端都必须同步"
    )


def test_uninstall_deletes_only_on_delete_value():
    gate = parse_uninstall_gate(_read(_UNINSTALL_CALLBACK))
    assert uninstall_deletes_data(gate, "delete") is True    # 选删除 → 删
    assert uninstall_deletes_data(gate, "keep") is False     # 选保留 → 不删
    assert uninstall_deletes_data(gate, "") is False         # 缺省/未选 → 不删（安全默认）


def test_upgrade_init_backs_up_database():
    info = parse_upgrade_init(_read(_UPGRADE_INIT))
    assert info["db_path"] == "${TRIM_PKGVAR}/novel_manager.db"
    assert info["guarded"], "备份未受 [ -f \"${DB_PATH}\" ] 保护"
    assert info["backs_up"], "upgrade_init 未真正执行 cp 备份（升级失败将无回滚点）"


def test_upgrade_callback_runs_integrity_check():
    info = parse_upgrade_callback(_read(_UPGRADE_CALLBACK))
    assert info["db_path"] == "${TRIM_PKGVAR}/novel_manager.db"
    assert info["runs_check"], "upgrade_callback 未执行 PRAGMA integrity_check"
    assert info["result_var"] == "integrity_result"
    assert info["compared_var"] == info["result_var"], (
        f"完整性结果赋给 {info['result_var']!r} 却比较 {info['compared_var']!r}——判定恒失真"
    )
    assert info["pass_literal"] == "ok", (
        f"完整性判定字面值应为小写 ok（sqlite 成功返回值），实为 {info['pass_literal']!r}"
    )


def test_upgrade_backup_and_check_target_same_db():
    init = parse_upgrade_init(_read(_UPGRADE_INIT))
    cb = parse_upgrade_callback(_read(_UPGRADE_CALLBACK))
    assert upgrade_paths_consistent(init, cb), (
        f"升级备份源={init['db_path']!r} 与完整性校验目标={cb['db_path']!r} 不一致；"
        "备份与校验须指向同一数据库"
    )


def test_integrity_verdict_on_real_pass_literal():
    literal = parse_upgrade_callback(_read(_UPGRADE_CALLBACK))["pass_literal"]
    assert integrity_verdict(literal, "ok") == "passed"
    assert integrity_verdict(literal, "*** in database main ***\nrow 1 missing") == "failed"


# ══════════════════════════════════════════════════════════════════════════════
# 分歧场景：一旦环境变量名/判定条件回归，守护必须失败
# ══════════════════════════════════════════════════════════════════════════════
def test_gate_fails_when_env_var_renamed():
    # 回调改读 ${wizard_action}（错名），向导仍导出 wizard_data_action → 契约断裂
    divergent = (
        '#!/bin/bash\n'
        'if [ "${wizard_action}" = "delete" ]; then\n'
        '  rm -rf "${TRIM_PKGVAR}"\n'
        'fi\n'
    )
    gate = parse_uninstall_gate(divergent)
    assert gate["guard_var"] == "wizard_action"
    assert gate_matches_wizard(gate, "wizard_data_action", {"keep", "delete"}) is False


def test_gate_fails_when_delete_literal_changed():
    # 比较值从 delete 改成 remove → 与向导选项值不匹配；用户选 delete 反而删不掉
    divergent = (
        '#!/bin/bash\n'
        'if [ "${wizard_data_action}" = "remove" ]; then\n'
        '  rm -rf "${TRIM_PKGVAR}"\n'
        'fi\n'
    )
    gate = parse_uninstall_gate(divergent)
    assert gate["guard_value"] == "remove"
    assert gate_matches_wizard(gate, "wizard_data_action", {"keep", "delete"}) is False
    assert uninstall_deletes_data(gate, "delete") is False  # 选删除却不会删 → 回归


def test_gate_deletes_regardless_when_rm_unguarded():
    # 最危险回归：rm -rf 脱离 if 闸门 → 无论用户选什么都删库
    divergent = (
        '#!/bin/bash\n'
        'rm -rf "${TRIM_PKGVAR}"\n'                       # 无条件执行（越过闸门）
        'if [ "${wizard_data_action}" = "delete" ]; then\n'
        '  echo "chosen delete"\n'
        'fi\n'
    )
    gate = parse_uninstall_gate(divergent)
    assert gate["unguarded_rm"] == ["TRIM_PKGVAR"]
    # 用户明确选择「保留」，却仍会删库 → 守护必须识别为危险
    assert uninstall_deletes_data(gate, "keep") is True


def test_upgrade_paths_inconsistent_when_db_filename_drifts():
    # upgrade_callback 校验的库名漂移（.sqlite），与 upgrade_init 备份的 .db 不一致
    real_init = parse_upgrade_init(_read(_UPGRADE_INIT))
    divergent_cb = parse_upgrade_callback(
        '#!/bin/bash\n'
        'DB_PATH="${TRIM_PKGVAR}/novel_manager.sqlite"\n'
        'integrity_result=$(sqlite3 "${DB_PATH}" "PRAGMA integrity_check;" 2>&1)\n'
        'if [ "${integrity_result}" = "ok" ]; then :; fi\n'
    )
    assert upgrade_paths_consistent(real_init, divergent_cb) is False


def test_upgrade_init_backup_missing_is_detected():
    # 只 echo 不 cp：解析出 backs_up=False → 升级无回滚点
    divergent = (
        '#!/bin/bash\n'
        'DB_PATH="${TRIM_PKGVAR}/novel_manager.db"\n'
        'if [ -f "${DB_PATH}" ]; then\n'
        '  echo "would back up"\n'
        'fi\n'
    )
    info = parse_upgrade_init(divergent)
    assert info["backs_up"] is False


def test_integrity_verdict_flips_if_pass_literal_regresses():
    # sqlite 的 PRAGMA integrity_check 成功返回小写 "ok"。
    # 若把判定字面值改成大写 "OK"，健康库反被判为 FAILED（误报，恢复路径失灵）。
    assert integrity_verdict("ok", "ok") == "passed"
    assert integrity_verdict("OK", "ok") == "failed"


def test_integrity_check_fails_when_compared_var_mismatches():
    # 结果赋给 integrity_result 却比较 ${check_result}（错名）→ 判定恒失真
    divergent = (
        '#!/bin/bash\n'
        'DB_PATH="${TRIM_PKGVAR}/novel_manager.db"\n'
        'integrity_result=$(sqlite3 "${DB_PATH}" "PRAGMA integrity_check;" 2>&1)\n'
        'if [ "${check_result}" = "ok" ]; then :; fi\n'
    )
    info = parse_upgrade_callback(divergent)
    assert info["result_var"] == "integrity_result"
    assert info["compared_var"] == "check_result"
    assert info["compared_var"] != info["result_var"]

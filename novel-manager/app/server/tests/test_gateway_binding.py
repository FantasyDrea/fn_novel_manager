# -*- coding: utf-8 -*-
"""网关 socket 绑定一致性检查（高风险区：网关鉴权 / socket 绑定）。

飞牛统一网关通过 ``app/ui/config`` 的 ``gatewaySocket`` 得知应连接哪个 unix socket，
而 ``cmd/main`` 用 gunicorn 在该 socket 上监听。两处一旦不一致，网关将无法把「已认证」
请求路由到应用（只剩可被伪造的回退 TCP 端口），属于严重安全/可用性风险。

本模块以纯文本解析两边配置并断言一致；任一处被单独改动导致 socket 名称不同，
一致性检查即失败（见 AGENTS.md 高风险区 #4：改动任一处都要同步）。
"""
import json
import os
import re

# ── 路径锚点（本文件位于 novel-manager/app/server/tests/）──────────────────────
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)                 # .../app/server
_APP_DIR = os.path.dirname(_SERVER_DIR)                   # .../app
_FPK_ROOT = os.path.dirname(_APP_DIR)                     # .../novel-manager
_UI_CONFIG = os.path.join(_APP_DIR, "ui", "config")       # 桌面入口 / 网关注册
_CMD_MAIN = os.path.join(_FPK_ROOT, "cmd", "main")        # 生命周期启停脚本


# ── 解析器（纯函数，便于同时用真实文件与合成的“分歧”输入测试）──────────────────
def extract_gateway_socket(config_text):
    """从 ``app/ui/config`` 解析 gatewaySocket 声明的 socket 文件名。"""
    data = json.loads(config_text)
    entries = data[".url"]
    entry = next(iter(entries.values()))
    return entry.get("gatewaySocket")


def extract_cmd_main_socket(script_text):
    """从 ``cmd/main`` 解析 gunicorn 实际绑定的 unix socket 文件名。

    校验绑定结构完整：
      1. ``SOCKET_PATH="..."`` 定义 socket 路径；
      2. ``BIND_ADDR="unix:${SOCKET_PATH}"`` 以 unix: 方案引用它；
      3. ``-b "${BIND_ADDR}"`` 将其作为 gunicorn 绑定地址。
    任一环节缺失都返回 ``None``，从而使一致性检查失败（而非误判为一致）。
    """
    m = re.search(r'SOCKET_PATH="([^"]+)"', script_text)
    if not m:
        return None
    socket_name = m.group(1).rsplit("/", 1)[-1]  # 取路径末段，如 app.sock

    if not re.search(r'BIND_ADDR="unix:\$\{SOCKET_PATH\}"', script_text):
        return None
    if not re.search(r'-b\s+"\$\{BIND_ADDR\}"', script_text):
        return None
    return socket_name


def check_socket_consistency(gateway_socket, bound_socket):
    """一致性判定：两边解析出的 socket 文件名均存在且相等时为 True。"""
    return (
        bool(gateway_socket)
        and bool(bound_socket)
        and gateway_socket == bound_socket
    )


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ── 真实配置：必须解析成功且一致 ───────────────────────────────────────────────
def test_ui_config_declares_gateway_socket():
    socket_name = extract_gateway_socket(_read(_UI_CONFIG))
    assert socket_name, "app/ui/config 未声明 gatewaySocket"


def test_cmd_main_binds_expected_unix_socket():
    bound = extract_cmd_main_socket(_read(_CMD_MAIN))
    assert bound is not None, (
        "cmd/main 未按预期以 unix:${BIND_ADDR} 绑定 socket；"
        "网关将无法连接（改动请同步 app/ui/config 的 gatewaySocket）"
    )


def test_gateway_socket_matches_cmd_main_binding():
    ui_socket = extract_gateway_socket(_read(_UI_CONFIG))
    bound_socket = extract_cmd_main_socket(_read(_CMD_MAIN))
    assert check_socket_consistency(ui_socket, bound_socket), (
        f"网关 socket 不一致：app/ui/config gatewaySocket={ui_socket!r} "
        f"vs cmd/main 绑定={bound_socket!r}；改动任一处都必须同步"
        "（见 AGENTS.md 高风险区 #4）"
    )


# ── 分歧场景：一致性检查必须失败（守护回归）───────────────────────────────────
def test_consistency_check_fails_when_cmd_main_renames_socket():
    # cmd/main 改绑 other.sock，但 ui/config 仍声明 app.sock → 必须判为不一致
    divergent_cmd = (
        'SOCKET_PATH="${TRIM_APPDEST}/other.sock"\n'
        'BIND_ADDR="unix:${SOCKET_PATH}"\n'
        'gunicorn --factory -w 1 -b "${BIND_ADDR}" -b "127.0.0.1:${PORT}" '
        "app:create_app\n"
    )
    bound = extract_cmd_main_socket(divergent_cmd)
    assert bound == "other.sock"
    assert check_socket_consistency("app.sock", bound) is False


def test_consistency_check_fails_when_ui_config_renames_socket():
    # ui/config 改为 gateway.sock，但 cmd/main 仍绑定 app.sock → 必须判为不一致
    divergent_ui = json.dumps(
        {".url": {"NovelManager.Application": {"gatewaySocket": "gateway.sock"}}}
    )
    ui_socket = extract_gateway_socket(divergent_ui)
    assert ui_socket == "gateway.sock"
    assert check_socket_consistency(ui_socket, "app.sock") is False


def test_consistency_check_fails_when_unix_bind_missing():
    # cmd/main 只保留回退 TCP 端口、丢失 unix 绑定 → 解析为 None → 不一致
    tcp_only_cmd = (
        'SOCKET_PATH="${TRIM_APPDEST}/app.sock"\n'
        'gunicorn --factory -w 1 -b "127.0.0.1:${PORT}" app:create_app\n'
    )
    bound = extract_cmd_main_socket(tcp_only_cmd)
    assert bound is None
    assert check_socket_consistency("app.sock", bound) is False

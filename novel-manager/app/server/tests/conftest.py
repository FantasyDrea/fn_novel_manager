# -*- coding: utf-8 -*-
"""pytest 全局配置与共享 fixtures。

仅服务于单元测试，不改动任何业务行为：
- 在导入任何 ``server.*`` 模块之前，把 server 包的父目录加入 ``sys.path``，
  并将数据目录/密钥指向隔离的临时位置，避免污染仓库或依赖本机环境。
- 为 security 中间件测试提供最小 Flask 应用 fixture。
"""
import os
import sys
import tempfile

# ── 让 `import server.xxx` 可用 ───────────────────────────────────────────────
# 本文件位于 app/server/tests/，server 包在 app/server/，
# 因此需要把 app/（server 的父目录）加入 sys.path。
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)
_APP_DIR = os.path.dirname(_SERVER_DIR)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

# ── 隔离的数据目录 + 固定密钥（须在导入 server.config 之前设置）──────────────
# 使用 setdefault：若外部已显式指定则尊重外部值。
_TMP_DATA = tempfile.mkdtemp(prefix="nm_pytest_")
os.environ.setdefault("SECRET_KEY", "pytest-secret-key-not-for-production-0000000000")
os.environ.setdefault("DATA_DIR", _TMP_DATA)
os.environ.setdefault("DB_PATH", os.path.join(_TMP_DATA, "novel_manager.db"))
os.environ.setdefault("UPLOAD_DIR", os.path.join(_TMP_DATA, "uploads"))
os.environ.setdefault("LIBRARY_DIR", os.path.join(_TMP_DATA, "library"))
# 关闭开发模式：让安全中间件的“网关认证”分支完全由请求头驱动，便于分别覆盖
# “已认证”与“匿名”两条路径。security fixture 内还会再次 monkeypatch 兜底。
os.environ.setdefault("DEV_MODE", "false")

import pytest  # noqa: E402  （必须在上面的环境准备之后导入）


@pytest.fixture
def security_app(monkeypatch):
    """构建仅注册安全中间件的最小 Flask 应用，用于测试 CSRF / 网关认证豁免分支。

    强制 ``DEV_MODE=False``，使认证状态完全由请求头 ``X-Trim-Userid`` 决定，
    从而可分别覆盖“已认证网关用户”与“匿名用户”两条分支。
    """
    from flask import Flask, jsonify
    import server.config as config
    from server.utils.security import init_security, require_admin, require_auth

    # init_security 内部 `from ..config import DEV_MODE` 在调用时读取该属性，
    # 因此必须在 init_security(app) 之前完成 patch。
    monkeypatch.setattr(config, "DEV_MODE", False, raising=False)

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "pytest-app-secret"
    app.config["TESTING"] = True

    init_security(app)

    @app.route("/api/echo", methods=["GET", "POST", "PUT", "DELETE"])
    def api_echo():
        return jsonify({"ok": True})

    # 受保护端点：用于验证「网关鉴权来源信任边界」——非可信来源（回退 TCP 端口）
    # 伪造 X-Trim-* 头时，这些端点必须返回 401/403。
    @app.route("/api/admin-only", methods=["GET", "POST", "DELETE"])
    @require_admin
    def api_admin_only():
        return jsonify({"ok": True})

    @app.route("/api/needs-auth", methods=["GET", "POST"])
    @require_auth
    def api_needs_auth():
        return jsonify({"ok": True})

    @app.route("/form/submit", methods=["POST"])
    def form_submit():
        return jsonify({"ok": True})

    return app


@pytest.fixture
def client(security_app):
    return security_app.test_client()

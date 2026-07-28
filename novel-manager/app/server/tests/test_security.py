# -*- coding: utf-8 -*-
"""utils/security.py 单元测试。

重点覆盖 CSRF / 飞牛网关认证豁免分支（带/不带 token 的 /api/ JSON 请求），
以及网关用户模型与认证装饰器。所有断言基于中间件的真实行为。

security fixture（见 conftest.py）强制 DEV_MODE=False，使认证状态由请求头
``X-Trim-Userid`` 决定，从而可分别覆盖“已认证网关用户”与“匿名用户”两条路径。
"""
import logging

import pytest
from flask import g

import server.config as config
from server.config import (
    enforce_dev_mode_guardrail,
    is_production_environment,
    InsecureDevModeError,
)
from server.utils.security import (
    generate_csrf_token,
    GatewayUser,
    require_admin,
    require_auth,
    CSRF_TOKEN_KEY,
    CSRF_HEADER_NAME,
    CSRF_FORM_FIELD,
    GATEWAY_HEADER_USERID,
    GATEWAY_HEADER_ISADMIN,
    GATEWAY_HEADER_USERNAME,
    _is_trusted_gateway_source,
)

_TOKEN = "a" * 64  # 与 token_hex(32) 同长度的 ASCII，便于 compare_digest

# 请求来源模拟（见 utils/security._is_trusted_gateway_source）：
# - 可信网关来源 = unix socket，gunicorn 将 REMOTE_ADDR 置为空串；
# - 非可信来源 = 回退 TCP 端口（127.0.0.1:PORT），带真实对端地址，X-Trim-* 可被伪造。
_TRUSTED_SOURCE = {"REMOTE_ADDR": ""}          # unix socket（飞牛统一网关）
_UNTRUSTED_SOURCE = {"REMOTE_ADDR": "127.0.0.1"}  # 回退 TCP 端口


class TestCsrfAndGatewayExemption:
    def test_get_is_exempt(self, client):
        # GET 属于 CSRF_EXEMPT_METHODS，直接放行
        assert client.get("/api/echo").status_code == 200

    def test_authenticated_gateway_json_without_token_is_exempt(self, client):
        # 已认证网关用户（可信 unix socket 来源）+ JSON /api/ + 无 CSRF token → 豁免放行
        resp = client.post(
            "/api/echo",
            json={"x": 1},
            headers={GATEWAY_HEADER_USERID: "1000"},
            environ_overrides=_TRUSTED_SOURCE,
        )
        assert resp.status_code == 200

    def test_authenticated_gateway_delete_without_body_is_exempt(self, client):
        # DELETE 无 body（is_json=False）但路径以 /api/ 开头 + 已认证（可信来源）→ 豁免
        resp = client.delete(
            "/api/echo",
            headers={GATEWAY_HEADER_USERID: "1000"},
            environ_overrides=_TRUSTED_SOURCE,
        )
        assert resp.status_code == 200

    def test_valid_token_via_header_passes(self, client):
        with client.session_transaction() as sess:
            sess[CSRF_TOKEN_KEY] = _TOKEN
        resp = client.post(
            "/api/echo", json={"x": 1}, headers={CSRF_HEADER_NAME: _TOKEN}
        )
        assert resp.status_code == 200

    def test_valid_token_via_json_body_passes(self, client):
        # 匿名用户、无网关头，仅凭 JSON body 内的正确 token 通过校验
        with client.session_transaction() as sess:
            sess[CSRF_TOKEN_KEY] = _TOKEN
        resp = client.post("/api/echo", json={CSRF_FORM_FIELD: _TOKEN})
        assert resp.status_code == 200

    def test_valid_token_via_form_field_passes(self, client):
        with client.session_transaction() as sess:
            sess[CSRF_TOKEN_KEY] = _TOKEN
        resp = client.post("/form/submit", data={CSRF_FORM_FIELD: _TOKEN})
        assert resp.status_code == 200

    def test_form_request_without_token_is_blocked(self, client):
        # 非 JSON、非 /api/、匿名、无 token → 403 且返回 CSRF 错误
        resp = client.post("/form/submit", data={"a": "b"})
        assert resp.status_code == 403
        assert "CSRF" in resp.get_json()["error"]

    def test_anonymous_api_without_token_is_not_blocked(self, client):
        # 记录真实行为：匿名 + /api/ JSON + 无 token 时中间件不拦截（落到 fall-through 分支）
        resp = client.post("/api/echo", json={"x": 1})
        assert resp.status_code == 200


class TestGatewaySourceTrustBoundary:
    """网关鉴权来源信任边界（高风险区：网关鉴权 / socket 绑定）。

    仅信任来自 unix socket（飞牛统一网关）的 ``X-Trim-*`` 认证头；经回退 TCP 端口
    （``127.0.0.1:PORT``）到达的同名头可被本地进程伪造，必须视为匿名——受保护端点
    返回 401/403，且绝不据此授予管理员权限。本加固只收紧非可信来源，不放宽既有
    合法（unix socket）路径的鉴权行为。
    """

    # 攻击者经回退 TCP 端口注入的伪造网关头（自称管理员）
    _GATEWAY_ADMIN_HEADERS = {
        GATEWAY_HEADER_USERID: "1000",
        GATEWAY_HEADER_ISADMIN: "true",
        GATEWAY_HEADER_USERNAME: "gateway_admin",
    }

    # ── 非可信来源（回退 TCP 端口）：伪造头必须被拒绝 ──────────────────────────
    def test_source_check_rejects_tcp_as_untrusted(self, security_app):
        # 直接断言来源判定：TCP 对端（非空 REMOTE_ADDR）不可信
        with security_app.test_request_context(
            "/", environ_overrides=_UNTRUSTED_SOURCE
        ):
            assert _is_trusted_gateway_source() is False

    def test_forged_admin_header_via_tcp_rejected_on_admin_route(self, client):
        # 伪造 X-Trim-Isadmin=true 经 TCP 回退端口访问管理员端点 → 未认证 → 401
        resp = client.get(
            "/api/admin-only",
            headers=self._GATEWAY_ADMIN_HEADERS,
            environ_overrides=_UNTRUSTED_SOURCE,
        )
        assert resp.status_code == 401

    def test_forged_userid_header_via_tcp_rejected_on_auth_route(self, client):
        # 伪造 X-Trim-Userid 经 TCP 回退端口访问需认证端点 → 未认证 → 401
        resp = client.get(
            "/api/needs-auth",
            headers={GATEWAY_HEADER_USERID: "1000"},
            environ_overrides=_UNTRUSTED_SOURCE,
        )
        assert resp.status_code == 401

    def test_forged_admin_header_via_tcp_post_rejected(self, client):
        # 状态变更请求同样被拒（401/403）：伪造头不获得管理员身份，也不获 CSRF 豁免
        resp = client.post(
            "/api/admin-only",
            json={"x": 1},
            headers=self._GATEWAY_ADMIN_HEADERS,
            environ_overrides=_UNTRUSTED_SOURCE,
        )
        assert resp.status_code in (401, 403)

    def test_forged_admin_header_via_tcp_delete_rejected(self, client):
        resp = client.delete(
            "/api/admin-only",
            headers=self._GATEWAY_ADMIN_HEADERS,
            environ_overrides=_UNTRUSTED_SOURCE,
        )
        assert resp.status_code in (401, 403)

    # ── 可信来源（unix socket）：既有合法鉴权行为保持不变 ─────────────────────
    def test_source_check_trusts_unix_socket(self, security_app):
        with security_app.test_request_context(
            "/", environ_overrides=_TRUSTED_SOURCE
        ):
            assert _is_trusted_gateway_source() is True

    def test_trusted_gateway_admin_via_unix_socket_allowed(self, client):
        # 可信来源（unix socket，REMOTE_ADDR 为空）+ 网关管理员头 → 放行（既有行为不变）
        resp = client.get(
            "/api/admin-only",
            headers=self._GATEWAY_ADMIN_HEADERS,
            environ_overrides=_TRUSTED_SOURCE,
        )
        assert resp.status_code == 200

    def test_trusted_gateway_non_admin_blocked_from_admin_route(self, client):
        # 可信来源 + 已认证「非管理员」→ require_admin 返回 403（既有授权行为不变）
        resp = client.get(
            "/api/admin-only",
            headers={GATEWAY_HEADER_USERID: "1000", GATEWAY_HEADER_ISADMIN: "false"},
            environ_overrides=_TRUSTED_SOURCE,
        )
        assert resp.status_code == 403

    def test_trusted_gateway_auth_route_allows_authenticated(self, client):
        # 可信来源 + 已认证用户访问需认证端点 → 放行
        resp = client.get(
            "/api/needs-auth",
            headers={GATEWAY_HEADER_USERID: "1000"},
            environ_overrides=_TRUSTED_SOURCE,
        )
        assert resp.status_code == 200


class TestCsrfHelpers:
    def test_generate_csrf_token_is_stable_and_hex(self, security_app):
        from flask import session

        with security_app.test_request_context("/"):
            t1 = generate_csrf_token()
            t2 = generate_csrf_token()
            assert t1 == t2
            assert len(t1) == 64
            assert all(c in "0123456789abcdef" for c in t1)
            assert session[CSRF_TOKEN_KEY] == t1


class TestGatewayUser:
    def test_anonymous_is_not_authenticated(self):
        assert GatewayUser().is_authenticated is False

    def test_user_with_uid_is_authenticated(self):
        user = GatewayUser(uid="1000", username="alice", is_admin=True)
        assert user.is_authenticated is True
        assert user.is_admin is True
        assert user.username == "alice"


class TestAuthDecorators:
    def _protected_admin(self):
        @require_admin
        def view():
            return "ok"

        return view

    def _protected_auth(self):
        @require_auth
        def view():
            return "ok"

        return view

    def test_require_admin_blocks_anonymous(self, security_app):
        view = self._protected_admin()
        with security_app.test_request_context("/"):
            g.current_user = GatewayUser()
            _, status = view()
            assert status == 401

    def test_require_admin_blocks_non_admin(self, security_app):
        view = self._protected_admin()
        with security_app.test_request_context("/"):
            g.current_user = GatewayUser(uid="1", is_admin=False)
            _, status = view()
            assert status == 403

    def test_require_admin_allows_admin(self, security_app):
        view = self._protected_admin()
        with security_app.test_request_context("/"):
            g.current_user = GatewayUser(uid="1", is_admin=True)
            assert view() == "ok"

    def test_require_auth_blocks_anonymous(self, security_app):
        view = self._protected_auth()
        with security_app.test_request_context("/"):
            g.current_user = GatewayUser()
            _, status = view()
            assert status == 401

    def test_require_auth_allows_authenticated_non_admin(self, security_app):
        view = self._protected_auth()
        with security_app.test_request_context("/"):
            g.current_user = GatewayUser(uid="1", is_admin=False)
            assert view() == "ok"


class TestBooksDeleteEndpointAuthorization:
    """真实端点 ``DELETE /api/books/<id>`` 的授权接线直接回归（高风险区 #3）。

    TestAuthDecorators 只验证 require_admin 装饰器本身；本类把断言钉到
    ``routes/books.py::delete_book`` 的真实路由上——若有人移除/替换该端点的
    ``@require_admin``，这里的 401/403 断言即失败，使 routes/books.py 的
    授权/删除改动在本地检查路由中获得直接回归（见 check_routing 台账）。
    删除本身由 book_service 承担，此处用哨兵替换以聚焦授权层，不触及数据库。
    """

    @pytest.fixture
    def books_client(self, monkeypatch):
        """init_security + 真实 books 蓝图的最小应用（DEV_MODE=False）。"""
        from flask import Flask
        from server.routes import books
        from server.utils.security import init_security

        monkeypatch.setattr(config, "DEV_MODE", False, raising=False)
        # 哨兵：授权通过后才会命中，避免真实删库逻辑/数据库依赖
        monkeypatch.setattr(books.book_service, "delete_book", lambda book_id: None)

        app = Flask(__name__)
        app.config["SECRET_KEY"] = "pytest-app-secret"
        app.config["TESTING"] = True
        init_security(app)
        app.register_blueprint(books.bp)
        return app.test_client()

    def test_anonymous_delete_book_returns_401(self, books_client):
        # 匿名用户（无网关头）删除书籍 → require_admin 拦截 401
        resp = books_client.delete("/api/books/1", environ_overrides=_UNTRUSTED_SOURCE)
        assert resp.status_code == 401

    def test_forged_admin_header_via_tcp_delete_book_rejected(self, books_client):
        # 回退 TCP 端口伪造管理员头 → 不可信来源视为匿名 → 401
        resp = books_client.delete(
            "/api/books/1",
            headers={
                GATEWAY_HEADER_USERID: "1000",
                GATEWAY_HEADER_ISADMIN: "true",
            },
            environ_overrides=_UNTRUSTED_SOURCE,
        )
        assert resp.status_code == 401

    def test_trusted_non_admin_delete_book_returns_403(self, books_client):
        # 可信来源 + 已认证非管理员 → 403（权限不足）
        resp = books_client.delete(
            "/api/books/1",
            headers={
                GATEWAY_HEADER_USERID: "1000",
                GATEWAY_HEADER_ISADMIN: "false",
            },
            environ_overrides=_TRUSTED_SOURCE,
        )
        assert resp.status_code == 403

    def test_trusted_admin_delete_book_allowed(self, books_client):
        # 可信来源 + 网关管理员 → 通过授权闸门，到达视图并返回 200
        resp = books_client.delete(
            "/api/books/1",
            headers={
                GATEWAY_HEADER_USERID: "1000",
                GATEWAY_HEADER_ISADMIN: "true",
            },
            environ_overrides=_TRUSTED_SOURCE,
        )
        assert resp.status_code == 200
        assert resp.get_json()["book_id"] == 1


class TestDevModeProductionGuardrail:
    """生产环境误开 DEV_MODE 认证旁路时的“快速失败”护栏。

    生产标志（TRIM_APPDEST/TRIM_PKGVAR）由飞牛 fnOS 运行时注入，本地开发与
    测试进程默认不设置，因此这里用 monkeypatch 显式模拟生产/本地两种环境。
    """

    def test_local_dev_keeps_dev_mode_unchanged(self, monkeypatch):
        # 无生产标志（本地开发）：DEV_MODE 原值保持不变，行为与既有一致
        monkeypatch.delenv("TRIM_APPDEST", raising=False)
        monkeypatch.delenv("TRIM_PKGVAR", raising=False)
        assert is_production_environment() is False
        assert enforce_dev_mode_guardrail(True) is True
        assert enforce_dev_mode_guardrail(False) is False

    def test_production_without_dev_mode_is_unaffected(self, monkeypatch):
        # 生产环境但未开 DEV_MODE：正常放行，返回 False，不抛异常
        monkeypatch.setenv("TRIM_APPDEST", "/usr/trim/app/NovelManager")
        assert is_production_environment() is True
        assert enforce_dev_mode_guardrail(False) is False

    def test_production_with_dev_mode_terminates_startup(self, monkeypatch, caplog):
        # 生产标志 + DEV_MODE=true → 记录 critical 并终止启动（抛 InsecureDevModeError）
        monkeypatch.setenv("TRIM_PKGVAR", "/usr/trim/var/NovelManager")
        with caplog.at_level(logging.CRITICAL):
            with pytest.raises(InsecureDevModeError):
                enforce_dev_mode_guardrail(True)
        assert any(r.levelno == logging.CRITICAL for r in caplog.records)

    def test_production_with_dev_mode_refuses_bypass_when_not_terminating(
        self, monkeypatch, caplog
    ):
        # terminate=False（安全中间件的防御分支）：拒绝启用旁路，安全降级返回 False
        monkeypatch.setenv("TRIM_APPDEST", "/usr/trim/app/NovelManager")
        with caplog.at_level(logging.CRITICAL):
            result = enforce_dev_mode_guardrail(True, terminate=False)
        assert result is False
        assert any(r.levelno == logging.CRITICAL for r in caplog.records)

    def test_create_app_aborts_in_production_with_dev_mode(self, monkeypatch):
        # 端到端：create_app 在“生产标志 + DEV_MODE=true”误配置下快速失败终止启动
        from server.app import create_app

        monkeypatch.setenv("TRIM_APPDEST", "/usr/trim/app/NovelManager")
        monkeypatch.setattr(config, "DEV_MODE", True, raising=False)
        with pytest.raises(InsecureDevModeError):
            create_app()

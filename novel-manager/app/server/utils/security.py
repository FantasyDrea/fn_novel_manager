# utils/security.py — 安全中间件（CSRF 保护 + 飞牛网关认证）
"""
提供两个核心安全功能：
1. CSRF Token 保护：对所有状态变更请求（POST/PUT/DELETE）校验 Token
2. 飞牛网关认证：读取网关注入的用户 Header，支持开发模式绕过
"""

import secrets
import logging
from functools import wraps

from flask import request, session, g, jsonify

logger = logging.getLogger(__name__)

# ─── CSRF 保护 ───────────────────────────────────────────────────────────────

# 不需要 CSRF 验证的方法
CSRF_EXEMPT_METHODS = frozenset(["GET", "HEAD", "OPTIONS"])

# CSRF Token 的 session key
CSRF_TOKEN_KEY = "_csrf_token"

# 请求头名称（前端通过此 Header 或表单字段传递 Token）
CSRF_HEADER_NAME = "X-CSRF-Token"
CSRF_FORM_FIELD = "csrf_token"


def generate_csrf_token() -> str:
    """生成或获取当前会话的 CSRF Token。"""
    if CSRF_TOKEN_KEY not in session:
        session[CSRF_TOKEN_KEY] = secrets.token_hex(32)
    return session[CSRF_TOKEN_KEY]


def _validate_csrf_token() -> bool:
    """校验请求中的 CSRF Token 是否与 session 中的匹配。"""
    session_token = session.get(CSRF_TOKEN_KEY)
    if not session_token:
        return False

    # 优先从 Header 获取，然后从表单字段获取
    request_token = request.headers.get(CSRF_HEADER_NAME)
    if not request_token:
        # 尝试从 JSON body 获取
        if request.is_json:
            json_data = request.get_json(silent=True)
            if json_data:
                request_token = json_data.get(CSRF_FORM_FIELD)
        else:
            request_token = request.form.get(CSRF_FORM_FIELD)

    if not request_token:
        return False

    return secrets.compare_digest(session_token, request_token)


# ─── 飞牛网关认证 ─────────────────────────────────────────────────────────────

# 飞牛统一网关注入的认证 Header
GATEWAY_HEADER_USERID = "X-Trim-Userid"
GATEWAY_HEADER_ISADMIN = "X-Trim-Isadmin"
GATEWAY_HEADER_USERNAME = "X-Trim-Username"


class GatewayUser:
    """表示通过飞牛网关认证的用户。"""

    def __init__(self, uid: str = None, username: str = None, is_admin: bool = False):
        self.uid = uid
        self.username = username
        self.is_admin = is_admin

    @property
    def is_authenticated(self) -> bool:
        return self.uid is not None

    def __repr__(self):
        return f"<GatewayUser uid={self.uid} username={self.username} admin={self.is_admin}>"


def _is_trusted_gateway_source() -> bool:
    """判断当前请求是否来自可信的网关来源（unix socket）。

    生产部署（见 cmd/main）中 gunicorn 同时绑定两处：
      - ``unix:${TRIM_APPDEST}/app.sock``：飞牛统一网关反向代理「已认证」请求的通道，
        网关会在此注入 ``X-Trim-*`` 认证头；
      - ``127.0.0.1:PORT``：回退 TCP 端口，仅用于兑容旧版无网关场景。

    gunicorn 对 unix socket 连接会将 WSGI ``REMOTE_ADDR`` 置为空串，而 TCP 连接则带有
    真实对端地址（如 ``127.0.0.1``）。因此仅当 ``REMOTE_ADDR`` 为空时才认为请求来自
    可信网关；任何经回退 TCP 端口伪造 ``X-Trim-*`` 头冒充（管理员）的请求都会被判为
    不可信来源，从而不被授予身份。
    """
    remote_addr = (request.environ.get("REMOTE_ADDR") or "").strip()
    return remote_addr == ""


def _get_gateway_user() -> GatewayUser:
    """从请求 Header 中提取飞牛网关注入的用户信息。

    安全边界：仅信任来自可信网关来源（unix socket）的认证头。若请求经回退 TCP 端口
    到达，其 ``X-Trim-*`` 头可被任意本地进程伪造，故一律视为匿名用户，交由
    require_auth / require_admin 返回 401/403，不会据此授予身份或管理员权限。
    """
    if not _is_trusted_gateway_source():
        return GatewayUser()

    uid = request.headers.get(GATEWAY_HEADER_USERID)
    username = request.headers.get(GATEWAY_HEADER_USERNAME)
    is_admin = request.headers.get(GATEWAY_HEADER_ISADMIN, "").lower() == "true"

    if uid:
        return GatewayUser(uid=uid, username=username, is_admin=is_admin)
    return GatewayUser()


# ─── 中间件注册 ─────────────────────────────────────────────────────────────────


def init_security(app):
    """注册安全中间件到 Flask 应用。

    功能:
    1. 每个请求前解析网关用户 → g.current_user
    2. 对状态变更请求校验 CSRF Token（API 路由使用 Header 方式）
    3. 向模板上下文注入 csrf_token() 函数
    """
    from ..config import DEV_MODE, enforce_dev_mode_guardrail

    # 安全护栏：即使生产环境误开 DEV_MODE，也拒绝启用认证旁路（退化为安全行为）。
    # 启动终止由 create_app 的护栏负责，此处不终止，仅做防御性兜底。
    dev_mode = enforce_dev_mode_guardrail(DEV_MODE, terminate=False)

    @app.before_request
    def _security_before_request():
        # ── 解析网关用户 ──
        if dev_mode:
            # 开发模式：模拟管理员身份，不影响本地测试
            g.current_user = GatewayUser(
                uid="1000", username="dev_admin", is_admin=True
            )
        else:
            g.current_user = _get_gateway_user()

        # ── CSRF 校验 ──
        if request.method in CSRF_EXEMPT_METHODS:
            return None

        # DEV_MODE 下完全豁免 CSRF 检查
        if dev_mode:
            return None

        # 对 API 路由（JSON 请求）执行 CSRF 检查
        # 注意: 飞牛网关在生产环境已提供隔离，CSRF 主要防范同源嵌入攻击
        if not _validate_csrf_token():
            # 已认证用户通过网关访问 API 路由时豁免 CSRF
            # （DELETE/PUT 请求可能无 body，request.is_json 为 False）
            if g.current_user.is_authenticated and (
                request.is_json or request.path.startswith("/api/")
            ):
                return None
            # 表单请求必须携带 CSRF Token
            if not request.is_json and not request.path.startswith("/api/"):
                logger.warning(
                    "CSRF token 验证失败: method=%s path=%s",
                    request.method,
                    request.path,
                )
                return jsonify({"error": "CSRF token 验证失败，请刷新页面重试"}), 403

    @app.context_processor
    def _inject_csrf_token():
        """向模板注入 csrf_token 供表单使用。"""
        return {"csrf_token": generate_csrf_token}


def require_admin(f):
    """装饰器：要求当前用户为管理员。"""

    @wraps(f)
    def decorated(*args, **kwargs):
        user = getattr(g, "current_user", None)
        if not user or not user.is_authenticated:
            return jsonify({"error": "未认证，请通过飞牛桌面访问"}), 401
        if not user.is_admin:
            return jsonify({"error": "权限不足，需要管理员权限"}), 403
        return f(*args, **kwargs)

    return decorated


def require_auth(f):
    """装饰器：要求用户已认证（非管理员也可）。"""

    @wraps(f)
    def decorated(*args, **kwargs):
        user = getattr(g, "current_user", None)
        if not user or not user.is_authenticated:
            return jsonify({"error": "未认证，请通过飞牛桌面访问"}), 401
        return f(*args, **kwargs)

    return decorated

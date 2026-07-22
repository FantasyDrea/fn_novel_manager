# config.py — 配置管理（自读 settings.conf，兼容 fnOS 环境）
import os
import secrets
import logging

logger = logging.getLogger(__name__)

# 从 fnOS 环境变量获取数据目录
# 优先级: CUSTOM_DATA_DIR（安装向导配置） > DATA_DIR（系统默认） > ../../var（回退）
DATA_DIR = os.environ.get('CUSTOM_DATA_DIR') or os.environ.get(
    'DATA_DIR',
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), 'var')
)
DB_PATH = os.environ.get('DB_PATH', os.path.join(DATA_DIR, 'novel_manager.db'))
UPLOAD_DIR = os.environ.get('UPLOAD_DIR', os.path.join(DATA_DIR, 'uploads'))
LIBRARY_DIR = os.environ.get('LIBRARY_DIR', os.path.join(DATA_DIR, 'library'))

# 开发模式标志（本地开发时设置 DEV_MODE=true 跳过网关认证）
DEV_MODE = os.environ.get('DEV_MODE', '').lower() in ('true', '1', 'yes')

# 生产/打包环境标志：飞牛 fnOS 运行时会注入以下环境变量（见 cmd/main）；
# 本地开发（run_dev.py / dev_config.py）与单元测试均不会设置它们。
PRODUCTION_ENV_FLAGS = ('TRIM_APPDEST', 'TRIM_PKGVAR')


class InsecureDevModeError(RuntimeError):
    """在生产环境启用 DEV_MODE 认证旁路时抛出，用于快速失败终止启动。"""


def detect_production_flags() -> list:
    """返回当前已设置的生产环境标志名列表（用于日志与诊断）。"""
    return [flag for flag in PRODUCTION_ENV_FLAGS if os.environ.get(flag)]


def is_production_environment() -> bool:
    """检测是否运行于飞牛 fnOS 生产/打包环境。"""
    return bool(detect_production_flags())


def enforce_dev_mode_guardrail(dev_mode: bool = None, *, terminate: bool = True) -> bool:
    """安全护栏：禁止在生产环境启用 DEV_MODE 认证旁路。

    DEV_MODE=true 会让安全中间件模拟管理员身份、跳过网关认证
    （见 utils/security.py）。若在飞牛生产环境误开该开关，任何人都能以
    管理员身份访问，属于严重安全风险，因此在此“快速失败”。

    - 本地开发（未检测到生产标志）：保持既有 DEV_MODE 行为不变，原样返回。
    - 生产环境（TRIM_APPDEST/TRIM_PKGVAR 已设置）且 DEV_MODE 为真：记录
      critical 级日志；``terminate=True`` 时抛出 InsecureDevModeError 终止
      启动，否则拒绝启用旁路并返回 False。

    :param dev_mode: 待校验的 DEV_MODE 值；为 None 时读取模块级 DEV_MODE。
    :param terminate: 违规时是否直接终止启动（抛异常）。
    :return: 经护栏校验后可安全使用的 DEV_MODE 值。
    """
    if dev_mode is None:
        dev_mode = DEV_MODE
    if not (dev_mode and is_production_environment()):
        return dev_mode

    flags = detect_production_flags()
    logger.critical(
        "检测到生产环境标志 %s 同时启用了 DEV_MODE 认证旁路；"
        "为防止未授权的管理员访问，已拒绝启用认证旁路。"
        "请在生产环境取消设置 DEV_MODE 环境变量。",
        flags,
    )
    if terminate:
        raise InsecureDevModeError(
            "拒绝在生产环境启用 DEV_MODE 认证旁路（检测到生产标志: %s）"
            % ", ".join(flags)
        )
    return False


def _get_or_create_secret_key() -> str:
    """获取或生成持久化的 SECRET_KEY。

    优先级：
    1. 环境变量 SECRET_KEY
    2. DATA_DIR/.secret_key 文件中的持久化密钥
    3. 自动生成并持久化新密钥
    """
    # 优先从环境变量读取
    env_key = os.environ.get('SECRET_KEY')
    if env_key:
        return env_key

    # 尝试从持久化文件读取
    secret_file = os.path.join(DATA_DIR, '.secret_key')
    try:
        if os.path.isfile(secret_file):
            with open(secret_file, 'r') as f:
                key = f.read().strip()
                if len(key) >= 32:
                    return key
    except OSError:
        pass

    # 生成新的随机密钥并持久化
    new_key = secrets.token_hex(32)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(secret_file, 'w') as f:
            f.write(new_key)
        # 限制文件权限（仅 Linux）
        try:
            os.chmod(secret_file, 0o600)
        except (OSError, AttributeError):
            pass
    except OSError:
        pass  # 无法持久化时仍使用内存中的密钥

    return new_key


class Config:
    """Flask 基础配置"""
    SECRET_KEY = _get_or_create_secret_key()
    SQLALCHEMY_DATABASE_URI = f'sqlite:///{DB_PATH}'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024  # 100MB 上传限制
    UPLOAD_FOLDER = UPLOAD_DIR
    LIBRARY_FOLDER = LIBRARY_DIR

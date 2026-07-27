# app.py — Flask 应用工厂入口
import os
import logging
from flask import Flask
from .config import Config
from .models import db
from .models.shelf import Shelf


def _configure_logging():
    """配置应用日志系统。

    开发模式 (DEV_MODE=true)：DEBUG 级别，输出到 stderr。
    生产模式：WARNING 级别，输出到 stderr（gunicorn 会捕获转发）。
    第三方库（SQLAlchemy、Flask）日志级别设为 WARNING 以减少噪音。
    """
    import sys
    from .config import DEV_MODE

    level = logging.DEBUG if DEV_MODE else logging.WARNING
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    ))

    root = logging.getLogger()
    root.setLevel(level)
    # 替换已有 handler 避免重复（如 pytest fixtures 可能导致重复注册）
    root.handlers.clear()
    root.addHandler(handler)

    # 抑制第三方库噪音
    logging.getLogger('sqlalchemy').setLevel(logging.WARNING)
    logging.getLogger('werkzeug').setLevel(logging.WARNING)


def _cleanup_stale_exports(upload_folder: str):
    """清理超过 1 小时的残留导出临时文件。"""
    import glob
    import time

    export_pattern = os.path.join(upload_folder, 'export_*')
    cutoff = time.time() - 3600  # 1 小时前
    for f in glob.glob(export_pattern):
        try:
            if os.path.getmtime(f) < cutoff:
                os.remove(f)
        except OSError:
            pass


def _migrate_database(db_instance):
    """为旧数据库添加新增的列（幂等操作，重复调用无害）。"""
    engine = db_instance.engine
    if 'sqlite' not in str(engine.url):
        return

    inspector = db_instance.inspect(engine)
    table_names = inspector.get_table_names()

    needed_migrations = {
        'books': ['metadata_version'],
        'data': ['metadata_version'],
    }

    for table, columns in needed_migrations.items():
        if table not in table_names:
            continue
        existing_cols = {col['name'] for col in inspector.get_columns(table)}
        for col_name in columns:
            if col_name not in existing_cols:
                try:
                    sql = f"ALTER TABLE {table} ADD COLUMN {col_name} INTEGER DEFAULT 0"
                    db_instance.session.execute(db_instance.text(sql))
                    db_instance.session.commit()
                except Exception:
                    db_instance.session.rollback()


def _init_default_status_shelves():
    """初始化默认书籍状态分类：完结、连载中、断更"""
    defaults = ['完结', '连载中', '断更']
    for name in defaults:
        if not Shelf.query.filter_by(name=name).first():
            db.session.add(Shelf(name=name))
    db.session.commit()


def create_app():
    """创建并配置 Flask 应用"""
    # ── 日志配置（最早执行，确保后续模块日志可达）──
    _configure_logging()

    # 安全护栏：生产环境误开 DEV_MODE 认证旁路时快速失败，直接终止启动
    from .config import enforce_dev_mode_guardrail
    enforce_dev_mode_guardrail()

    app = Flask(__name__)
    app.config.from_object(Config)

    # 静态文件缓存控制：CSS/JS/图片缓存 1 小时（开发时可缩短）
    app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 3600

    # 初始化数据库
    db.init_app(app)

    # 初始化安全中间件（CSRF + 网关认证）
    from .utils.security import init_security
    init_security(app)

    # ── 数据迁移检查 ──
    lib_dir = app.config.get('LIBRARY_FOLDER', '')
    if lib_dir:
        from .services.data_migration import (
            check_data_integrity, init_empty_data, repair_partial_data
        )
        data_dir = os.path.dirname(lib_dir) if lib_dir else ''
        status = check_data_integrity(data_dir)
        if status['status'] == 'empty':
            init_empty_data(data_dir)
        elif status['status'] == 'partial':
            repair_partial_data(data_dir)

    # 确保数据目录存在
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config['LIBRARY_FOLDER'], exist_ok=True)

    # 清理超过 1 小时的残留导出临时文件
    _cleanup_stale_exports(app.config['UPLOAD_FOLDER'])

    # 创建表并初始化默认数据
    with app.app_context():
        from .models import init_models
        init_models()
        db.create_all()

        # ── 数据库迁移：为旧数据库添加缺失的列 ──
        _migrate_database(db)

        # 不再预置评分值（v2.0: 评分改为 0.0~10.0 浮点，按需创建）
        # 旧版整数评分数据由 DB 迁移自然过渡

        # 初始化默认状态分类
        _init_default_status_shelves()

    # 注册路由
    from .routes import main, books, reader, chapters, export, progress, shelves, tags, folders
    app.register_blueprint(main.bp)
    app.register_blueprint(books.bp)
    app.register_blueprint(reader.bp)
    app.register_blueprint(chapters.bp)
    app.register_blueprint(export.bp)
    app.register_blueprint(progress.bp)
    app.register_blueprint(shelves.bp)
    app.register_blueprint(tags.bp)
    app.register_blueprint(folders.bp)

    # Register Jinja2 helper functions and custom filters
    @app.template_filter('safe_content')
    def safe_content_filter(text):
        """将章节纯文本内容转换为安全的 HTML 段落（防 XSS）。"""
        from markupsafe import Markup
        from .utils.text_utils import text_to_html, sanitize_html
        if not text:
            return Markup('')
        # 如果内容包含 HTML 标签，执行消毒；否则将纯文本转为安全 HTML
        if '<' in text and '>' in text:
            return Markup(sanitize_html(text))
        return Markup(text_to_html(text))

    @app.template_filter('format_pubdate')
    def format_pubdate(value):
        """将 ISO 8601 或纯日期字符串格式化为 '年-月-日 时:分:秒' 显示。"""
        import re
        if not value:
            return ''
        value = value.strip()
        try:
            from datetime import datetime, timezone, timedelta
            # 尝试解析 ISO 8601 格式: 2010-03-17T16:00:00+00:00
            dt = datetime.fromisoformat(value)
            # 转为北京时间显示
            dt = dt.astimezone(timezone(timedelta(hours=8)))
            return dt.strftime('%Y-%m-%d %H:%M:%S')
        except (ValueError, TypeError):
            pass
        # fallback: 尝试只取日期部分
        match = re.match(r'^(\d{4}-\d{2}-\d{2})', value)
        if match:
            return match.group(1)
        return value

    @app.context_processor
    def inject_helpers():
        from flask import request, url_for as _url_for
        import urllib.parse

        def update_filter(**kwargs):
            """Generate URL preserving current query params but overriding specified ones."""
            args = dict(request.args)
            for k, v in kwargs.items():
                if v:
                    args[k] = v
                else:
                    args.pop(k, None)
            return request.path + '?' + urllib.parse.urlencode(args, doseq=True) if args else request.path

        def paginate_url(page_num):
            """Generate URL for a specific page number, preserving current filters."""
            args = dict(request.args)
            args['page'] = str(page_num)
            return request.path + '?' + urllib.parse.urlencode(args, doseq=True)

        return dict(update_filter=update_filter, paginate_url=paginate_url)

    # 404 错误处理：API 请求返回 JSON，页面请求重定向首页
    @app.errorhandler(404)
    def not_found(e):
        from flask import redirect, url_for, jsonify, request
        # API 路由或 JSON 请求返回结构化错误
        if request.path.startswith('/api/') or request.accept_mimetypes.best == 'application/json':
            return jsonify({'error': e.description or '资源不存在'}), 404
        return redirect(url_for('main.index'))

    # 性能优化：为 API 响应添加缓存控制头
    @app.after_request
    def _add_cache_headers(response):
        from flask import request
        # 静态文件由 Flask 内置的 send_file 处理
        if request.path.startswith('/static/'):
            return response

        # API GET 请求：允许客户端缓存 60s + 必须重新验证
        if request.path.startswith('/api/') and request.method == 'GET':
            if response.status_code == 200:
                response.headers.setdefault('Cache-Control', 'private, max-age=60, must-revalidate')
            else:
                response.headers.setdefault('Cache-Control', 'no-cache')
        # 非 GET 请求不缓存
        elif request.method != 'GET':
            response.headers['Cache-Control'] = 'no-store'

        return response

    return app

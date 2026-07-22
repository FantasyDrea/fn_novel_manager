# models/__init__.py — 模型包初始化
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

# 延迟导入模型以确保 db 已初始化
def init_models():
    from . import book
    from . import chapter
    from . import reading
    from . import shelf
    from . import folder

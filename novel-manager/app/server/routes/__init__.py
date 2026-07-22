# routes/__init__.py — 路由包初始化
"""
路由规范:
- 书籍 API: /api/books/       (RESTful 规范)
- 其他 API: /{resource}/api/   (待迁移到 /api/{resource}/)
- 页面路由: /{path}           (HTML 渲染)
"""
# 显式导入子模块
from . import main
from . import books
from . import reader
from . import chapters
from . import export
from . import progress
from . import shelves
from . import tags
from . import folders

# 公共工具重导出，供各路由模块统一引用
from ..utils.response_helpers import error_response  # noqa: F401
from ..utils.request_helpers import parse_book_list_params  # noqa: F401

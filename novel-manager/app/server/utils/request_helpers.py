"""请求参数解析公共工具。"""

from flask import request


def parse_book_list_params() -> dict:
    """解析书籍列表请求的通用查询参数。

    用于 API 路由和页面路由的统一参数解析，避免重复代码。

    Returns:
        dict: 包含 page, per_page, search, tag, author, series,
              shelf, folder, sort_by, order, view, word_count_range,
              search_fields 等字段
    """
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    if per_page > 100:
        per_page = 100

    return {
        'page': page,
        'per_page': per_page,
        'search': request.args.get('search', '').strip() or None,
        'search_fields': request.args.get('search_fields', '').strip() or 'title,description',
        'tag': request.args.get('tag', '').strip() or None,
        'author': request.args.get('author', '').strip() or None,
        'series': request.args.get('series', '').strip() or None,
        'shelf': request.args.get('shelf', '').strip() or None,
        'folder': request.args.get('folder', '').strip() or None,
        'sort_by': request.args.get('sort_by', 'timestamp').strip(),
        'order': request.args.get('order', 'desc').strip(),
        'view': request.args.get('view', 'grid').strip(),
        'word_count_range': request.args.get('word_count_range', '').strip() or None,
    }

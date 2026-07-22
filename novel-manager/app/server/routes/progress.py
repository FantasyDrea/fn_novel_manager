# routes/progress.py — 阅读进度 API 路由
"""提供阅读进度的查询与保存功能。

每个书籍只保留一条进度记录，通过 book_id 唯一标识。
"""

import logging

from flask import Blueprint, jsonify, request

from ..services import reading_service

logger = logging.getLogger(__name__)

bp = Blueprint('progress', __name__, url_prefix='/api/reading')


from ..utils.response_helpers import error_response as _error_response


@bp.route('/progress/<int:book_id>', methods=['GET'])
def get_progress(book_id):
    """获取指定书籍的阅读进度。

    返回:
        200: {
            'book_id': int,
            'chapter_index': int,
            'scroll_percent': float,
            'last_read_at': str
        }
        404: 未找到进度记录
    """
    try:
        progress = reading_service.get_progress(book_id)
        if progress is None:
            return _error_response(
                f'未找到书籍 (id={book_id}) 的阅读进度记录', 404
            )
        return jsonify(progress)
    except Exception as exc:
        logger.exception("获取阅读进度失败: book_id=%d", book_id)
        return _error_response(f'获取阅读进度失败: {str(exc)}', 500)


@bp.route('/progress', methods=['POST'])
def save_progress():
    """保存或更新阅读进度。

    请求体 (JSON):
        {
            'book_id': int,        # 必填
            'chapter_index': int,  # 必填，>= 1
            'scroll_percent': float # 必填，0.0 ~ 100.0
        }

    返回:
        201: {'message': str, 'book_id': int}
        200: {'message': str, 'book_id': int} (更新已有记录)
        400: 请求参数不合法
    """
    data = request.get_json(silent=True)
    if data is None:
        return _error_response('请求体不是有效的 JSON', 400)

    # ── 参数校验 ──
    book_id = data.get('book_id')
    if book_id is None:
        return _error_response('缺少必填字段: book_id', 400)
    try:
        book_id = int(book_id)
    except (TypeError, ValueError):
        return _error_response('book_id 必须为整数', 400)

    chapter_index = data.get('chapter_index')
    if chapter_index is None:
        return _error_response('缺少必填字段: chapter_index', 400)
    try:
        chapter_index = int(chapter_index)
    except (TypeError, ValueError):
        return _error_response('chapter_index 必须为整数', 400)
    if chapter_index < 1:
        return _error_response('chapter_index 必须 >= 1', 400)

    scroll_percent = data.get('scroll_percent')
    if scroll_percent is None:
        return _error_response('缺少必填字段: scroll_percent', 400)
    try:
        scroll_percent = float(scroll_percent)
    except (TypeError, ValueError):
        return _error_response('scroll_percent 必须为数字', 400)

    # ── 判断是新建还是更新 ──
    existing = reading_service.get_progress(book_id)
    is_new = existing is None

    try:
        reading_service.save_progress(book_id, chapter_index, scroll_percent)
    except ValueError as exc:
        logger.warning("保存阅读进度失败 (参数错误): %s", exc)
        return _error_response(str(exc), 400)
    except Exception as exc:
        logger.exception("保存阅读进度失败: book_id=%d", book_id)
        return _error_response(f'保存阅读进度失败: {str(exc)}', 500)

    status_code = 201 if is_new else 200
    return jsonify({
        'message': '阅读进度已保存',
        'book_id': book_id,
        'chapter_index': chapter_index,
        'scroll_percent': scroll_percent,
    }), status_code

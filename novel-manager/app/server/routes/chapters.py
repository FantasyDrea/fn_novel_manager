# routes/chapters.py — 章节管理 API 路由
"""提供章节列表、单章内容获取、重新分章等功能。"""

import logging

from flask import Blueprint, jsonify, request

from ..services import chapter_service

logger = logging.getLogger(__name__)

bp = Blueprint('chapters', __name__, url_prefix='/api/chapters')


from ..utils.response_helpers import error_response as _error_response


@bp.route('/<int:book_id>', methods=['GET'])
def list_chapters(book_id):
    """获取指定书籍的章节列表（不含正文内容）。

    返回:
        [{'id': int, 'book_id': int, 'index_num': int,
          'title': str, 'word_count': int}, ...]
    """
    try:
        chapters = chapter_service.get_chapters(book_id)
        return jsonify(chapters)
    except Exception as exc:
        logger.exception("获取章节列表失败: book_id=%d", book_id)
        if hasattr(exc, 'code') and exc.code == 404:
            return _error_response(str(exc.description), 404)
        return _error_response(f'获取章节列表失败: {str(exc)}', 500)


@bp.route('/<int:book_id>/<int:chapter_index>', methods=['GET'])
def get_chapter(book_id, chapter_index):
    """获取指定章节的完整内容（含正文）。

    路径参数:
        book_id       - 书籍 ID
        chapter_index - 章节序号（index_num，从 1 开始）

    返回:
        章节字典，包含 content 字段
    """
    try:
        chapter = chapter_service.get_chapter(book_id, chapter_index)

        # 同时获取相邻章节导航信息
        try:
            adjacent = chapter_service.get_adjacent_chapters(book_id, chapter_index)
            chapter['prev_index'] = adjacent.get('prev_index')
            chapter['next_index'] = adjacent.get('next_index')
            chapter['total_chapters'] = adjacent.get('total_chapters')
        except Exception:
            # 导航信息获取失败不影响主数据返回
            chapter['prev_index'] = None
            chapter['next_index'] = None
            chapter['total_chapters'] = 0

        return jsonify(chapter)
    except Exception as exc:
        logger.exception(
            "获取章节失败: book_id=%d, chapter_index=%d", book_id, chapter_index
        )
        if hasattr(exc, 'code') and exc.code == 404:
            return _error_response(str(exc.description), 404)
        return _error_response(f'获取章节失败: {str(exc)}', 500)


@bp.route('/<int:book_id>/resplit', methods=['POST'])
def resplit_chapters(book_id):
    """重新对书籍的 TXT 源文件执行章节拆分。

    请求体 (JSON, 可选):
        {'patterns': ['正则1', '正则2', ...]}
        - patterns 为空或不传则使用默认拆分模式

    返回:
        200: {'book_id': int, 'old_chapter_count': int,
              'new_chapter_count': int, 'title': str}
    """
    try:
        data = request.get_json(silent=True) or {}
        custom_patterns = data.get('patterns', None)

        result = chapter_service.re_split_book(book_id, custom_patterns)
        return jsonify(result)

    except ValueError as exc:
        logger.warning("重新分章失败 (业务错误): %s", exc)
        return _error_response(str(exc), 400)

    except Exception as exc:
        logger.exception("重新分章失败: book_id=%d", book_id)
        if hasattr(exc, 'code') and exc.code == 404:
            return _error_response(str(exc.description), 404)
        return _error_response(f'重新分章失败: {str(exc)}', 500)

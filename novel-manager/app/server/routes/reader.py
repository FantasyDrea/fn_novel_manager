# routes/reader.py — 阅读器页面路由
"""渲染书籍阅读器页面，处理章节跳转与进度恢复。"""

import logging

from flask import (
    Blueprint, render_template, redirect,
    url_for, flash, current_app, request,
)

from ..services import book_service, chapter_service, reading_service

logger = logging.getLogger(__name__)

bp = Blueprint('reader', __name__, url_prefix='/read')


@bp.route('/<int:book_id>')
def read_book(book_id):
    """渲染阅读器页面。

    行为:
        1. 从查询参数 ?chapter=N 加载指定章节（缺省则从进度恢复或第一章）
        2. 如果书籍没有章节，跳转回书籍详情页并提示
    """
    # ── 加载书籍信息 ──
    try:
        book = book_service.get_book(book_id)
    except Exception:
        flash('书籍不存在或已被删除', 'error')
        return redirect(url_for('main.index'))

    # ── 获取章节列表（使用服务层） ──
    chapters_data = chapter_service.get_chapters(book_id)
    chapters = chapters_data  # get_chapters 返回 dict 列表

    # 无章节时重定向
    if not chapters:
        flash('该书籍暂无章节内容，请先上传文件进行分章处理', 'warning')
        return redirect(url_for('main.index'))

    # ── 确定当前章节索引 ──
    # 优先级: 查询参数 > 阅读进度 > 第一章
    chapter_index = request.args.get('chapter', type=int)
    progress = None

    if chapter_index is None:
        # 尝试恢复阅读进度
        progress = reading_service.get_progress(book_id)
        if progress and progress.get('chapter_index'):
            saved_index = progress['chapter_index']
            # 确保进度中的章节序号仍然有效
            if 1 <= saved_index <= len(chapters):
                chapter_index = saved_index

    if chapter_index is None or chapter_index < 1 or chapter_index > len(chapters):
        chapter_index = 1

    # ── 加载当前章节内容 ──
    current_chapter = chapter_service.get_chapter(book_id, chapter_index)

    # ── 章节列表（仅标题，供侧边栏使用） ──
    chapter_list = chapters  # get_chapters 已返回不含 content 的列表

    # ── 如果从查询参数进入，进度数据可能未加载，补加载 ──
    if progress is None:
        progress = reading_service.get_progress(book_id)

    return render_template(
        'reader.html',
        book=book.to_dict(),
        chapter_list=chapter_list,
        total_chapters=len(chapters),
        current_chapter=current_chapter,
        chapter_index=chapter_index,
        progress=progress,
    )

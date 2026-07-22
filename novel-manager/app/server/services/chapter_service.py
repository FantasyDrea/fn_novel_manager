# chapter_service.py — 章节管理与重新分章服务
import os
import logging

from flask import abort

from ..models import db
from ..models.book import Book, Data
from ..models.chapter import Chapter
from ..config import LIBRARY_DIR as LIBRARY_FOLDER

logger = logging.getLogger(__name__)


def _get_book_or_404(book_id: int) -> Book:
    """获取书籍，不存在则返回 404。"""
    book = Book.query.get(book_id)
    if book is None:
        abort(404, description=f'书籍不存在 (id={book_id})')
    return book


def get_chapters(book_id: int) -> list[dict]:
    """
    获取指定书籍的所有章节列表（不含正文内容）。

    Returns:
        [
            {
                'id': int, 'book_id': int, 'index_num': int,
                'title': str, 'word_count': int,
            },
            ...
        ]
    """
    book = _get_book_or_404(book_id)
    chapters = (
        Chapter.query
        .filter_by(book_id=book.id)
        .order_by(Chapter.index_num)
        .all()
    )
    return [ch.to_dict(include_content=False) for ch in chapters]


def get_chapter(book_id: int, chapter_index: int) -> dict:
    """
    获取指定书籍的单个章节（含正文内容）。

    Args:
        book_id: 书籍 ID
        chapter_index: 章节序号 (index_num, 从 1 开始)

    Returns:
        章节字典 (含 content 字段)

    Raises:
        404: 书籍不存在或章节不存在
    """
    book = _get_book_or_404(book_id)

    chapter = (
        Chapter.query
        .filter_by(book_id=book.id, index_num=chapter_index)
        .first()
    )
    if chapter is None:
        abort(404, description=f'章节不存在 (book_id={book_id}, index={chapter_index})')

    return chapter.to_dict(include_content=True)


def get_adjacent_chapters(book_id: int, chapter_index: int) -> dict:
    """
    获取指定章节的相邻章节索引（上一章 / 下一章）。

    Returns:
        {
            'book_id': int,
            'current': int,
            'prev_index': int | None,
            'next_index': int | None,
            'total_chapters': int,
        }
    """
    book = _get_book_or_404(book_id)
    total = Chapter.query.filter_by(book_id=book.id).count()

    result = {
        'book_id': book.id,
        'current': chapter_index,
        'prev_index': chapter_index - 1 if chapter_index > 1 else None,
        'next_index': chapter_index + 1 if chapter_index < total else None,
        'total_chapters': total,
    }
    return result


def re_split_book(book_id: int, custom_patterns: list[str] | None = None) -> dict:
    """
    重新对指定书籍的源文件执行章节拆分。支持 TXT 和 EPUB。

    优先使用 TXT，其次 EPUB。

    Args:
        book_id: 书籍 ID
        custom_patterns: 自定义正则表达式列表，为空则使用默认模式（仅 TXT 有效）

    Returns:
        {
            'book_id': int,
            'old_chapter_count': int,
            'new_chapter_count': int,
            'title': str,
        }

    Raises:
        404: 书籍不存在
        ValueError: 书籍没有可用的源文件
    """
    from .upload_service import _read_text_file, _split_text_into_chapters, _extract_epub_chapters

    book = _get_book_or_404(book_id)

    # 记录旧章节数
    old_count = Chapter.query.filter_by(book_id=book.id).count()

    # 删除旧章节
    Chapter.query.filter_by(book_id=book.id).delete()
    db.session.flush()

    # 优先尝试 TXT
    txt_data = Data.query.filter_by(book_id=book.id, format='TXT').first()
    if txt_data:
        library_path = os.path.join(LIBRARY_FOLDER, book.path)
        txt_path = os.path.join(library_path, txt_data.name)
        if not os.path.isfile(txt_path):
            raise ValueError(f'书籍对应的 TXT 文件不存在: {txt_path}')

        text_content = _read_text_file(txt_path)
        if not text_content.strip():
            raise ValueError('TXT 文件内容为空，无法拆分章节')

        new_chapters = _split_text_into_chapters(text_content, custom_patterns)

        total_word_count = 0
        for idx, ch in enumerate(new_chapters, start=1):
            chapter = Chapter(
                book_id=book.id,
                index_num=idx,
                title=ch['title'],
                content=ch['content'],
                word_count=ch['word_count'],
            )
            db.session.add(chapter)
            total_word_count += ch['word_count']

        book.word_count = total_word_count
        book.page_count = len(new_chapters)
        db.session.commit()

        logger.info(
            "TXT 重新分章完成: book_id=%d, 旧章节数=%d, 新章节数=%d",
            book.id, old_count, len(new_chapters),
        )
        return {
            'book_id': book.id,
            'old_chapter_count': old_count,
            'new_chapter_count': len(new_chapters),
            'title': book.title,
        }

    # 尝试 EPUB
    epub_data = Data.query.filter_by(book_id=book.id, format='EPUB').first()
    if epub_data:
        library_path = os.path.join(LIBRARY_FOLDER, book.path)
        epub_path = os.path.join(library_path, epub_data.name)
        if not os.path.isfile(epub_path):
            raise ValueError(f'书籍对应的 EPUB 文件不存在: {epub_path}')

        _extract_epub_chapters(book, epub_path)

        # 重新统计章节数
        new_count = Chapter.query.filter_by(book_id=book.id).count()
        new_word_count = db.session.query(
            db.func.coalesce(db.func.sum(Chapter.word_count), 0)
        ).filter_by(book_id=book.id).scalar()
        book.word_count = new_word_count
        book.page_count = new_count
        db.session.commit()

        logger.info(
            "EPUB 重新分章完成: book_id=%d, 旧章节数=%d, 新章节数=%d",
            book.id, old_count, new_count,
        )
        return {
            'book_id': book.id,
            'old_chapter_count': old_count,
            'new_chapter_count': new_count,
            'title': book.title,
        }

    raise ValueError(f'书籍 (id={book_id}) 没有可用的源文件，无法重新分章')

# services/export_service.py — 导出服务
"""提供 EPUB 和 TXT（ZIP 压缩包）格式的书籍导出功能。

需要 Flask 应用上下文（SQLAlchemy session 绑定）。
"""
import json
import logging
import os
import zipfile
from typing import Optional

from ebooklib import epub

from ..models.book import Book, Data
from ..models.chapter import Chapter
from ..utils.epub_builder import build_epub
from ..utils.text_utils import strip_html_tags, sanitize_chinese_filename

logger = logging.getLogger(__name__)


def export_to_epub(book_id: int, output_path: str) -> str:
    """将指定书籍导出为 EPUB 文件。

    从数据库读取书籍元数据和全部章节内容，通过 epub_builder 组装
    为标准 EPUB 文件，写入 output_path。

    Args:
        book_id: 数据库中的书籍 ID
        output_path: EPUB 输出文件的完整路径（含 .epub 扩展名）

    Returns:
        str: 实际写入的文件路径

    Raises:
        ValueError: 书籍不存在或没有章节
        RuntimeError: EPUB 写入失败
    """
    # ── 从数据库加载书籍 ──
    book = Book.query.get(book_id)
    if book is None:
        raise ValueError(f'书籍不存在: book_id={book_id}')

    # ── 按索引顺序加载章节 ──
    chapters = (
        Chapter.query
        .filter_by(book_id=book_id)
        .order_by(Chapter.index_num)
        .all()
    )
    if not chapters:
        raise ValueError(f'书籍没有章节，无法导出: book_id={book_id}')

    # ── 确定封面路径 ──
    cover_path: Optional[str] = None
    if book.has_cover and book.path:
        lib_dir = os.environ.get('LIBRARY_DIR', '')
        if lib_dir:
            book_dir = os.path.join(lib_dir, book.path)
        else:
            # 回退：使用 config 中的 LIBRARY_DIR
            from ..config import LIBRARY_DIR as LIB_FOLDER
            book_dir = os.path.join(LIB_FOLDER, book.path)

        # 先尝试新中文格式封面，回退到旧 cover.jpg
        title = sanitize_chinese_filename(book.title)
        author = sanitize_chinese_filename(book.author_sort) if book.author_sort and book.author_sort != 'Unknown' else ''
        if author:
            new_cover = os.path.join(book_dir, f'《{title}》{author}_封面.jpg')
        else:
            new_cover = os.path.join(book_dir, f'《{title}》_封面.jpg')
        old_cover = os.path.join(book_dir, 'cover.jpg')
        if os.path.isfile(new_cover):
            cover_path = new_cover
        elif os.path.isfile(old_cover):
            cover_path = old_cover

    # ── 构建 EPUB 对象 ──
    epub_book = build_epub(book, chapters, cover_path=cover_path)

    # ── 确保输出目录存在 ──
    output_dir = os.path.dirname(output_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    # ── 写入磁盘 ──
    try:
        epub.write_epub(output_path, epub_book)
    except Exception as exc:
        logger.exception('EPUB 写入失败: %s', output_path)
        raise RuntimeError(f'EPUB 写入失败: {exc}') from exc

    logger.info('EPUB 导出成功: book_id=%d → %s', book_id, output_path)
    return output_path


def export_to_txt(book_id: int, output_path: str) -> str:
    """将指定书籍导出为 ZIP 压缩包，内含 TXT + 封面 + 元数据 JSON。

    包结构：
        《书名》作者名.zip
        ├── 《书名》作者名.txt      # UTF-8-BOM 编码
        ├── 封面.jpg               # 如果有封面
        └── metadata.json          # 完整元数据

    Args:
        book_id: 数据库中的书籍 ID
        output_path: ZIP 输出文件的完整路径（含 .zip 扩展名）

    Returns:
        str: 实际写入的文件路径

    Raises:
        ValueError: 书籍不存在
    """
    book = Book.query.get(book_id)
    if book is None:
        raise ValueError(f'书籍不存在: book_id={book_id}')

    chapters = (
        Chapter.query
        .filter_by(book_id=book_id)
        .order_by(Chapter.index_num)
        .all()
    )

    # ── 生成 TXT 文本 ──
    lines: list[str] = []
    lines.append(book.title or 'Untitled')
    lines.append('=' * 60)
    lines.append('')
    for chapter in chapters:
        title = chapter.title or f'第{chapter.index_num}章'
        content = strip_html_tags(chapter.content or '')
        lines.append(title)
        lines.append('-' * 40)
        lines.append('')
        if content:
            lines.append(content)
        lines.append('')
        lines.append('')

    full_text = '\n'.join(lines)

    # ── 生成 metadata.json ──
    metadata = book.to_dict()
    # 移除不必要的大字段
    metadata.pop('cover_url', None)
    meta_json = json.dumps(metadata, ensure_ascii=False, indent=2)

    # ── 确定封面路径 ──
    cover_path: Optional[str] = None
    if book.has_cover and book.path:
        lib_dir = os.environ.get('LIBRARY_DIR', '')
        book_dir = os.path.join(lib_dir, book.path)
        # 先尝试新格式中文封面
        title = sanitize_chinese_filename(book.title)
        author = sanitize_chinese_filename(book.author_sort) if book.author_sort and book.author_sort != 'Unknown' else ''
        if author:
            new_cover = os.path.join(book_dir, f'《{title}》{author}_封面.jpg')
        else:
            new_cover = os.path.join(book_dir, f'《{title}》_封面.jpg')
        old_cover = os.path.join(book_dir, 'cover.jpg')
        if os.path.isfile(new_cover):
            cover_path = new_cover
        elif os.path.isfile(old_cover):
            cover_path = old_cover

    # ── 构建 ZIP 文件名前缀 ──
    author = book.author_sort or 'Unknown'
    if author != 'Unknown':
        author = sanitize_chinese_filename(author)
        zip_prefix = f'《{sanitize_chinese_filename(book.title)}》{author}'
    else:
        zip_prefix = f'《{sanitize_chinese_filename(book.title)}》'

    # ── 确保输出目录存在 ──
    output_dir = os.path.dirname(output_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    # ── 写入 ZIP ──
    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f'{zip_prefix}.txt', full_text.encode('utf-8-sig'))
        zf.writestr('metadata.json', meta_json.encode('utf-8'))
        if cover_path and os.path.isfile(cover_path):
            zf.write(cover_path, '封面.jpg')

    logger.info('TXT(ZIP) 导出成功: book_id=%d → %s', book_id, output_path)
    return output_path


def convert_to_format(book_id: int, target_format: str, output_path: str) -> str:
    """将书籍内容转换为指定格式（EPUB 或 TXT/ZIP）。

    无论书籍原始格式是什么，只要数据库中有章节内容即可转换。

    Args:
        book_id: 书籍 ID
        target_format: 'EPUB' 或 'TXT'
        output_path: 输出文件路径

    Returns:
        输出文件路径

    Raises:
        ValueError: 格式不支持或书籍无章节
    """
    target_format = target_format.upper()
    if target_format == 'EPUB':
        return export_to_epub(book_id, output_path)
    elif target_format == 'TXT':
        return export_to_txt(book_id, output_path)
    else:
        raise ValueError(f'不支持的导出格式: {target_format}')

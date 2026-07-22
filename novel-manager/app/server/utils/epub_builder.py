# utils/epub_builder.py — EPUB 构建器
"""基于 ebooklib 的 EPUB 构建工具。

将 Book 模型 + Chapter 列表组装为符合 EPUB3 标准的电子书。
同时生成 NCX 和 Nav 导航文档以兼容新旧阅读器。
"""
import logging
import os
from typing import List, Optional, Sequence

from ebooklib import epub

logger = logging.getLogger(__name__)

# ─── 常量 ───

# CSS 样式：确保中文排版美观
_DEFAULT_CSS = """
body {
    font-family: serif;
    line-height: 1.8;
    margin: 1.5em;
    text-align: justify;
}
h1, h2, h3 {
    text-align: center;
    margin: 1.2em 0;
}
p {
    text-indent: 2em;
    margin: 0.5em 0;
}
img {
    max-width: 100%;
    height: auto;
    display: block;
    margin: 1em auto;
}
"""


def build_epub(
    book_model,
    chapters_list: Sequence,
    cover_path: Optional[str] = None
) -> epub.EpubBook:
    """根据书籍模型和章节列表构建 EPUB 书籍对象。

    Args:
        book_model: SQLAlchemy Book 模型实例，需包含 uuid、title、language、
                    authors 等属性
        chapters_list: Chapter 模型实例列表（按 index_num 排序），
                       content 字段应为 HTML 格式
        cover_path: 封面图片的本地文件路径，可选

    Returns:
        epub.EpubBook: 已组装完整的 EPUB 书籍对象

    Raises:
        ValueError: chapters_list 为空时抛出
        FileNotFoundError: cover_path 指定的文件不存在时抛出
    """
    if not chapters_list:
        raise ValueError('章节列表不能为空，无法构建 EPUB')

    # ── 创建 EPUB 书籍对象 ──
    book = epub.EpubBook()

    # ── 元数据 ──
    book.set_identifier(book_model.uuid or '')
    book.set_title(book_model.title or 'Untitled')
    book.set_language(book_model.language or 'zh-CN')

    # 作者信息
    authors = getattr(book_model, 'authors', None) or []
    # authors 是 Author 对象列表，每个有 .name 属性；
    # 如果未加载关系，则回退到 author_sort
    if authors:
        for author in authors:
            book.add_author(author.name)
    elif getattr(book_model, 'author_sort', None):
        book.add_author(book_model.author_sort)

    # 描述信息
    if getattr(book_model, 'description', None):
        book.add_metadata('DC', 'description', book_model.description)

    # 出版日期
    if getattr(book_model, 'pubdate', None):
        book.add_metadata('DC', 'date', book_model.pubdate)

    # ── 添加默认 CSS 样式表 ──
    nav_css = epub.EpubItem(
        uid='style_default',
        file_name='style/default.css',
        media_type='text/css',
        content=_DEFAULT_CSS.encode('utf-8')
    )
    book.add_item(nav_css)

    # ── 处理封面 ──
    cover_image_item = None
    if cover_path:
        if not os.path.isfile(cover_path):
            raise FileNotFoundError(f'封面文件不存在: {cover_path}')
        # 根据扩展名推断 MIME 类型
        ext = os.path.splitext(cover_path)[1].lower()
        mime_map = {
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.png': 'image/png',
            '.gif': 'image/gif',
            '.webp': 'image/webp',
        }
        media_type = mime_map.get(ext, 'image/jpeg')
        with open(cover_path, 'rb') as fh:
            cover_content = fh.read()
        cover_image_item = epub.EpubImage()
        cover_image_item.file_name = f'images/cover{ext}'
        cover_image_item.media_type = media_type
        cover_image_item.content = cover_content
        book.add_item(cover_image_item)

    # ── 构建章节 EpubHtml 对象 ──
    spine_items: List[epub.EpubHtml] = []
    toc_entries: List[epub.Link] = []

    for idx, chapter in enumerate(chapters_list):
        ch_index = getattr(chapter, 'index_num', idx + 1)
        ch_title = getattr(chapter, 'title', '') or f'第{ch_index}章'
        ch_content = getattr(chapter, 'content', '') or ''

        # 确保内容为完整的 HTML 片段（包装基本结构便于阅读器解析）
        if ch_content.strip():
            html_body = ch_content
        else:
            html_body = f'<p>{ch_title}</p>'

        # 文件名：ch_0001.xhtml 等
        file_name = f'ch_{ch_index:04d}.xhtml'

        epub_chapter = epub.EpubHtml(
            title=ch_title,
            file_name=file_name,
            lang=book_model.language or 'zh-CN'
        )
        epub_chapter.content = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{book_model.language or 'zh-CN'}">
<head>
    <title>{ch_title}</title>
    <link rel="stylesheet" type="text/css" href="style/default.css" />
</head>
<body>
{html_body}
</body>
</html>""".encode('utf-8')

        # 添加 CSS 依赖
        epub_chapter.add_item(nav_css)

        book.add_item(epub_chapter)
        spine_items.append(epub_chapter)

        # 构建 TOC 条目
        toc_entries.append(
            epub.Link(file_name, ch_title, f'ch_{ch_index}')
        )

    # ── 构建封面页（XHTML 包装的封面） ──
    if cover_image_item:
        cover_html = epub.EpubHtml(
            title='Cover',
            file_name='cover.xhtml',
            lang=book_model.language or 'zh-CN'
        )
        cover_html.content = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{book_model.language or 'zh-CN'}">
<head>
    <title>Cover</title>
</head>
<body>
    <div style="text-align:center;padding:0;margin:0;">
        <img src="{cover_image_item.file_name}" alt="Cover" style="max-width:100%;height:auto;" />
    </div>
</body>
</html>""".encode('utf-8')
        book.add_item(cover_html)
        # 封面页放在最前面
        spine_items.insert(0, cover_html)

    # ── 构建 EPUB3 Nav 导航文档（手动构建，避免 ebooklib 延迟生成时的空内容错误） ──
    book.add_item(epub.EpubNcx())
    nav_content = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{book_model.language or 'zh-CN'}">
<head><title>目录</title></head>
<body>
<nav epub:type="toc" id="toc"><h1>目录</h1><ol>
{''.join(f'<li><a href="{e.href}">{e.title}</a></li>' for e in toc_entries)}
</ol></nav>
</body>
</html>"""
    nav_item = epub.EpubHtml(
        title='Navigation',
        file_name='nav.xhtml',
        lang=book_model.language or 'zh-CN'
    )
    nav_item.content = nav_content.encode('utf-8')
    nav_item.add_item(nav_css)
    # 标记为 nav 属性，使 ebooklib 识别为导航文档
    nav_item.properties.append('nav')
    book.add_item(nav_item)

    # ── 组装 spine 和 toc ──
    spine_order = [nav_item] + spine_items
    book.spine = spine_order
    book.toc = toc_entries

    return book

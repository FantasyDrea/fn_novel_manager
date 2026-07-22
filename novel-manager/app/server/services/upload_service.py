# upload_service.py — 文件上传与格式处理服务
import os
import re
import shutil
import logging

import magic
import chardet
from ..models import db
from ..models.book import Book, Author, Tag, Data
from ..models.chapter import Chapter
from ..config import LIBRARY_DIR as LIBRARY_FOLDER
from ..utils.text_utils import count_words, sanitize_chinese_filename
from ..utils.ad_filter import filter_chapter_content

logger = logging.getLogger(__name__)

# ─── 章节拆分正则模式 ─────────────────────────────────────────────

CHAPTER_PATTERNS = [
    # 模式 1: 第X章 / 第X节 / 第X卷 / 第X部 / 第X篇 / 第X集 / 第X回 / 第X折 / 第X幕 (含中文数字)
    re.compile(
        r'^[ \t]*(?:第\s*[一二三四五六七八九十百千万零\d]+\s*[章节卷部篇集回折幕]|'
        r'第\s*[一二三四五六七八九十百千万零\d]+)\s*[：:]*\s*(.*?)$'
    ),
    # 模式 2: Chapter X / Ch.X / CHAPTER X
    re.compile(r'^[ \t]*Chapter\s+\d+[\.\s:：]?\s*(.*)$', re.IGNORECASE),
    # 模式 3: 序章 / 楔子 / 尾声 / 后记 / 番外 / 附录 / 前言 / 引言 / 终章
    re.compile(
        r'^[ \t]*(序章|楔子|引子|尾声|后记|番外|附录|前言|引言|终章|外传|'
        r'卷首语|后序|跋)\s*[：:#]*\s*(.*)$'
    ),
    # 模式 4: 括号/方括号包裹的章节（【第一章】/（一）/ <第一章>）
    re.compile(
        r'^[ \t]*[【\[\(<（]\s*(?:第\s*[一二三四五六七八九十百千万零\d]+\s*[章节卷部篇集回折幕])\s*[】\]\)>）]\s*[：:]*\s*(.*?)$'
    ),
    # 模式 5: Markdown 标题（# / ## / ###）
    re.compile(r'^[ \t]*#{1,3}\s*[^\s].*$'),
    # 模式 6: 卷X / 部X 独立行
    re.compile(r'^[ \t]*(?:第)?[卷部篇]\s*[一二三四五六七八九十百千万零\d]+\s*[：:]*\s*(.*?)$'),
    # 模式 7: 纯数字编号（1. / 1、/ 1) 开头） — 最低优先级，放在最后防止误匹配
    re.compile(r'^[ \t]*\d+[\.\、)\s]+\s*(.+)$'),
]


def _detect_encoding(file_path: str, sample_size: int = 1024 * 100) -> str:
    """使用 chardet 检测文本文件编码，返回适合 open() 的编码名称。"""
    with open(file_path, 'rb') as f:
        raw = f.read(sample_size)
    result = chardet.detect(raw)
    encoding = result.get('encoding', 'utf-8')
    # 将 chardet 返回的名称统一为 Python 可识别的名称
    encoding_map = {
        'GB2312': 'gbk',
        'GBK': 'gbk',
        'GB18030': 'gb18030',
    }
    return encoding_map.get(encoding.upper() if encoding else '', encoding or 'utf-8')


def _read_text_file(file_path: str) -> str:
    """检测编码并读取文本文件全部内容。"""
    encoding = _detect_encoding(file_path)
    logger.info("检测到文件编码: %s, 文件: %s", encoding, file_path)
    try:
        with open(file_path, 'r', encoding=encoding, errors='replace') as f:
            return f.read()
    except UnicodeDecodeError:
        # 回退到 UTF-8
        logger.warning("编码 %s 读取失败，回退到 utf-8", encoding)
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()


def _generate_chapter_title(index: int, raw_title: str | None) -> str:
    """根据拆分结果生成章节标题，确保标题不为空。"""
    if raw_title and raw_title.strip():
        title = raw_title.strip()
        # 如果标题包含多行，只取第一行
        title = title.split('\n')[0].strip()
        # 限制标题长度
        if len(title) > 200:
            title = title[:200]
        return title
    return f'第{index}章'


def _split_text_into_chapters(text: str, custom_patterns: list[str] | None = None) -> list[dict]:
    """
    将文本按章节标题拆分为章节列表。

    返回格式: [{'title': str, 'content': str, 'word_count': int}, ...]

    如果整篇文本没有匹配到任何章节标题，则作为单章返回。
    """
    # 构建匹配模式列表
    if custom_patterns:
        try:
            patterns = [re.compile(p) for p in custom_patterns]
        except re.error as e:
            logger.warning("自定义正则无效，回退到默认模式: %s", e)
            patterns = list(CHAPTER_PATTERNS)
    else:
        patterns = list(CHAPTER_PATTERNS)

    lines = text.split('\n')
    chapters: list[dict] = []
    current_title: str | None = None
    current_lines: list[str] = []
    found_first_header = False

    for line in lines:
        matched = False
        for pattern in patterns:
            m = pattern.match(line)
            if m:
                # 保存前一个章节（仅当已遇到第一个章节标题后才保存）
                if current_title is not None and current_lines:
                    body = '\n'.join(current_lines).strip()
                    if body:
                        chapters.append({
                            'title': _generate_chapter_title(
                                len(chapters) + 1, current_title
                            ),
                            'content': body,
                            'word_count': count_words(body),
                        })
                elif not found_first_header and current_lines:
                    # 丢弃第一个章节标题之前积累的文本（书名/导语等）
                    logger.debug("丢弃前导文本 (%d 行)", len(current_lines))

                current_title = None
                current_lines = []

                # 提取章节标题 — 使用完整匹配行，保留章节号前缀
                current_title = m.group(0).strip()
                # 对特殊字符模式（模式 5 Markdown），去掉 # 前缀
                if current_title.startswith('#'):
                    current_title = re.sub(r'^[ \t]*#{1,3}\s*', '', current_title).strip()
                # 对纯数字模式（模式 7），去掉前缀空格
                found_first_header = True
                matched = True
                break

        if not matched:
            current_lines.append(line)

    # 保存最后一章
    if current_title is not None or current_lines:
        body = '\n'.join(current_lines).strip()
        if body:
            chapters.append({
                'title': _generate_chapter_title(
                    len(chapters) + 1, current_title
                ),
                'content': body,
                'word_count': count_words(body),
            })

    # 如果完全没有章节结构，整篇作为单章
    if not chapters:
        clean_text = text.strip()
        if clean_text:
            chapters.append({
                'title': '正文',
                'content': clean_text,
                'word_count': count_words(clean_text),
            })

    return chapters


def _normalize_filename(filename: str) -> str:
    """清理文件名，移除不安全字符。"""
    # 保留文件名中的中文、字母、数字、点、空格、连字符、下划线
    name, ext = os.path.splitext(filename)
    name = re.sub(r'[^\w\u4e00-\u9fff\-\.\(\)（）\s]', '_', name)
    name = re.sub(r'_+', '_', name).strip()
    if not name:
        name = 'untitled'
    return name + ext.lower()


def _build_stored_filename(book: Book, format_type: str) -> str:
    """构建存储用的中文文件名：《书名》作者名.格式"""
    title = sanitize_chinese_filename(book.title)
    author = book.author_sort or 'Unknown'
    if author != 'Unknown':
        author = sanitize_chinese_filename(author)
        return f'《{title}》{author}.{format_type.lower()}'
    return f'《{title}》.{format_type.lower()}'


def _build_library_path(book: Book) -> str:
    """根据书籍元数据构建库内文件存储路径。"""
    author_dir = book.author_sort or 'Unknown'
    # 清理目录名中的非法字符
    author_dir = re.sub(r'[\\/:*?"<>|]', '_', author_dir)
    title_dir = re.sub(r'[\\/:*?"<>|]', '_', book.title)
    folder_name = f'{title_dir} ({book.id})'
    return os.path.join(LIBRARY_FOLDER, author_dir, folder_name)


def _extract_epub_metadata(file_path: str) -> dict:
    """
    从 EPUB 文件中提取元数据。

    返回: {
        'title': str, 'authors': list[str], 'description': str,
        'isbn': str, 'publisher': str, 'language': str,
        'pubdate': str, 'cover_data': bytes | None,
    }
    """
    from ebooklib import epub

    meta: dict = {
        'title': 'Unknown',
        'authors': [],
        'description': '',
        'isbn': '',
        'publisher': '',
        'language': 'zh-CN',
        'pubdate': '',
        'cover_data': None,
    }

    try:
        book = epub.read_epub(file_path)
    except Exception as e:
        logger.warning("读取 EPUB 文件失败: %s，使用默认元数据", e)
        return meta

    # 读取 OPF 元数据（ebooklib 直接提供了便捷属性）
    dc_items = book.get_metadata('DC', 'title')
    if dc_items:
        meta['title'] = str(dc_items[0][0])

    creator_items = book.get_metadata('DC', 'creator')
    meta['authors'] = [str(c[0]) for c in creator_items]

    desc_items = book.get_metadata('DC', 'description')
    if desc_items:
        meta['description'] = str(desc_items[0][0])

    ident_items = book.get_metadata('DC', 'identifier')
    for ident, attrib in ident_items:
        # 通常 ISBN 的 identifier 以 'urn:isbn:' 开头
        ident_str = str(ident)
        if 'isbn' in ident_str.lower():
            meta['isbn'] = re.sub(r'^urn:isbn:', '', ident_str, flags=re.IGNORECASE).strip()
            break

    pub_items = book.get_metadata('DC', 'publisher')
    if pub_items:
        meta['publisher'] = str(pub_items[0][0])

    lang_items = book.get_metadata('DC', 'language')
    if lang_items:
        meta['language'] = str(lang_items[0][0])

    date_items = book.get_metadata('DC', 'date')
    if date_items:
        meta['pubdate'] = str(date_items[0][0])

    # 提取封面图片
    meta['cover_data'] = _extract_epub_cover(book)

    return meta


def _extract_epub_cover(epub_book) -> bytes | None:
    """从 EPUB 对象中提取封面图片的二进制数据。"""
    try:
        from ebooklib import epub, ITEM_IMAGE

        # 方式一：通过 guide 中的 cover 引用定位
        for guide_item in epub_book.get_metadata('OPF', 'guide'):
            # guide_item 格式: (content, attributes_dict)
            pass

        # 方式二：遍历 items 寻找封面图片（优先 cover 开头的 id）
        images = list(epub_book.get_items_of_type(ITEM_IMAGE))
        if not images:
            return None

        # 优先选择 id 包含 'cover' 的图片
        cover_item = None
        for img in images:
            img_id = (img.get_id() or '').lower()
            img_name = (img.get_name() or '').lower()
            if 'cover' in img_id or 'cover' in img_name:
                cover_item = img
                break

        # 回退到第一张图片
        if cover_item is None and images:
            cover_item = images[0]

        if cover_item is not None:
            return cover_item.get_content()

    except Exception as e:
        logger.warning("提取 EPUB 封面失败: %s", e)

    return None


def _extract_epub_chapters(book: Book, file_path: str) -> None:
    """
    从 EPUB 文件中提取章节内容，创建 Chapter 记录并更新书籍字数统计。

    使用 ebooklib 读取 EPUB 中的 XHTML 文档，通过 BeautifulSoup 解析
    每个文档的标题（h1-h3）作为章节标题，正文作为章节内容。
    自动跳过目录/导航页面（nav/toc）。

    Args:
        book: 已创建的 Book 对象（需已完成 flush，拥有 id）
        file_path: EPUB 文件路径
    """
    from ebooklib import epub, ITEM_DOCUMENT
    from bs4 import BeautifulSoup

    epub_book = epub.read_epub(file_path)
    documents = list(epub_book.get_items_of_type(ITEM_DOCUMENT))

    if not documents:
        logger.info("EPUB 中未找到 XHTML 文档，跳过章节提取")
        return

    # 导航页面关键词，用于跳过目录页
    skip_keywords = {'nav', 'toc', 'table of contents', 'navigation', 'guide', '目录', '索引'}
    # 额外跳过引言/简介等前导页面关键词
    intro_keywords = {'简介', '内容简介', '作品简介', 'synopsis', 'introduction',
                      '封面', '封面页', '版权', '版权信息', 'copyright',
                      '扉页', '序言', '前言', '导读', '推荐语'}

    index = 0
    total_word_count = 0
    chapters_added = 0
    book_description = (book.description or '').strip()
    found_real_content = False  # 用于跳过简介页

    for doc_item in documents:
        # 读取 XHTML 内容
        try:
            html_content = doc_item.get_content().decode('utf-8', errors='replace')
        except Exception as e:
            logger.debug("跳过无法解码的文档: %s, 错误: %s", doc_item.get_name(), e)
            continue

        soup = BeautifulSoup(html_content, 'html.parser')

        # 检查是否为导航/目录页（通过文件名或标题内容判断）
        item_name = (doc_item.get_name() or '').lower()
        item_id = (doc_item.get_id() or '').lower()
        if any(kw in item_name for kw in skip_keywords):
            logger.debug("跳过导航页: %s", item_name)
            continue
        if any(kw in item_id for kw in skip_keywords):
            logger.debug("跳过导航页 (by id): %s", item_id)
            continue

        # 提取章节标题：优先取 h1，其次 h2、h3
        chapter_title = None
        for tag_name in ('h1', 'h2', 'h3'):
            heading = soup.find(tag_name)
            if heading and heading.get_text(strip=True):
                chapter_title = heading.get_text(strip=True)
                # 再次检查标题内容是否为导航关键词
                if any(kw in chapter_title.lower() for kw in skip_keywords):
                    chapter_title = None
                    break
                break

        # 如果没有提取到标题，使用文档文件名（去除扩展名）
        if not chapter_title:
            file_name = item_name or item_id or 'untitled'
            # 去除路径和扩展名
            chapter_title = os.path.splitext(os.path.basename(file_name))[0]
            if not chapter_title:
                chapter_title = f'第{index + 1}章'

        # 提取正文：获取 body 内的文本
        body = soup.find('body')
        if body:
            # 移除 script、style 标签
            for tag in body.find_all(['script', 'style', 'nav']):
                tag.decompose()
            chapter_content = body.get_text(separator='\n', strip=True)
        else:
            chapter_content = soup.get_text(separator='\n', strip=True)

        # ── 剥离正文开头重复的章节标题 ──
        if chapter_title and chapter_content:
            # 尝试多种形式匹配：纯文本、带标点、带空格
            patterns = [
                chapter_title,
                chapter_title.lstrip('第零一二三四五六七八九十百千1234567890章卷部篇集回折幕'),
                chapter_title.replace(' ', ''),
            ]
            for pat in set(patterns):
                if not pat:
                    continue
                if chapter_content.startswith(pat):
                    chapter_content = chapter_content[len(pat):].strip()
                    break
                # 也尝试按第一行匹配（标题后面可能跟了换行）
                first_line = chapter_content.split('\n')[0].strip()
                if first_line == pat or first_line.startswith(pat):
                    chapter_content = chapter_content[len(first_line):].strip()

        # 跳过内容过短的空页面（可能是封面页、版权页等）
        if len(chapter_content) < 50:
            logger.debug("跳过内容过短的页面: %s (%d 字符)", chapter_title, len(chapter_content))
            continue

        # ── 跳过简介/引言页 ──
        # 规则1：标题命中简介关键词
        if chapter_title and any(kw in chapter_title for kw in intro_keywords):
            logger.debug("跳过简介/引言页 (标题): %s", chapter_title)
            continue
        # 规则2：内容是书籍描述文本（匹配前 60 字符）
        if book_description and chapter_title and len(book_description) > 20:
            desc_start = book_description[:60]
            if desc_start in chapter_content[:200]:
                logger.debug("跳过简介页 (内容匹配描述): %s", chapter_title)
                continue
        # 规则3：第一个非导航页，标题不在章节关键词范畴且无典型章节特征，跳过
        if not found_real_content and chapter_title:
            title_lower = chapter_title.lower()
            has_chapter_marker = any(
                kw in title_lower for kw in
                ('第', '章', '节', '卷', '部', '篇', '回', 'chapter', 'part',
                 '开', '启', '出', '遇', '来', '到', '降', '临', '始')
            )
            if not has_chapter_marker:
                # 可能是简介、前言等
                logger.debug("跳过非章节首页: %s", chapter_title)
                continue
        found_real_content = True

        # 限制标题长度
        if len(chapter_title) > 200:
            chapter_title = chapter_title[:200]

        # ── 广告过滤 ──
        chapter_content = filter_chapter_content(chapter_content)

        word_count = count_words(chapter_content)

        index += 1
        chapter = Chapter(
            book_id=book.id,
            index_num=index,
            title=chapter_title,
            content=chapter_content,
            word_count=word_count,
        )
        db.session.add(chapter)
        total_word_count += word_count
        chapters_added += 1

    # 更新书籍字数与页数统计
    if chapters_added > 0:
        book.word_count = total_word_count
        book.page_count = chapters_added
        logger.info(
            "EPUB 章节提取完成: book_id=%d, 章节数=%d, 总字数=%d",
            book.id, chapters_added, total_word_count,
        )


def _find_or_create_author(name: str) -> Author:
    """按名称查找已有的作者，不存在则创建。"""
    author = Author.query.filter_by(name=name).first()
    if author is None:
        author = Author(name=name, sort=name)
        db.session.add(author)
    return author


def _find_or_create_tag(name: str) -> Tag:
    """按名称查找已有的标签，不存在则创建。"""
    tag = Tag.query.filter_by(name=name).first()
    if tag is None:
        tag = Tag(name=name)
        db.session.add(tag)
    return tag


# ─── 为已有书籍添加正文内容 ─────────────────────────────────────────────

def add_content_to_book(book_id: int, file_path: str, ext: str,
                        chapter_regex: str | None = None,
                        chapter_regex_group: int = 0) -> dict:
    """为已有书籍上传正文内容，解析章节并入库。

    支持 TXT 和 EPUB 格式，与 process_upload 类似但不创建新 Book。

    Args:
        book_id: 目标书籍 ID
        file_path: 上传文件的临时路径
        ext: 文件扩展名（含点，如 '.txt' '.epub'）
        chapter_regex: 自定义章节拆分正则
        chapter_regex_group: 正则捕获组索引

    Returns:
        {'book_id': int, 'chapter_count': int}

    Raises:
        ValueError: 书籍不存在、格式不支持或文件为空
    """
    from flask import abort

    book = Book.query.get(book_id)
    if book is None:
        abort(404, description=f'书籍不存在 (id={book_id})')

    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"上传文件不存在: {file_path}")

    ext = ext.lower()
    if ext not in ('.txt', '.epub'):
        raise ValueError(f"不支持的格式: {ext}")

    try:
        # 构建库路径（如果还没有）
        if not book.path:
            from ..config import LIBRARY_DIR as LIB_FOLDER
            author_dir = book.author_sort or 'Unknown'
            author_dir = re.sub(r'[\\/:*?"<>|]', '_', author_dir)
            title_dir = re.sub(r'[\\/:*?"<>|]', '_', book.title)
            folder_name = f'{title_dir} ({book.id})'
            library_path = os.path.join(LIB_FOLDER, author_dir, folder_name)
            os.makedirs(library_path, exist_ok=True)
            book.path = os.path.relpath(library_path, LIB_FOLDER)
        else:
            library_path = os.path.join(LIBRARY_FOLDER, book.path)

        if not os.path.isdir(library_path):
            os.makedirs(library_path, exist_ok=True)

        format_type = 'EPUB' if ext == '.epub' else 'TXT'
        # 用中文名存储文件
        stored_name = _build_stored_filename(book, format_type)
        dest_path = os.path.join(library_path, stored_name)
        shutil.copy2(file_path, dest_path)

        # 删除旧章节
        from ..models.chapter import Chapter
        Chapter.query.filter_by(book_id=book.id).delete()
        db.session.flush()

        file_size = os.path.getsize(file_path)

        # 处理章节内容
        if ext == '.txt':
            text_content = _read_text_file(file_path)
            if not text_content.strip():
                raise ValueError("文件内容为空")

            custom_patterns = None
            if chapter_regex:
                try:
                    custom_patterns = [chapter_regex]
                    re.compile(chapter_regex)
                except re.error:
                    logger.warning("自定义正则无效，回退默认: %s", chapter_regex)

            chapters = _split_text_into_chapters(text_content, custom_patterns)
            # ── 广告过滤 ──
            for ch in chapters:
                ch['content'] = filter_chapter_content(ch['content'])
                ch['word_count'] = count_words(ch['content'])

            total_word_count = 0
            for idx, ch in enumerate(chapters, start=1):
                chapter = Chapter(
                    book_id=book.id,
                    index_num=idx,
                    title=ch['title'],
                    content=ch['content'],
                    word_count=ch['word_count'],
                )
                db.session.add(chapter)
                total_word_count += ch['word_count']

            chapter_count = len(chapters)

        else:  # epub
            from ebooklib import epub as epub_lib
            from bs4 import BeautifulSoup

            epub_book = epub_lib.read_epub(file_path)
            documents = list(epub_book.get_items_of_type(9))  # ITEM_DOCUMENT
            skip_keywords = {'nav', 'toc', 'table of contents', 'navigation', 'guide', '目录', '索引'}
            intro_keywords = {'简介', '内容简介', '作品简介', 'synopsis', 'introduction',
                              '封面', '封面页', '版权', '版权信息', 'copyright',
                              '扉页', '序言', '前言', '导读', '推荐语'}

            total_word_count = 0
            index = 0
            chapters_added = 0
            book_description = (book.description or '').strip()
            found_real_content = False

            for doc_item in documents:
                try:
                    html_content = doc_item.get_content().decode('utf-8', errors='replace')
                except Exception:
                    continue

                soup = BeautifulSoup(html_content, 'html.parser')
                item_name = (doc_item.get_name() or '').lower()
                item_id = (doc_item.get_id() or '').lower()
                if any(kw in item_name for kw in skip_keywords) or any(kw in item_id for kw in skip_keywords):
                    continue

                chapter_title = None
                for tag_name in ('h1', 'h2', 'h3'):
                    heading = soup.find(tag_name)
                    if heading and heading.get_text(strip=True):
                        chapter_title = heading.get_text(strip=True)
                        if any(kw in chapter_title.lower() for kw in skip_keywords):
                            chapter_title = None
                            break
                        break

                if not chapter_title:
                    file_name = item_name or item_id or 'untitled'
                    chapter_title = os.path.splitext(os.path.basename(file_name))[0] or f'第{index + 1}章'

                body = soup.find('body')
                if body:
                    for tag in body.find_all(['script', 'style', 'nav']):
                        tag.decompose()
                    chapter_content = body.get_text(separator='\n', strip=True)
                else:
                    chapter_content = soup.get_text(separator='\n', strip=True)

                if len(chapter_content) < 50:
                    continue

                # ── 剥离正文开头重复的章节标题 ──
                if chapter_title and chapter_content:
                    patterns = [chapter_title, chapter_title.lstrip('第零一二三四五六七八九十百千1234567890章卷部篇集回折幕'), chapter_title.replace(' ', '')]
                    for pat in set(patterns):
                        if not pat:
                            continue
                        if chapter_content.startswith(pat):
                            chapter_content = chapter_content[len(pat):].strip()
                            break
                        first_line = chapter_content.split('\n')[0].strip()
                        if first_line == pat or first_line.startswith(pat):
                            chapter_content = chapter_content[len(first_line):].strip()

                # ── 跳过简介/引言页 ──
                if chapter_title and any(kw in chapter_title for kw in intro_keywords):
                    continue
                if book_description and chapter_title and len(book_description) > 20:
                    if book_description[:60] in chapter_content[:200]:
                        continue
                if not found_real_content and chapter_title:
                    title_lower = chapter_title.lower()
                    has_marker = any(kw in title_lower for kw in
                        ('第', '章', '节', '卷', '部', '篇', '回', 'chapter', 'part',
                         '开', '启', '出', '遇', '来', '到', '降', '临', '始'))
                    if not has_marker:
                        continue
                found_real_content = True

                if len(chapter_title) > 200:
                    chapter_title = chapter_title[:200]

                # ── 广告过滤 ──
                chapter_content = filter_chapter_content(chapter_content)

                word_count = count_words(chapter_content)
                index += 1
                chapter = Chapter(
                    book_id=book.id,
                    index_num=index,
                    title=chapter_title,
                    content=chapter_content,
                    word_count=word_count,
                )
                db.session.add(chapter)
                total_word_count += word_count
                chapters_added += 1

            chapter_count = chapters_added

        # 更新或创建 Data 记录
        existing_data = Data.query.filter_by(book_id=book.id, format=format_type).first()
        if existing_data:
            existing_data.name = stored_name
            existing_data.uncompressed_size = file_size
            existing_data.metadata_version = book.metadata_version
        else:
            data_entry = Data(
                book_id=book.id,
                format=format_type,
                name=stored_name,
                uncompressed_size=file_size,
                metadata_version=book.metadata_version,
            )
            db.session.add(data_entry)

        # 更新书籍统计
        book.word_count = total_word_count
        book.page_count = chapter_count
        book.source_format = format_type

        db.session.commit()
        logger.info("书籍内容上传完成: book_id=%d, 章节数=%d, 总字数=%d",
                    book.id, chapter_count, total_word_count)
        return {'book_id': book.id, 'chapter_count': chapter_count}

    except Exception:
        db.session.rollback()
        raise

def process_upload(file_path: str, original_filename: str, chapter_regex: str | None = None, chapter_regex_group: int = 0) -> int:
    """
    处理上传的文件，根据 MIME 类型分发到对应的处理器。

    Args:
        file_path: 上传文件的临时路径
        original_filename: 用户上传时的原始文件名

    Returns:
        新创建或已存在的 Book 的 id

    Raises:
        ValueError: 文件类型不支持时抛出
        RuntimeError: 处理过程中发生不可恢复的错误
    """
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"上传文件不存在: {file_path}")

    # 使用 python-magic 检测 MIME 类型
    mime_type = magic.from_file(file_path, mime=True)
    logger.info("文件 MIME 类型: %s, 原始文件名: %s", mime_type, original_filename)

    # 扩展名校验
    ext = os.path.splitext(original_filename)[1].lower()

    # ── MIME + 扩展名双重验证 ──
    if mime_type == 'text/plain' or ext == '.txt':
        if ext != '.txt' and mime_type != 'text/plain':
            raise ValueError(f"文件扩展名 ({ext}) 与内容类型 ({mime_type}) 不一致，拒绝处理")
        return _process_txt(file_path, original_filename, chapter_regex, chapter_regex_group)
    elif mime_type == 'application/epub+zip' or ext == '.epub':
        if ext != '.epub' and mime_type != 'application/epub+zip':
            raise ValueError(f"文件扩展名 ({ext}) 与内容类型 ({mime_type}) 不一致，拒绝处理")
        return _process_epub(file_path, original_filename)
    else:
        raise ValueError(f"不支持的文件类型: {mime_type} ({original_filename})")


def _process_txt(file_path: str, original_filename: str, chapter_regex: str | None = None, chapter_regex_group: int = 0) -> int:
    """处理 TXT 文件：编码检测、内容读取、章节拆分、入库。"""
    logger.info("开始处理 TXT 文件: %s", original_filename)

    try:
        # 检测编码并读取全文
        text_content = _read_text_file(file_path)
        if not text_content.strip():
            raise ValueError("文件内容为空")

        # 拆分章节
        custom_patterns = None
        if chapter_regex:
            try:
                custom_patterns = [chapter_regex]
                re.compile(chapter_regex)
            except re.error:
                logger.warning("自定义正则无效，回退默认: %s", chapter_regex)
                custom_patterns = None

        chapters = _split_text_into_chapters(text_content, custom_patterns)
        # ── 广告过滤 ──
        for ch in chapters:
            ch['content'] = filter_chapter_content(ch['content'])
            ch['word_count'] = count_words(ch['content'])

        total_word_count = sum(ch.get('word_count', 0) for ch in chapters)

        # 书名来自文件名（去除扩展名）
        book_title = os.path.splitext(original_filename)[0].strip()
        if not book_title:
            book_title = 'Untitled'

        # 创建 Book 记录
        book = Book(
            title=book_title,
            sort=book_title,
            author_sort='Unknown',
            source_format='TXT',
            word_count=total_word_count,
            page_count=len(chapters),
        )
        db.session.add(book)
        db.session.flush()  # 获取 book.id

        # 构建库路径并复制文件
        library_path = _build_library_path(book)
        os.makedirs(library_path, exist_ok=True)

        # 用中文名存储文件
        stored_filename = _build_stored_filename(book, 'TXT')
        dest_path = os.path.join(library_path, stored_filename)
        shutil.copy2(file_path, dest_path)

        # 更新 Book 的 path 字段
        book.path = os.path.relpath(library_path, LIBRARY_FOLDER)

        # 创建 Data 记录（TXT 格式）
        file_size = os.path.getsize(file_path)
        data_entry = Data(
            book_id=book.id,
            format='TXT',
            name=stored_filename,
            uncompressed_size=file_size,
            metadata_version=book.metadata_version,
        )
        db.session.add(data_entry)

        # 创建 Chapter 记录
        for idx, ch in enumerate(chapters, start=1):
            chapter = Chapter(
                book_id=book.id,
                index_num=idx,
                title=ch['title'],
                content=ch['content'],
                word_count=ch['word_count'],
            )
            db.session.add(chapter)

        # 尝试为书籍添加「未分类」标签
        uncategorized = _find_or_create_tag('未分类')
        book.tags.append(uncategorized)

        db.session.commit()
        logger.info("TXT 处理完成，book_id=%d，章节数=%d，总字数=%d",
                    book.id, len(chapters), total_word_count)
        return book.id

    except Exception:
        db.session.rollback()
        raise


def _process_epub(file_path: str, original_filename: str) -> int:
    """处理 EPUB 文件：元数据提取、封面提取、文件复制、入库。"""
    logger.info("开始处理 EPUB 文件: %s", original_filename)

    try:
        # 提取元数据
        meta = _extract_epub_metadata(file_path)

        # 书名使用提取的标题或文件名
        book_title = meta['title'] or os.path.splitext(original_filename)[0].strip()
        if not book_title:
            book_title = 'Unknown'

        author_sort = meta['authors'][0] if meta['authors'] else 'Unknown'

        # 创建 Book 记录
        book = Book(
            title=book_title,
            sort=book_title,
            author_sort=author_sort,
            description=meta.get('description', ''),
            isbn=meta.get('isbn', ''),
            language=meta.get('language', 'zh-CN'),
            pubdate=meta.get('pubdate', ''),
            source_format='EPUB',
        )
        db.session.add(book)
        db.session.flush()

        # 建立作者关系
        for author_name in meta['authors']:
            author = _find_or_create_author(author_name)
            if author not in book.authors:
                book.authors.append(author)

        # 处理出版社
        if meta.get('publisher'):
            from ..models.book import Publisher, BooksPublishersLink
            publisher = Publisher.query.filter_by(name=meta['publisher']).first()
            if publisher is None:
                publisher = Publisher(name=meta['publisher'], sort=meta['publisher'])
                db.session.add(publisher)
                db.session.flush()
            link = BooksPublishersLink(
                book_id=book.id,
                publisher_id=publisher.id,
            )
            db.session.add(link)

        # 构建库路径
        library_path = _build_library_path(book)
        os.makedirs(library_path, exist_ok=True)

        # 用中文名复制 EPUB 文件到库
        stored_filename = _build_stored_filename(book, 'EPUB')
        dest_path = os.path.join(library_path, stored_filename)
        shutil.copy2(file_path, dest_path)

        book.path = os.path.relpath(library_path, LIBRARY_FOLDER)

        # 创建 Data 记录
        file_size = os.path.getsize(file_path)
        data_entry = Data(
            book_id=book.id,
            format='EPUB',
            name=stored_filename,
            uncompressed_size=file_size,
            metadata_version=book.metadata_version,
        )
        db.session.add(data_entry)

        # 保存封面图片（中文命名）
        if meta.get('cover_data'):
            try:
                safe_title = sanitize_chinese_filename(book_title)
                safe_author = sanitize_chinese_filename(author_sort) if author_sort != 'Unknown' else ''
                if safe_author:
                    cover_filename = f'《{safe_title}》{safe_author}_封面.jpg'
                else:
                    cover_filename = f'《{safe_title}》_封面.jpg'
                cover_path = os.path.join(library_path, cover_filename)
                with open(cover_path, 'wb') as cf:
                    cf.write(meta['cover_data'])
                book.has_cover = True
                logger.info("封面已保存: %s", cover_path)
            except Exception as e:
                logger.warning("保存封面失败: %s", e)

        # ── 从 EPUB 中提取章节内容 ──
        try:
            _extract_epub_chapters(book, file_path)
        except Exception as e:
            logger.warning("提取 EPUB 章节失败（不影响入库）: %s", e)

        # 添加默认标签
        uncategorized = _find_or_create_tag('未分类')
        book.tags.append(uncategorized)

        db.session.commit()
        logger.info("EPUB 处理完成，book_id=%d，作者=%s", book.id, ', '.join(meta['authors']))
        return book.id

    except Exception:
        db.session.rollback()
        raise

# book_service.py — 书籍 CRUD 与查询服务
import os
import logging
from datetime import datetime, timezone

from flask import abort

from ..models import db
from ..models.book import (
    Book,
    Author,
    Tag,
    Series,
    Publisher,
    BooksSeriesLink,
    BooksPublishersLink,
    BooksRatingsLink,
    Rating,
    Comment,
)
from ..models.shelf import books_shelves_link
from ..config import LIBRARY_DIR as LIBRARY_FOLDER

logger = logging.getLogger(__name__)


def _validate_library_path(book_path: str) -> str:
    """验证书籍路径不超出 LIBRARY_FOLDER 范围，防止路径遍历攻击。

    Args:
        book_path: 相对于 LIBRARY_FOLDER 的书籍路径

    Returns:
        规范化后的绝对路径

    Raises:
        ValueError: 如果路径超出允许范围
    """
    if not book_path:
        raise ValueError("书籍路径不能为空")

    # 拒绝包含路径遍历特征的路径
    if ".." in book_path.replace("\\", "/").split("/"):
        raise ValueError("不允许的路径: 包含路径遍历字符")

    full_path = os.path.realpath(os.path.join(LIBRARY_FOLDER, book_path))
    library_real = os.path.realpath(LIBRARY_FOLDER)

    # 确保解析后的路径仍在 LIBRARY_FOLDER 内
    if not full_path.startswith(library_real + os.sep) and full_path != library_real:
        raise ValueError("不允许的路径: 超出库目录范围")

    return full_path


# ─── 排序白名单 ────────────────────────────────────────────────────

ALLOWED_SORT_FIELDS = {
    "timestamp": Book.timestamp,
    "title": Book.sort,
    "title_sort": Book.sort,
    "author_sort": Book.author_sort,
    "last_modified": Book.last_modified,
    "pubdate": Book.pubdate,
    "word_count": Book.word_count,
    "rating": None,  # 需要关联子查询，单独处理
    "id": Book.id,
}


def _validate_sort(sort_by: str, order: str) -> tuple:
    """校验并规范化排序参数，返回 (column, is_desc)。"""
    sort_by = sort_by or "timestamp"
    if sort_by not in ALLOWED_SORT_FIELDS:
        sort_by = "timestamp"

    order = (order or "desc").lower()
    is_desc = order == "desc"

    return ALLOWED_SORT_FIELDS[sort_by], is_desc


def _apply_filters(
    query,
    search: str = None,
    tag: str = None,
    author: str = None,
    series: str = None,
    shelf: str = None,
    search_fields: str = None,
    word_count_range: str = None,
    folder: str = None,
):
    """对 SQLAlchemy 查询应用搜索和筛选条件。

    Args:
        search_fields: 逗号分隔的搜索字段，如 'title,author,description'
                       空表示使用默认字段 title + description
        word_count_range: 字数范围，格式如 '0-10w' / '10w-30w' / '30w-100w' / '100w+'
    """
    # 增强搜索（多字段 + 多关键词 + 拼音）
    if search:
        if search_fields:
            fields = set(f.strip() for f in search_fields.split(",") if f.strip())
        else:
            fields = {"title", "description"}  # 默认字段
        from ..utils.search_utils import apply_search_filter

        query = apply_search_filter(query, search, fields)

    # 标签筛选
    if tag:
        query = query.join(Book.tags).filter(Tag.name == tag)

    # 作者筛选
    if author:
        query = query.join(Book.authors).filter(Author.name == author)

    # 系列筛选
    if series:
        query = (
            query.join(BooksSeriesLink, BooksSeriesLink.book_id == Book.id)
            .join(Series, Series.id == BooksSeriesLink.series_id)
            .filter(Series.name == series)
        )

    # 状态分类筛选（通过shelf）
    if shelf:
        from ..models.shelf import Shelf

        query = (
            query.join(books_shelves_link, books_shelves_link.c.book_id == Book.id)
            .join(Shelf, Shelf.id == books_shelves_link.c.shelf_id)
            .filter(Shelf.name == shelf)
        )

    # 字数范围筛选
    if word_count_range:
        import re

        m = re.match(r"^(\d+)\+$", word_count_range)
        if m:
            lo = int(m.group(1)) * 10000
            query = query.filter(Book.word_count >= lo)
        else:
            m2 = re.match(r"^(\d+)w?\s*-\s*(\d+)w?$", word_count_range)
            if m2:
                lo = int(m2.group(1)) * 10000
                hi = int(m2.group(2)) * 10000
                query = query.filter(Book.word_count >= lo, Book.word_count < hi)

    # 文件夹筛选
    if folder:
        from ..models.folder import Folder, books_folders_link

        if folder == "__unfiled__":
            # 未分类：不在任何文件夹中的书籍
            filed_ids = db.session.query(books_folders_link.c.book_id).subquery()
            query = query.filter(Book.id.notin_(filed_ids))
        else:
            query = (
                query.join(books_folders_link, books_folders_link.c.book_id == Book.id)
                .join(Folder, Folder.id == books_folders_link.c.folder_id)
                .filter(Folder.name == folder)
            )

    return query


def get_books(
    page: int = 1,
    per_page: int = 20,
    search: str = None,
    tag: str = None,
    author: str = None,
    series: str = None,
    shelf: str = None,
    sort_by: str = "timestamp",
    order: str = "desc",
    search_fields: str = None,
    word_count_range: str = None,
    folder: str = None,
) -> dict:
    """
    分页获取书籍列表，支持搜索与多维筛选。

    Returns:
        {
            'books': [book_dict, ...],
            'total': int,
            'pages': int,
            'page': int,
            'per_page': int,
        }
    """
    query = Book.query

    # 应用筛选条件
    query = _apply_filters(
        query,
        search=search,
        tag=tag,
        author=author,
        series=series,
        shelf=shelf,
        search_fields=search_fields,
        word_count_range=word_count_range,
        folder=folder,
    )

    # 去除重复（join 可能导致重复行）
    query = query.distinct()

    # 应用排序
    sort_col, is_desc = _validate_sort(sort_by, order)

    if sort_col is None and sort_by == "rating":
        # 按评分排序需要子查询
        from sqlalchemy import func

        rating_subq = (
            db.session.query(
                BooksRatingsLink.book_id,
                Rating.rating,
            )
            .join(Rating, Rating.id == BooksRatingsLink.rating_id)
            .subquery()
        )
        query = query.outerjoin(rating_subq, rating_subq.c.book_id == Book.id)
        sort_value = func.coalesce(rating_subq.c.rating, 0)
    else:
        sort_value = sort_col

    if is_desc:
        query = query.order_by(sort_value.desc())
    else:
        query = query.order_by(sort_value.asc())

    # 添加次级排序确保稳定
    query = query.order_by(Book.id.asc())

    # 分页
    pagination = query.paginate(
        page=page, per_page=per_page, error_out=False, max_per_page=100
    )

    return {
        "books": [book.to_dict() for book in pagination.items],
        "total": pagination.total,
        "pages": pagination.pages,
        "page": pagination.page,
        "per_page": pagination.per_page,
    }


def get_book(book_id: int) -> Book:
    """
    根据 ID 获取单本书籍详情。

    Returns:
        Book 实例

    Raises:
        404: 书籍不存在
    """
    book = Book.query.get(book_id)
    if book is None:
        abort(404, description=f"书籍不存在 (id={book_id})")
    return book


def find_by_title(title: str) -> Book | None:
    """根据书名查找书籍（精确匹配主书名或别名），返回 None 表示不存在。"""
    # 先查主书名
    book = Book.query.filter(Book.title == title).first()
    if book:
        return book
    # 再查别名
    from ..models.book import AltTitle

    alt = AltTitle.query.filter(AltTitle.title == title).first()
    return alt.book if alt else None


def _sync_authors(book: Book, author_names: list[str]) -> None:
    """同步书籍的作者关系：移除旧的，添加新的。"""
    book.authors = []
    for name in author_names:
        name = name.strip()
        if not name:
            continue
        author = Author.query.filter_by(name=name).first()
        if author is None:
            author = Author(name=name, sort=name)
            db.session.add(author)
            db.session.flush()
        book.authors.append(author)


def _sync_tags(book: Book, tag_names: list[str]) -> None:
    """同步书籍的标签关系：移除旧的，添加新的。"""
    book.tags = []
    for name in tag_names:
        name = name.strip()
        if not name:
            continue
        tag = Tag.query.filter_by(name=name).first()
        if tag is None:
            tag = Tag(name=name)
            db.session.add(tag)
            db.session.flush()
        book.tags.append(tag)


def _sync_series(
    book: Book, series_name: str | None, series_index: float = 1.0
) -> None:
    """同步书籍的系列关系。传入 None 或空字符串则清除系列关联。"""
    # 移除旧关系
    old_link = BooksSeriesLink.query.filter_by(book_id=book.id).first()
    if old_link:
        db.session.delete(old_link)
        db.session.flush()

    if series_name and series_name.strip():
        series = Series.query.filter_by(name=series_name.strip()).first()
        if series is None:
            series = Series(name=series_name.strip(), sort=series_name.strip())
            db.session.add(series)
            db.session.flush()
        link = BooksSeriesLink(
            book_id=book.id,
            series_id=series.id,
        )
        db.session.add(link)
        book.series_index = series_index


def _sync_publisher(book: Book, publisher_name: str | None) -> None:
    """同步书籍的出版社关系。传入 None 或空字符串则清除出版社关联。"""
    # 移除旧关系
    old_link = BooksPublishersLink.query.filter_by(book_id=book.id).first()
    if old_link:
        db.session.delete(old_link)
        db.session.flush()

    if publisher_name and publisher_name.strip():
        publisher = Publisher.query.filter_by(name=publisher_name.strip()).first()
        if publisher is None:
            publisher = Publisher(
                name=publisher_name.strip(), sort=publisher_name.strip()
            )
            db.session.add(publisher)
            db.session.flush()
        link = BooksPublishersLink(
            book_id=book.id,
            publisher_id=publisher.id,
        )
        db.session.add(link)


def _sync_rating(book: Book, rating_value: float | None) -> None:
    """同步书籍的评分。传入 None 则清除评分。"""
    old_link = BooksRatingsLink.query.filter_by(book_id=book.id).first()
    if old_link:
        db.session.delete(old_link)
        db.session.flush()

    if rating_value is not None and rating_value > 0:
        rating = Rating.query.filter_by(rating=rating_value).first()
        if rating is None:
            rating = Rating(rating=rating_value)
            db.session.add(rating)
            db.session.flush()
        link = BooksRatingsLink(book_id=book.id, rating_id=rating.id)
        db.session.add(link)


def _sync_comment(book: Book, comment_text: str | None) -> None:
    """同步书籍的备注。传入 None 或空字符串则清除备注。"""
    old_comment = Comment.query.filter_by(book_id=book.id).first()
    if old_comment:
        db.session.delete(old_comment)
        db.session.flush()

    if comment_text and comment_text.strip():
        comment = Comment(book_id=book.id, text=comment_text.strip())
        db.session.add(comment)


def _sync_alt_titles(book: Book, titles: list[str]) -> None:
    """同步书籍别名：移除旧的，添加新的。"""
    from ..models.book import AltTitle

    # 过滤空值、去重，排除与主书名相同的
    cleaned = set()
    for t in titles:
        t = t.strip() if t else ""
        if t and t != book.title:
            cleaned.add(t)

    # 删除不再需要的别名
    for existing in book.alt_titles:
        if existing.title not in cleaned:
            db.session.delete(existing)

    # 添加新别名
    existing_set = {at.title for at in book.alt_titles}
    for t in cleaned:
        if t not in existing_set:
            db.session.add(AltTitle(book_id=book.id, title=t))


def update_book(book_id: int, data: dict) -> Book:
    """
    更新书籍元数据。

    支持的字段:
        title, sort, author_sort, pubdate, description, isbn, language,
        authors (list[str]), tags (list[str]),
        series (str), series_index (float),
        publisher (str), rating (int), comment (str), alt_titles (list[str])

    Returns:
        更新后的 Book 实例
    """
    book = get_book(book_id)

    # 简单标量字段
    scalar_fields = [
        "title",
        "sort",
        "author_sort",
        "pubdate",
        "description",
        "isbn",
        "language",
        "status",
    ]
    for field in scalar_fields:
        if field in data and data[field] is not None:
            setattr(book, field, data[field])

    # 系列索引
    if "series_index" in data and data["series_index"] is not None:
        book.series_index = float(data["series_index"])

    # 关系字段
    if "authors" in data:
        _sync_authors(book, data["authors"])
        # 仅在 author_sort 未被显式设置且当前为 Unknown 时，才从第一位作者推导
        if "author_sort" not in data and book.author_sort == "Unknown":
            if data["authors"]:
                book.author_sort = data["authors"][0].strip()

    if "tags" in data:
        _sync_tags(book, data["tags"])

    if "series" in data:
        _sync_series(
            book, data["series"], data.get("series_index", book.series_index or 1.0)
        )

    if "publisher" in data:
        _sync_publisher(book, data["publisher"])

    if "rating" in data:
        _sync_rating(book, data["rating"])

    if "comment" in data:
        _sync_comment(book, data["comment"])

    if "alt_titles" in data:
        _sync_alt_titles(book, data["alt_titles"])

    # 更新时间戳
    book.last_modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    db.session.commit()
    logger.info("书籍已更新: book_id=%d", book.id)
    return book


def delete_book(book_id: int) -> None:
    """
    删除书籍及其所有关联数据（章节、文件、阅读进度）。

    Raises:
        404: 书籍不存在
    """
    book = get_book(book_id)

    # 先提交 DB 删除，成功后再清理文件——避免"文件已删、DB 未删"的不一致状态
    db.session.delete(book)
    db.session.commit()
    logger.info("书籍数据库记录已删除: book_id=%d", book_id)

    # 删除库中的文件（带路径安全检查）
    if book.path:
        try:
            library_path = _validate_library_path(book.path)
            if os.path.isdir(library_path):
                import shutil

                shutil.rmtree(library_path)
                logger.info("已删除库文件目录: %s", library_path)
        except ValueError as e:
            logger.warning("路径安全检查失败，跳过文件删除: %s", e)
        except Exception as e:
            logger.warning("删除库文件目录失败: %s", e)


def get_all_tags() -> list[dict]:
    """获取所有标签列表（按名称排序）。"""
    tags = Tag.query.order_by(Tag.name).all()
    return [tag.to_dict() for tag in tags]


def get_all_series() -> list[dict]:
    """获取所有系列列表（按名称排序）。"""
    series_list = Series.query.order_by(Series.name).all()
    return [s.to_dict() for s in series_list]


def get_all_authors() -> list[dict]:
    """获取所有作者列表（按排序字段排序）。"""
    authors = Author.query.order_by(Author.sort).all()
    return [a.to_dict() for a in authors]

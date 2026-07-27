# routes/main.py — 主页与搜索路由
"""处理页面渲染：书籍列表首页、搜索页面、书籍详情、上传页面。"""

import logging
import os
import re

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort

from ..services import book_service, chapter_service, shelf_service, folder_service
from ..utils.request_helpers import parse_book_list_params
from ..utils.security import require_admin


def _sync_book_folder(book_id):
    """同步书籍文件夹归属：如果表单提交了 folder_id，将书籍移入该文件夹。"""
    folder_id = request.form.get("folder_id", "").strip()
    if not folder_id:
        return
    try:
        fid = int(folder_id)
        folder_service.add_book_to_folder(fid, book_id)
    except (ValueError, Exception):
        pass


def _handle_cover_upload(book_id):
    """处理封面上传：保存到书籍的库目录，更新 has_cover。"""
    from ..models import db

    cover_file = request.files.get("cover")
    if not cover_file or not cover_file.filename:
        return

    # 校验文件类型
    allowed_mimes = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    if cover_file.mimetype not in allowed_mimes:
        raise ValueError("封面仅支持 JPG、PNG、WebP、GIF 格式")

    # 限制文件大小（10MB）
    cover_file.seek(0, os.SEEK_END)
    size = cover_file.tell()
    cover_file.seek(0)
    if size > 10 * 1024 * 1024:
        raise ValueError("封面文件不能超过 10MB")

    # 获取书籍
    try:
        book = book_service.get_book(book_id)
    except Exception:
        raise ValueError("书籍不存在")

    from ..config import LIBRARY_DIR as LIB_FOLDER

    # 确保书籍有库目录
    library_path = os.path.join(LIB_FOLDER, book.path) if book.path else None
    if not library_path or not os.path.isdir(library_path):
        # 创建默认库目录
        author_dir = "Unknown"
        if book.author_sort and book.author_sort != "Unknown":
            author_dir = book.author_sort
        title_dir = str(book.title)
        author_dir = re.sub(r'[\\/:*?"<>|]', "_", author_dir)
        title_dir = re.sub(r'[\\/:*?"<>|]', "_", title_dir)
        folder_name = f"{title_dir} ({book.id})"
        library_path = os.path.join(LIB_FOLDER, author_dir, folder_name)
        os.makedirs(library_path, exist_ok=True)
        book.path = os.path.relpath(library_path, LIB_FOLDER)

    # 保存封面图片为 cover.jpg
    cover_path = os.path.join(library_path, "cover.jpg")
    cover_file.save(cover_path)
    book.has_cover = True
    db.session.flush()
    logger.info("封面已保存: book_id=%d, path=%s", book_id, cover_path)


logger = logging.getLogger(__name__)

bp = Blueprint("main", __name__, url_prefix="/")


def _render_book_list(params: dict, extra_template_vars: dict = None):
    """渲染书籍列表页面的通用逻辑。"""
    try:
        result = book_service.get_books(
            page=params["page"],
            per_page=params["per_page"],
            search=params["search"],
            tag=params["tag"],
            author=params["author"],
            series=params["series"],
            shelf=params["shelf"],
            folder=params["folder"],
            sort_by=params["sort_by"],
            order=params["order"],
            search_fields=params["search_fields"],
            word_count_range=params["word_count_range"],
        )
        tags = book_service.get_all_tags()
        all_series = book_service.get_all_series()
        all_shelves = shelf_service.get_all_shelves()
        all_folders = folder_service.get_all_folders()
    except Exception:
        logger.exception("加载书籍列表失败")
        result = {
            "books": [],
            "total": 0,
            "pages": 0,
            "page": params["page"],
            "per_page": params["per_page"],
        }
        tags = []
        all_series = []
        all_shelves = []
        all_folders = []

    template_vars = {
        "books": result["books"],
        "pagination": {
            "page": result["page"],
            "total_pages": result["pages"],
            "total": result["total"],
            "per_page": result["per_page"],
        },
        "all_tags": tags,
        "all_series": all_series,
        "all_shelves": all_shelves,
        "all_folders": all_folders,
        "current_filters": {
            "search": params["search"] or "",
            "tag": params["tag"] or "",
            "author": params["author"] or "",
            "series": params["series"] or "",
            "shelf": params["shelf"] or "",
            "folder": params["folder"] or "",
            "sort_by": params["sort_by"],
            "order": params["order"],
            "view": params["view"],
            "word_count_range": params["word_count_range"] or "",
        },
    }
    if extra_template_vars:
        template_vars.update(extra_template_vars)

    return render_template("index.html", **template_vars)


@bp.route("/")
def index():
    """渲染书籍列表首页，支持分页与多维筛选。"""
    params = parse_book_list_params()
    return _render_book_list(params)


@bp.route("/search")
def search():
    """搜索页面，复用首页模板但标记为搜索模式。"""
    params = parse_book_list_params()
    return _render_book_list(params, {"is_search": True})


@bp.route("/book/<int:book_id>")
def book_detail(book_id):
    """渲染书籍详情页。"""
    try:
        book = book_service.get_book(book_id)
    except Exception:
        abort(404)

    # 加载所有状态分类（供编辑弹窗使用）
    try:
        all_shelves = shelf_service.get_all_shelves()
    except Exception:
        all_shelves = []

    # 加载所有文件夹
    try:
        all_folders = folder_service.get_all_folders()
    except Exception:
        all_folders = []

    # 加载章节列表（供模板展示章节目录）
    chapter_order = request.args.get("chapter_order", "asc")  # asc = 正序, desc = 倒序
    try:
        chapters = chapter_service.get_chapters(book_id)
        if chapter_order == "desc":
            chapters = list(reversed(chapters))
    except Exception:
        chapters = []

    return render_template(
        "book_detail.html",
        book=book.to_dict(),
        chapters=chapters,
        chapter_order=chapter_order,
        all_shelves=all_shelves,
        all_folders=all_folders,
    )


@bp.route("/book/<int:book_id>/chapters")
def book_chapters(book_id):
    """返回书籍的章节目录 HTML 片段（供 AJAX 正序/倒序切换）。"""
    from flask import jsonify

    chapter_order = request.args.get("chapter_order", "asc")
    try:
        chapters = chapter_service.get_chapters(book_id)
        if chapter_order == "desc":
            chapters = list(reversed(chapters))
    except Exception:
        chapters = []
    book = book_service.get_book(book_id).to_dict()
    return jsonify(
        {
            "chapters": chapters,
            "chapter_order": chapter_order,
            "book_id": book_id,
            "book_pubdate": book.get("pubdate", ""),
            "is_publication": bool(book.get("publisher")),
        }
    )


@bp.route("/upload")
def upload_page():
    """渲染上传页面。"""
    return render_template("upload.html")


@bp.route("/book/<int:book_id>/edit", methods=["POST"])
@require_admin
def edit_book(book_id):
    """处理书籍元数据编辑（HTML表单提交），含可选封面上传。"""
    data = {}
    if request.form.get("title") is not None:
        data["title"] = request.form["title"].strip()
    if request.form.get("description") is not None:
        data["description"] = request.form["description"].strip()
    if request.form.get("authors") is not None:
        data["authors"] = [
            a.strip() for a in request.form["authors"].split(",") if a.strip()
        ]
    if request.form.get("tags") is not None:
        data["tags"] = [t.strip() for t in request.form["tags"].split(",") if t.strip()]
    if request.form.get("isbn") is not None:
        data["isbn"] = request.form["isbn"].strip()
    if request.form.get("rating") is not None:
        try:
            data["rating"] = float(request.form["rating"])
        except (ValueError, TypeError):
            pass
    if request.form.get("publisher") is not None:
        data["publisher"] = request.form["publisher"].strip()
    if request.form.get("pubdate") is not None:
        data["pubdate"] = request.form["pubdate"].strip()
    if request.form.get("status") is not None:
        data["status"] = request.form["status"].strip()
    if request.form.get("alt_titles") is not None:
        raw = request.form["alt_titles"]
        data["alt_titles"] = (
            [t.strip() for t in raw.split(",") if t.strip()] if raw.strip() else []
        )

    try:
        # 处理封面上传（如果提供了）
        _handle_cover_upload(book_id)
        book_service.update_book(book_id, data)
        # ── 元数据变更后递增版本号，使已有格式标记为过时 ──
        from ..models import db
        from ..models.book import Book

        book = db.session.get(Book, book_id)
        if book:
            book.metadata_version = (book.metadata_version or 0) + 1
            db.session.commit()
        # 同步状态分类书架：确保书籍在正确的shelf中
        if "status" in data:
            shelf_service.sync_book_status_shelf(book_id, data["status"])
        # 同步文件夹
        _sync_book_folder(book_id)
        flash("书籍信息已更新")
    except Exception as e:
        logger.exception("更新书籍失败")
        flash(f"更新失败：{e}")

    return redirect(url_for("main.book_detail", book_id=book_id))


@bp.route("/book/<int:book_id>/delete", methods=["POST"])
@require_admin
def delete_book_page(book_id):
    """处理书籍删除（HTML表单提交）。"""
    try:
        book_service.delete_book(book_id)
        flash("书籍已删除")
    except Exception as e:
        logger.exception("删除书籍失败")
        flash(f"删除失败：{e}")

    return redirect(url_for("main.index"))

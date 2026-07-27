# routes/books.py — 书籍 CRUD 与上传 API 路由
"""提供书籍列表、详情、上传、更新、删除的 RESTful API。"""

import os
import logging

from flask import Blueprint, jsonify, request, current_app, send_file
from werkzeug.utils import secure_filename

from ..models import db
from ..models.shelf import books_shelves_link
from ..services import book_service, upload_service
from ..utils.response_helpers import error_response as _error_response
from ..utils.request_helpers import parse_book_list_params
from ..utils.security import require_admin

logger = logging.getLogger(__name__)

bp = Blueprint("books", __name__, url_prefix="/api/books")

# ─── 允许的上传文件扩展名 ───
ALLOWED_EXTENSIONS = {".txt", ".epub"}
MAX_UPLOAD_SIZE = 100 * 1024 * 1024  # 100MB


def _validate_upload_file(uploaded_file) -> str | None:
    """校验上传文件，返回错误消息（None 表示校验通过）。"""
    if not uploaded_file or not uploaded_file.filename:
        return "未选择文件"

    # 检查文件名是否为空（secure_filename 可能返回空串）
    filename = secure_filename(uploaded_file.filename)
    if not filename:
        return "无效的文件名"

    # 检查扩展名
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return f"不支持的文件格式: {ext}，仅支持 {', '.join(ALLOWED_EXTENSIONS)}"

    # 检查 raw 扩展名（用户可能上传无扩展名文件，通过 MIME 审核）
    raw_ext = os.path.splitext(uploaded_file.filename)[1].lower()
    if raw_ext not in ALLOWED_EXTENSIONS and raw_ext == "":
        return f"文件缺少扩展名，请上传 {', '.join(ALLOWED_EXTENSIONS)} 格式的文件"

    # 检查文件大小（通过 seek 到末尾获取）
    uploaded_file.seek(0, os.SEEK_END)
    file_size = uploaded_file.tell()
    uploaded_file.seek(0)
    if file_size == 0:
        return "文件为空"
    if file_size > MAX_UPLOAD_SIZE:
        return f"文件过大（{file_size / 1024 / 1024:.1f}MB），上限为 {MAX_UPLOAD_SIZE / 1024 / 1024:.0f}MB"

    return None


@bp.route("/", methods=["GET"], strict_slashes=False)
def list_books():
    """获取书籍列表（JSON）。

    查询参数:
        page      - 页码（默认 1）
        per_page  - 每页数量（默认 20，上限 100）
        search    - 搜索关键词
        tag       - 标签名称
        author    - 作者名称
        series    - 系列名称
        sort_by   - 排序字段
        order     - 排序方向（asc/desc）
    """
    try:
        params = parse_book_list_params()
        # 移除仅用于前端渲染的参数，服务层不需要
        params.pop("view", None)
        result = book_service.get_books(**params)
        return jsonify(result)
    except Exception as exc:
        logger.exception("获取书籍列表失败")
        return _error_response(f"获取书籍列表失败: {str(exc)}", 500)


@bp.route("/<int:book_id>", methods=["GET"])
def get_book(book_id):
    """获取单本书籍详情（JSON）。"""
    try:
        book = book_service.get_book(book_id)
        return jsonify(book.to_dict(include_chapters=True))
    except Exception as exc:
        # book_service.get_book 内部调用 abort(404)，但我们也兜底处理
        logger.exception("获取书籍详情失败: book_id=%d", book_id)
        if hasattr(exc, "code") and exc.code == 404:
            return _error_response(str(exc.description), 404)
        return _error_response(f"获取书籍详情失败: {str(exc)}", 500)


@bp.route("/<int:book_id>/cover", methods=["GET"])
def get_book_cover(book_id):
    """返回书籍的封面 JPEG 图片。

    封面存储路径: {LIBRARY_FOLDER}/{book.path}/cover.jpg
    如果书籍不存在或没有封面，返回 404。
    """
    try:
        book = book_service.get_book(book_id)
    except Exception:
        return _error_response("书籍不存在", 404)

    if not book.has_cover:
        return _error_response("该书籍没有封面", 404)

    # 封面文件路径：先查中文命名格式，回退到旧 cover.jpg
    from ..services.book_service import _validate_library_path
    from ..utils.text_utils import sanitize_chinese_filename

    try:
        book_dir = _validate_library_path(book.path)
    except ValueError:
        return _error_response("无效的书籍路径", 400)

    title = sanitize_chinese_filename(book.title)
    author = (
        sanitize_chinese_filename(book.author_sort)
        if book.author_sort and book.author_sort != "Unknown"
        else ""
    )
    if author:
        new_cover = os.path.join(book_dir, f"《{title}》{author}_封面.jpg")
    else:
        new_cover = os.path.join(book_dir, f"《{title}》_封面.jpg")
    old_cover = os.path.join(book_dir, "cover.jpg")

    if os.path.isfile(new_cover):
        cover_path = new_cover
    elif os.path.isfile(old_cover):
        cover_path = old_cover
    else:
        return _error_response("封面文件不存在", 404)

    return send_file(cover_path, mimetype="image/jpeg")


@bp.route("/check-duplicate", methods=["GET"])
def check_duplicate():
    """检测同名书籍，返回已存在书籍的详细信息用于对比。

    查询参数:
        title: 待检测的书名

    返回:
        200: {'exists': true, 'existing': {...}} 或 {'exists': false}
    """
    title = request.args.get("title", "").strip()
    if not title:
        return _error_response("请提供书名参数", 400)

    existing = book_service.find_by_title(title)
    if existing:
        return jsonify(
            {
                "exists": True,
                "existing": existing.to_dict(),
            }
        )
    return jsonify({"exists": False})


@bp.route("/upload", methods=["POST"])
def upload_book():
    """上传书籍文件（multipart/form-data）。

    仅支持 .txt 和 .epub 格式，处理流程:
        1. 校验上传文件
        2. 保存到临时上传目录
        3. 调用 upload_service 处理入库
        4. 返回新创建的 book_id

    返回:
        201: {'book_id': int, 'message': str}
        400: {'error': str}
    """
    # 检查请求中是否包含文件
    if "file" not in request.files:
        return _error_response("请求中未包含文件字段", 400)

    uploaded_file = request.files["file"]

    # 校验文件
    validation_error = _validate_upload_file(uploaded_file)
    if validation_error:
        return _error_response(validation_error, 400)

    # 保存到上传目录
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    if not os.path.isdir(upload_dir):
        os.makedirs(upload_dir, exist_ok=True)

    safe_name = secure_filename(uploaded_file.filename)
    # 使用时间戳前缀避免文件名冲突
    import time

    timestamp = str(int(time.time() * 1000))
    temp_filename = f"{timestamp}_{safe_name}"
    temp_path = os.path.join(upload_dir, temp_filename)

    try:
        uploaded_file.save(temp_path)
        logger.info("文件已保存到临时目录: %s", temp_path)

        # 读取自定义正则参数
        chapter_regex = request.form.get("chapter_regex", "").strip() or None
        chapter_regex_group = int(request.form.get("chapter_regex_group", "0") or "0")

        # 调用上传服务处理
        book_id = upload_service.process_upload(
            temp_path, uploaded_file.filename, chapter_regex, chapter_regex_group
        )

        # 自动将书籍加入默认"已完结"状态分类
        from ..models.shelf import Shelf

        try:
            default_shelf = Shelf.query.filter_by(name="已完结").first()
            if not default_shelf:
                default_shelf = Shelf(name="已完结")
                db.session.add(default_shelf)
                db.session.flush()
            stmt = books_shelves_link.insert().values(
                book_id=book_id, shelf_id=default_shelf.id
            )
            db.session.execute(stmt)
            db.session.commit()
        except Exception:
            db.session.rollback()
            # 非致命错误：上传已成功，状态分配可后续手动完成
            pass

        return jsonify(
            {
                "book_id": book_id,
                "message": "上传成功",
            }
        ), 201

    except (ValueError, FileNotFoundError) as exc:
        logger.warning("上传处理失败 (业务错误): %s", exc)
        # 清理临时文件
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(str(exc), 400)

    except Exception as exc:
        logger.exception("上传处理失败 (系统错误)")
        # 清理临时文件
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(f"上传处理失败: {str(exc)}", 500)


@bp.route("/upload-preview", methods=["POST"])
def upload_preview():
    """上传文件并提取元数据预览（不创建书籍记录）。

    处理流程:
        1. 校验上传文件
        2. 保存到临时上传目录
        3. 调用 upload_service.extract_metadata_only 提取元数据
        4. 返回元数据预览 + 临时文件引用

    返回:
        200: {'metadata': {...}}
        400: {'error': str}
    """
    if "file" not in request.files:
        return _error_response("请求中未包含文件字段", 400)

    uploaded_file = request.files["file"]
    validation_error = _validate_upload_file(uploaded_file)
    if validation_error:
        return _error_response(validation_error, 400)

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    if not os.path.isdir(upload_dir):
        os.makedirs(upload_dir, exist_ok=True)

    safe_name = secure_filename(uploaded_file.filename)
    import time

    timestamp = str(int(time.time() * 1000))
    temp_filename = f"preview_{timestamp}_{safe_name}"
    temp_path = os.path.join(upload_dir, temp_filename)

    try:
        uploaded_file.save(temp_path)
        metadata = upload_service.extract_metadata_only(
            temp_path, uploaded_file.filename
        )
        metadata["preview_temp_path"] = temp_path  # 确认阶段需要此路径
        return jsonify({"metadata": metadata}), 200

    except (ValueError, FileNotFoundError) as exc:
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(str(exc), 400)
    except Exception as exc:
        logger.exception("元数据提取失败")
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(f"元数据提取失败: {str(exc)}", 500)


@bp.route("/upload-confirm", methods=["POST"])
def upload_confirm():
    """确认元数据后完成完整上传处理。

    请求体 (JSON):
        必填: metadata (dict, 包含 preview_temp_path 和所有元数据字段)
        可选: chapter_regex (str), chapter_regex_group (int)

    返回:
        201: {'book_id': int, 'message': str}
        400: {'error': str}
    """
    data = request.get_json(silent=True)
    if data is None:
        return _error_response("请求体不是有效的 JSON", 400)

    metadata = data.get("metadata")
    if not metadata or not metadata.get("preview_temp_path"):
        return _error_response("缺少必填字段: metadata.preview_temp_path", 400)

    temp_path = metadata.pop("preview_temp_path")
    metadata["temp_path"] = temp_path  # 服务函数期望 temp_path 键
    chapter_regex = data.get("chapter_regex", "").strip() or None
    chapter_regex_group = int(data.get("chapter_regex_group", "0") or "0")

    try:
        book_id = upload_service.confirm_upload(
            metadata, chapter_regex, chapter_regex_group
        )

        # 自动加入默认状态分类
        from ..models.shelf import Shelf

        try:
            default_shelf = Shelf.query.filter_by(name="已完结").first()
            if not default_shelf:
                default_shelf = Shelf(name="已完结")
                db.session.add(default_shelf)
                db.session.flush()
            stmt = books_shelves_link.insert().values(
                book_id=book_id, shelf_id=default_shelf.id
            )
            db.session.execute(stmt)
            db.session.commit()
        except Exception:
            db.session.rollback()

        return jsonify({"book_id": book_id, "message": "上传成功"}), 201

    except (ValueError, FileNotFoundError) as exc:
        logger.warning("确认上传失败 (业务错误): %s", exc)
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(str(exc), 400)
    except Exception as exc:
        logger.exception("确认上传失败 (系统错误)")
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(f"上传处理失败: {str(exc)}", 500)


@bp.route("/upload-cancel", methods=["POST"])
def upload_cancel():
    """取消上传，清理临时文件。

    请求体 (JSON):
        {'temp_path': str}
    """
    data = request.get_json(silent=True) or {}
    temp_path = data.get("temp_path", "")
    if temp_path and os.path.isfile(temp_path):
        try:
            os.remove(temp_path)
            logger.info("已清理取消上传的临时文件: %s", temp_path)
        except OSError:
            pass
    return jsonify({"message": "已取消"}), 200


@bp.route("/<int:book_id>", methods=["PUT"])
def update_book(book_id):
    """更新书籍元数据。

    请求体 (JSON):
        支持的字段: title, sort, author_sort, pubdate, description, isbn,
                    language, authors (list), tags (list),
                    series (str), series_index (float),
                    publisher (str), rating (int), comment (str)

    返回:
        200: 更新后的书籍对象
    """
    try:
        data = request.get_json(silent=True)
        if data is None:
            return _error_response("请求体不是有效的 JSON", 400)

        book = book_service.update_book(book_id, data)
        return jsonify(book.to_dict(include_chapters=True))
    except Exception as exc:
        logger.exception("更新书籍失败: book_id=%d", book_id)
        if hasattr(exc, "code") and exc.code == 404:
            return _error_response(str(exc.description), 404)
        return _error_response(f"更新书籍失败: {str(exc)}", 500)


@bp.route("/<int:book_id>", methods=["DELETE"])
@require_admin
def delete_book(book_id):
    """删除书籍及其所有关联数据。

    返回:
        200: {'message': str, 'book_id': int}
    """
    try:
        book_service.delete_book(book_id)
        return jsonify(
            {
                "message": "书籍已删除",
                "book_id": book_id,
            }
        )
    except Exception as exc:
        logger.exception("删除书籍失败: book_id=%d", book_id)
        if hasattr(exc, "code") and exc.code == 404:
            return _error_response(str(exc.description), 404)
        return _error_response(f"删除书籍失败: {str(exc)}", 500)


@bp.route("/<int:book_id>/upload-content", methods=["POST"])
def upload_book_content(book_id):
    """为已有书籍上传正文内容（multipart/form-data）。

    用于书籍尚无正文时直接在详情页上传，
    支持章节拆分正则参数。

    返回:
        201: {'book_id': int, 'chapter_count': int, 'message': str}
        400: {'error': str}
    """
    # 检查请求中是否包含文件
    if "file" not in request.files:
        return _error_response("请求中未包含文件字段", 400)

    uploaded_file = request.files["file"]

    # 校验文件
    validation_error = _validate_upload_file(uploaded_file)
    if validation_error:
        return _error_response(validation_error, 400)

    # 保存到上传目录
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    if not os.path.isdir(upload_dir):
        os.makedirs(upload_dir, exist_ok=True)

    safe_name = secure_filename(uploaded_file.filename)
    import time

    timestamp = str(int(time.time() * 1000))
    temp_filename = f"{timestamp}_{safe_name}"
    temp_path = os.path.join(upload_dir, temp_filename)

    try:
        uploaded_file.save(temp_path)
        logger.info("文件已保存到临时目录: %s", temp_path)

        # 读取自定义正则参数
        chapter_regex = request.form.get("chapter_regex", "").strip() or None
        chapter_regex_group = int(request.form.get("chapter_regex_group", "0") or "0")

        # 调用上传服务为已有书籍添加内容
        result = upload_service.add_content_to_book(
            book_id,
            temp_path,
            os.path.splitext(uploaded_file.filename)[1].lower(),
            chapter_regex,
            chapter_regex_group,
        )

        return jsonify(
            {
                "book_id": book_id,
                "chapter_count": result["chapter_count"],
                "message": "正文上传成功",
            }
        ), 201

    except (ValueError, FileNotFoundError) as exc:
        logger.warning("为书籍添加上传内容失败 (业务错误): %s", exc)
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(str(exc), 400)

    except Exception as exc:
        logger.exception("为书籍添加上传内容失败 (系统错误)")
        if os.path.isfile(temp_path):
            os.remove(temp_path)
        return _error_response(f"上传处理失败: {str(exc)}", 500)

# routes/export.py — 书籍导出下载路由
"""提供 EPUB 和 TXT（ZIP 压缩包）格式的书籍导出下载、格式转换和状态查询功能。

导出的临时文件在响应发送后通过 after_this_request 自动清理。
"""

import os
import re
import uuid
import logging

from flask import (
    Blueprint, jsonify, request, send_file,
    after_this_request, current_app,
)

from ..services import export_service, book_service
from ..models.book import Book, Data

logger = logging.getLogger(__name__)

bp = Blueprint('export', __name__, url_prefix='/export')


from ..utils.response_helpers import error_response as _error_response


def _cleanup_file(filepath: str):
    """清理临时导出文件（忽略文件不存在的错误）。"""
    try:
        if os.path.isfile(filepath):
            os.remove(filepath)
            logger.debug("已清理临时文件: %s", filepath)
    except OSError:
        pass


def _build_download_name(book_id: int, ext: str) -> str:
    """构建规整的下载文件名：《书名_作者名.扩展名》

    对 Windows 非法字符进行清理替换。
    """
    try:
        book = book_service.get_book(book_id)
        title = book.title or 'unknown'
        author = book.author_sort or 'Unknown'
    except Exception:
        return f'export_{uuid.uuid4().hex[:8]}.{ext}'

    # 清理文件名中 Windows 不支持的字符
    safe_title = re.sub(r'[<>:"/\\|?*]', '_', title).strip()
    safe_author = re.sub(r'[<>:"/\\|?*]', '_', author).strip()
    # 去除首尾空白和多余下划线
    safe_title = re.sub(r'_+', '_', safe_title).strip('_')
    safe_author = re.sub(r'_+', '_', safe_author).strip('_')

    if not safe_title:
        safe_title = 'unknown'

    if safe_author and safe_author != 'Unknown':
        return f'《{safe_title}_{safe_author}》.{ext}'
    return f'《{safe_title}》.{ext}'


@bp.route('/<int:book_id>/epub', methods=['GET'])
def export_epub(book_id):
    """将指定书籍导出为 EPUB 文件并触发下载。

    返回:
        200: EPUB 文件下载流 (Content-Type: application/epub+zip)
        400/404: JSON 错误信息
    """
    # 生成唯一的临时文件名，避免并发冲突
    unique_id = uuid.uuid4().hex
    upload_dir = current_app.config['UPLOAD_FOLDER']
    if not os.path.isdir(upload_dir):
        os.makedirs(upload_dir, exist_ok=True)

    filepath = os.path.join(upload_dir, f'export_{unique_id}.epub')

    try:
        # 调用导出服务生成 EPUB 文件
        export_service.export_to_epub(book_id, filepath)
    except (ValueError, FileNotFoundError) as exc:
        logger.warning("EPUB 导出失败 (业务错误): book_id=%d, %s", book_id, exc)
        _cleanup_file(filepath)
        return _error_response(str(exc), 400)
    except Exception as exc:
        logger.exception("EPUB 导出失败 (系统错误): book_id=%d", book_id)
        _cleanup_file(filepath)
        return _error_response(f'EPUB 导出失败: {str(exc)}', 500)

    # 注册请求后清理回调
    @after_this_request
    def _cleanup(response):
        _cleanup_file(filepath)
        return response

    return send_file(
        filepath,
        mimetype='application/epub+zip',
        as_attachment=True,
        download_name=_build_download_name(book_id, 'epub'),
        conditional=True,
    )


@bp.route('/<int:book_id>/txt', methods=['GET'])
def export_txt(book_id):
    """将指定书籍导出为 ZIP 压缩包（内含 TXT + 封面 + 元数据）并触发下载。

    返回:
        200: ZIP 文件下载流 (Content-Type: application/zip)
        400/404: JSON 错误信息
    """
    unique_id = uuid.uuid4().hex
    upload_dir = current_app.config['UPLOAD_FOLDER']
    if not os.path.isdir(upload_dir):
        os.makedirs(upload_dir, exist_ok=True)

    filepath = os.path.join(upload_dir, f'export_{unique_id}.zip')

    try:
        export_service.export_to_txt(book_id, filepath)
    except (ValueError, FileNotFoundError) as exc:
        logger.warning("TXT 导出失败 (业务错误): book_id=%d, %s", book_id, exc)
        _cleanup_file(filepath)
        return _error_response(str(exc), 400)
    except Exception as exc:
        logger.exception("TXT 导出失败 (系统错误): book_id=%d", book_id)
        _cleanup_file(filepath)
        return _error_response(f'TXT 导出失败: {str(exc)}', 500)

    @after_this_request
    def _cleanup(response):
        _cleanup_file(filepath)
        return response

    return send_file(
        filepath,
        mimetype='application/zip',
        as_attachment=True,
        download_name=_build_download_name(book_id, 'zip'),
        conditional=True,
    )


# ── 格式状态查询 ─────────────────────────────────────────────

SUPPORTED_FORMATS = ['EPUB', 'TXT']


@bp.route('/<int:book_id>/formats-status', methods=['GET'])
def get_formats_status(book_id):
    """查询指定书籍各支持格式的状态。

    返回每种格式的状态：
    - available: 已有该格式且元数据为最新
    - outdated: 已有该格式但元数据已过时
    - not_available: 没有该格式

    返回:
        200: {
            'formats': {'EPUB': 'available', 'TXT': 'not_available'},
            'supported': ['EPUB', 'TXT']
        }
        404: 书籍不存在
    """
    book = Book.query.get(book_id)
    if book is None:
        return _error_response('书籍不存在', 404)

    formats_status = {}
    for fmt in SUPPORTED_FORMATS:
        data = Data.query.filter_by(book_id=book_id, format=fmt).first()
        if data is None:
            formats_status[fmt] = 'not_available'
        elif data.metadata_version < book.metadata_version:
            formats_status[fmt] = 'outdated'
        else:
            formats_status[fmt] = 'available'

    # 确保 metadata_version 字段存在（兼容旧数据无此字段的情况）
    # 如果书有格式但 metadata_version 为 0，视为 available
    for fmt, status in list(formats_status.items()):
        if status == 'outdated' and book.metadata_version == 0:
            formats_status[fmt] = 'available'

    return jsonify({
        'formats': formats_status,
        'supported': SUPPORTED_FORMATS,
    })


# ── 格式转换 ─────────────────────────────────────────────

@bp.route('/<int:book_id>/convert/<format>', methods=['POST'])
def convert_format(book_id, format):
    """将书籍内容转换为指定格式并触发下载。

    从数据库中的章节内容生成目标格式文件，不依赖源文件。
    转换成功后自动更新 Data 记录的 metadata_version。

    Args:
        book_id: 书籍 ID
        format: 目标格式（epub 或 txt）

    Returns:
        200: 格式文件下载流
        400/404: JSON 错误信息
    """
    target_format = format.upper()
    if target_format not in SUPPORTED_FORMATS:
        return _error_response(f'不支持的格式: {format}', 400)

    unique_id = uuid.uuid4().hex
    upload_dir = current_app.config['UPLOAD_FOLDER']
    if not os.path.isdir(upload_dir):
        os.makedirs(upload_dir, exist_ok=True)

    ext = 'epub' if target_format == 'EPUB' else 'zip'
    filepath = os.path.join(upload_dir, f'convert_{unique_id}.{ext}')

    try:
        export_service.convert_to_format(book_id, target_format, filepath)
    except (ValueError, FileNotFoundError) as exc:
        logger.warning("格式转换失败 (业务错误): book_id=%d, format=%s, %s", book_id, target_format, exc)
        _cleanup_file(filepath)
        return _error_response(str(exc), 400)
    except Exception as exc:
        logger.exception("格式转换失败 (系统错误): book_id=%d, format=%s", book_id, target_format)
        _cleanup_file(filepath)
        return _error_response(f'格式转换失败: {str(exc)}', 500)

    # 更新 Data 记录的 metadata_version
    book = Book.query.get(book_id)
    if book:
        data = Data.query.filter_by(book_id=book_id, format=target_format).first()
        if data:
            data.metadata_version = book.metadata_version
        else:
            # 新格式，创建 Data 记录
            data = Data(
                book_id=book_id,
                format=target_format,
                name=f'{target_format.lower()}_generated.{ext}',
                uncompressed_size=os.path.getsize(filepath),
                metadata_version=book.metadata_version,
            )
            from ..models import db
            db.session.add(data)
        from ..models import db
        db.session.commit()

    @after_this_request
    def _cleanup(response):
        _cleanup_file(filepath)
        return response

    mime = 'application/epub+zip' if target_format == 'EPUB' else 'application/zip'
    return send_file(
        filepath,
        mimetype=mime,
        as_attachment=True,
        download_name=_build_download_name(book_id, ext),
        conditional=True,
    )

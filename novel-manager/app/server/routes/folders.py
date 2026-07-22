# routes/folders.py — 分组管理路由
import logging
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from ..services import folder_service

logger = logging.getLogger(__name__)
bp = Blueprint('folders', __name__, url_prefix='/folders')


@bp.route('/', methods=['GET'])
def folder_page():
    """分组管理页面。"""
    folders = folder_service.get_all_folders()
    return render_template('folders.html', folders=folders)


@bp.route('/create', methods=['POST'])
def create_folder():
    """创建分组（表单提交）。"""
    name = request.form.get('name', '').strip()
    try:
        folder_service.create_folder(name)
        flash('分组已创建')
    except ValueError as e:
        flash(str(e))
    return redirect(url_for('folders.folder_page'))


@bp.route('/<int:folder_id>/update', methods=['POST'])
def update_folder(folder_id):
    """重命名分组（表单提交）。"""
    name = request.form.get('name', '').strip()
    try:
        folder_service.update_folder(folder_id, name)
        flash('分组已更新')
    except ValueError as e:
        flash(str(e))
    return redirect(url_for('folders.folder_page'))


@bp.route('/<int:folder_id>/delete', methods=['POST'])
def delete_folder(folder_id):
    """删除分组（表单提交）。"""
    try:
        folder_service.delete_folder(folder_id)
        flash('分组已删除')
    except ValueError as e:
        flash(str(e))
    return redirect(url_for('folders.folder_page'))


@bp.route('/api/assign', methods=['POST'])
def api_assign_book():
    """AJAX：将一本书指定到分组（body JSON: {book_id, folder_id}）。"""
    data = request.get_json(silent=True) or {}
    book_id = data.get('book_id')
    folder_id = data.get('folder_id')
    if not book_id:
        return jsonify({'ok': False, 'error': '缺少 book_id'}), 400
    try:
        if folder_id is None or folder_id == '' or folder_id == 0:
            folder_service.remove_book_from_folder(int(book_id))
        else:
            folder_service.add_book_to_folder(int(folder_id), int(book_id))
        return jsonify({'ok': True})
    except (ValueError, TypeError) as e:
        return jsonify({'ok': False, 'error': str(e)}), 400


@bp.route('/api/groups', methods=['GET'])
def api_list_groups():
    """AJAX：返回所有分组列表（供前端弹窗使用）。"""
    folders = folder_service.get_all_folders()
    return jsonify(folders)


@bp.route('/api/<int:folder_id>/books', methods=['GET'])
def api_group_books(folder_id):
    """AJAX：返回指定分组内的所有书籍（含封面链接）。"""
    try:
        books = folder_service.get_folder_books(folder_id)
        return jsonify([{
            'id': b.id,
            'title': b.title,
            'author_sort': b.author_sort,
            'cover_url': f'/api/books/{b.id}/cover' if b.has_cover else None,
            'formats': [d.format for d in b.formats] if b.formats else [],
            'rating': b.rating,
            'chapter_count': b.page_count or 0,
            'word_count': b.word_count or 0,
        } for b in books])
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400

import logging
from flask import Blueprint, jsonify, request, render_template, redirect, url_for, flash

logger = logging.getLogger(__name__)

bp = Blueprint('shelves', __name__, url_prefix='/shelves')


from ..utils.response_helpers import error_response as _error_response


# ── API 路由 ──

@bp.route('/api', methods=['GET'])
def api_list_shelves():
    from ..services import shelf_service
    try:
        shelves = shelf_service.get_all_shelves()
        return jsonify(shelves)
    except Exception as e:
        logger.exception("获取状态列表失败")
        return _error_response(str(e), 500)


@bp.route('/api', methods=['POST'])
def api_create_shelf():
    from ..services import shelf_service
    try:
        data = request.get_json() or {}
        name = data.get('name', '').strip()
        if not name:
            return _error_response('状态名不能为空')
        result = shelf_service.create_shelf(name)
        return jsonify(result), 201
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        logger.exception("创建状态失败")
        return _error_response(str(e), 500)


@bp.route('/api/<int:shelf_id>', methods=['PUT'])
def api_update_shelf(shelf_id):
    from ..services import shelf_service
    try:
        data = request.get_json() or {}
        name = data.get('name', '').strip()
        if not name:
            return _error_response('状态名不能为空')
        result = shelf_service.update_shelf(shelf_id, name)
        return jsonify(result)
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        logger.exception("更新状态失败")
        return _error_response(str(e), 500)


@bp.route('/api/<int:shelf_id>', methods=['DELETE'])
def api_delete_shelf(shelf_id):
    from ..services import shelf_service
    try:
        shelf_service.delete_shelf(shelf_id)
        return jsonify({'message': '已删除'})
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        logger.exception("删除状态失败")
        return _error_response(str(e), 500)


@bp.route('/api/<int:shelf_id>/books', methods=['POST'])
def api_add_book(shelf_id):
    from ..services import shelf_service
    try:
        data = request.get_json() or {}
        book_id = data.get('book_id')
        if not book_id:
            return _error_response('book_id is required')
        shelf_service.add_book_to_shelf(shelf_id, book_id)
        return jsonify({'message': '已加入该状态分类'})
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        logger.exception("添加书籍到状态分类失败")
        return _error_response(str(e), 500)


@bp.route('/api/<int:shelf_id>/books/<int:book_id>', methods=['DELETE'])
def api_remove_book(shelf_id, book_id):
    from ..services import shelf_service
    try:
        shelf_service.remove_book_from_shelf(shelf_id, book_id)
        return jsonify({'message': '已移出状态分类'})
    except Exception as e:
        logger.exception("从状态分类移除书籍失败")
        return _error_response(str(e), 500)


# ── 页面路由 ──

@bp.route('/', defaults={'shelf_id': None})
@bp.route('/<int:shelf_id>')
def shelf_page(shelf_id):
    from ..services import shelf_service, book_service
    shelves = shelf_service.get_all_shelves()
    current_shelf = None
    books = []
    if shelf_id:
        current_shelf = shelf_service.get_shelf(shelf_id)
        if current_shelf:
            from ..models.book import Book
            from ..models.shelf import books_shelves_link
            book_query = Book.query.join(
                books_shelves_link, Book.id == books_shelves_link.c.book_id
            ).filter(books_shelves_link.c.shelf_id == shelf_id).order_by(
                books_shelves_link.c.added_at.desc()
            )
            books = [b.to_dict() for b in book_query.all()]
    return render_template('shelves.html', all_shelves=shelves, current_shelf=current_shelf, shelf_books=books)

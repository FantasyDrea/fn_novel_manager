import logging
from flask import Blueprint, jsonify, request, render_template, redirect, url_for, flash

logger = logging.getLogger(__name__)

bp = Blueprint('tags', __name__, url_prefix='/tags')


from ..utils.response_helpers import error_response as _error_response


@bp.route('/', methods=['GET'])
def tag_management_page():
    from ..services import tag_service
    tags = tag_service.get_all_tags()
    return render_template('tags.html', all_tags=tags)


@bp.route('/api', methods=['GET'])
def api_list_tags():
    from ..services import tag_service
    try:
        tags = tag_service.get_all_tags()
        return jsonify(tags)
    except Exception as e:
        return _error_response(str(e), 500)


@bp.route('/api', methods=['POST'])
def api_create_tag():
    from ..services import tag_service
    try:
        data = request.get_json() or {}
        name = data.get('name', '').strip()
        if not name:
            return _error_response('标签名不能为空')
        result = tag_service.create_tag(name)
        return jsonify(result), 201
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        return _error_response(str(e), 500)


@bp.route('/api/<int:tag_id>', methods=['PUT'])
def api_rename_tag(tag_id):
    from ..services import tag_service
    try:
        data = request.get_json() or {}
        name = data.get('name', '').strip()
        if not name:
            return _error_response('标签名不能为空')
        tag_service.rename_tag(tag_id, name)
        return jsonify({'message': '已重命名'})
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        return _error_response(str(e), 500)


@bp.route('/api/<int:tag_id>', methods=['DELETE'])
def api_delete_tag(tag_id):
    from ..services import tag_service
    try:
        tag_service.delete_tag(tag_id)
        return jsonify({'message': '已删除'})
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        return _error_response(str(e), 500)


@bp.route('/api/merge', methods=['POST'])
def api_merge_tags():
    from ..services import tag_service
    try:
        data = request.get_json() or {}
        source_id = data.get('source_id')
        target_id = data.get('target_id')
        if not source_id or not target_id:
            return _error_response('需要 source_id 和 target_id')
        tag_service.merge_tags(source_id, target_id)
        return jsonify({'message': '已合并'})
    except ValueError as e:
        return _error_response(str(e))
    except Exception as e:
        return _error_response(str(e), 500)

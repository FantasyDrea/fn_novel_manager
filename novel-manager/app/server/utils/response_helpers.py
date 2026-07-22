"""路由层通用响应工具。"""

from flask import jsonify


def error_response(message: str, status_code: int = 400):
    """构建统一的 JSON 错误响应。"""
    return jsonify({'error': message}), status_code

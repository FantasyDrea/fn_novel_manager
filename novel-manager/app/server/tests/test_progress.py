# -*- coding: utf-8 -*-
"""routes/progress.py 与 services/reading_service.py 端到端测试。

在隔离的 SQLite 数据库和 Flask 测试客户端中执行完整的进度保存-查询循环。
"""
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)
_APP_DIR = os.path.dirname(_SERVER_DIR)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import json  # noqa: E402

import pytest  # noqa: E402

from server.models import db, init_models  # noqa: E402


def _make_app(db_path):
    from flask import Flask
    from server.routes import progress
    from server.routes import main

    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["TESTING"] = True
    app.config["SECRET_KEY"] = "test-secret"
    db.init_app(app)
    app.register_blueprint(progress.bp)
    return app


@pytest.fixture
def progress_client(tmp_path):
    app = _make_app(str(tmp_path / "test.db"))
    with app.app_context():
        init_models()
        db.create_all()
    # 使用 test_client 直接测试路由行为
    return app.test_client()


class TestProgressApi:
    def test_save_new_progress(self, progress_client):
        """新建进度→返回 201"""
        resp = progress_client.post(
            "/api/reading/progress",
            data=json.dumps({
                "book_id": 1,
                "chapter_index": 5,
                "scroll_percent": 42.5,
            }),
            content_type="application/json",
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["book_id"] == 1
        assert data["chapter_index"] == 5
        assert data["scroll_percent"] == 42.5

    def test_update_existing_progress(self, progress_client):
        """更新已有进度→返回 200"""
        # 先创建
        progress_client.post(
            "/api/reading/progress",
            data=json.dumps({"book_id": 1, "chapter_index": 3, "scroll_percent": 10.0}),
            content_type="application/json",
        )
        # 再更新
        resp = progress_client.post(
            "/api/reading/progress",
            data=json.dumps({"book_id": 1, "chapter_index": 7, "scroll_percent": 88.0}),
            content_type="application/json",
        )
        assert resp.status_code == 200

    def test_get_nonexistent_progress_returns_404(self, progress_client):
        """查询不存在的进度→返回 404"""
        resp = progress_client.get("/api/reading/progress/99999")
        assert resp.status_code == 404

    def test_get_saved_progress(self, progress_client):
        """保存后查询→返回正确的进度数据"""
        progress_client.post(
            "/api/reading/progress",
            data=json.dumps({"book_id": 42, "chapter_index": 12, "scroll_percent": 55.5}),
            content_type="application/json",
        )
        resp = progress_client.get("/api/reading/progress/42")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["book_id"] == 42
        assert data["chapter_index"] == 12
        assert data["scroll_percent"] == 55.5

    def test_missing_book_id_returns_400(self, progress_client):
        """缺少必填字段 book_id→返回 400"""
        resp = progress_client.post(
            "/api/reading/progress",
            data=json.dumps({"chapter_index": 1, "scroll_percent": 0.0}),
            content_type="application/json",
        )
        assert resp.status_code == 400

    def test_invalid_chapter_index_returns_400(self, progress_client):
        """chapter_index < 1→返回 400"""
        resp = progress_client.post(
            "/api/reading/progress",
            data=json.dumps({"book_id": 1, "chapter_index": 0, "scroll_percent": 0.0}),
            content_type="application/json",
        )
        assert resp.status_code == 400

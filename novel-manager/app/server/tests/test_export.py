# -*- coding: utf-8 -*-
"""services/export_service.py 单元测试。

覆盖导出核心逻辑：EPUB 生成、TXT(ZIP) 生成、格式转换分发。
构建隔离的 SQLite 数据库，不依赖外部文件或完整应用上下文。
"""
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)
_APP_DIR = os.path.dirname(_SERVER_DIR)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import contextlib
import tempfile
from datetime import datetime, timezone

import pytest  # noqa: E402

from server.models import db, init_models  # noqa: E402
from server.models.book import Book  # noqa: E402
from server.models.chapter import Chapter  # noqa: E402


def _make_app(db_path):
    from flask import Flask
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["TESTING"] = True
    db.init_app(app)
    return app


@contextlib.contextmanager
def _app_context(db_path):
    app = _make_app(db_path)
    with app.app_context():
        init_models()
        db.create_all()
        try:
            yield app
        finally:
            db.session.rollback()
            db.engine.dispose()


def _make_book_with_chapters(chapter_count=3):
    book = Book(
        title="测试小说",
        sort="测试小说",
        author_sort="测试作者",
        source_format="TXT",
        word_count=1000,
        page_count=chapter_count,
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        last_modified=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
    )
    db.session.add(book)
    db.session.flush()

    for i in range(1, chapter_count + 1):
        chapter = Chapter(
            book_id=book.id,
            index_num=i,
            title=f"第{i}章",
            content=f"<p>第{i}章正文内容，测试用。</p>" * 20,
            word_count=400,
        )
        db.session.add(chapter)

    db.session.commit()
    return book


class TestExportToEpub:
    def test_creates_valid_file(self, tmp_path):
        with _app_context(str(tmp_path / "test.db")):
            from server.services import export_service
            book = _make_book_with_chapters()
            output = tmp_path / "test.epub"
            result = export_service.export_to_epub(book.id, str(output))
            assert result == str(output)
            assert output.exists()
            assert output.stat().st_size > 1000

    def test_raises_on_missing_book(self, tmp_path):
        with _app_context(str(tmp_path / "test.db")):
            from server.services import export_service
            with pytest.raises(ValueError, match="书籍不存在"):
                export_service.export_to_epub(99999, str(tmp_path / "nope.epub"))

    def test_raises_on_no_chapters(self, tmp_path):
        with _app_context(str(tmp_path / "test.db")):
            from server.services import export_service
            book = Book(
                title="空书", sort="空书", author_sort="未知",
                source_format="TXT",
            )
            db.session.add(book)
            db.session.flush()
            with pytest.raises(ValueError, match="没有章节"):
                export_service.export_to_epub(book.id, str(tmp_path / "empty.epub"))
            db.session.rollback()


class TestExportToTxt:
    def test_creates_valid_zip(self, tmp_path):
        with _app_context(str(tmp_path / "test.db")):
            from server.services import export_service
            book = _make_book_with_chapters()
            output = tmp_path / "test.zip"
            result = export_service.export_to_txt(book.id, str(output))
            assert result == str(output)
            assert output.exists()

            import zipfile
            with zipfile.ZipFile(output, "r") as zf:
                names = zf.namelist()
                assert any(n.endswith(".txt") for n in names)
                assert "metadata.json" in names


class TestConvertToFormat:
    def test_dispatches_to_epub(self, tmp_path):
        with _app_context(str(tmp_path / "test.db")):
            from server.services import export_service
            book = _make_book_with_chapters()
            output = tmp_path / "conv.epub"
            result = export_service.convert_to_format(book.id, "EPUB", str(output))
            assert result == str(output)
            assert output.exists()

    def test_dispatches_to_txt(self, tmp_path):
        with _app_context(str(tmp_path / "test.db")):
            from server.services import export_service
            book = _make_book_with_chapters()
            output = tmp_path / "conv.zip"
            result = export_service.convert_to_format(book.id, "TXT", str(output))
            assert result == str(output)
            assert output.exists()

    def test_raises_on_unsupported_format(self, tmp_path):
        with _app_context(str(tmp_path / "test.db")):
            from server.services import export_service
            with pytest.raises(ValueError, match="不支持的导出格式"):
                export_service.convert_to_format(1, "PDF", str(tmp_path / "nope.pdf"))

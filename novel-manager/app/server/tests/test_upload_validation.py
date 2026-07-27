# -*- coding: utf-8 -*-
"""文件上传校验的直接回归测试（AGENTS.md 第四节高风险区 #1）。

把「上传校验」从「改动即回退全量套件」升级为可直接回归的契约，覆盖两道闸门：

1. ``routes/books.py::_validate_upload_file`` —— 结构性校验：扩展名白名单、
   缺失扩展名、空文件、以及大小上限（``MAX_UPLOAD_SIZE``，与 config 的
   ``MAX_CONTENT_LENGTH`` 同为 100MB）。
2. ``services/upload_service.py::process_upload`` —— 基于 **python-magic** 的
   **真实内容类型（MIME）** 分发闸门：合法 .txt/.epub 放行，内容类型不受支持的
   文件（如把图片当书上传）被拒。
3. 两阶段上传（预览→确认/取消）——服务层 ``extract_metadata_only`` /
   ``confirm_upload`` 与路由层 ``POST /api/books/upload-preview`` /
   ``/upload-confirm`` / ``/upload-cancel`` 的成功与失败路径。

断言均基于被测函数的真实行为：真实调用 werkzeug ``secure_filename`` 与
python-magic ``magic.from_file``。为聚焦「校验/分发」本身，MIME 用例把真正落库的
``_process_txt`` / ``_process_epub`` 替换为哨兵，从而不触及数据库、ebooklib 等重逻辑。
"""
import io
import os
import zipfile

import pytest
from werkzeug.datastructures import FileStorage

from server.routes import books
from server.services import upload_service


# ── 辅助构造 ────────────────────────────────────────────────────────────────
def _upload(filename, data=b"hello novel"):
    """构造一个真实的 werkzeug ``FileStorage``（_validate_upload_file 的入参形态）。"""
    return FileStorage(stream=io.BytesIO(data), filename=filename)


class _SizedUpload:
    """``_validate_upload_file`` 仅使用 filename / seek / tell 三个接口。

    用它模拟「任意大小」的上传而无需真的分配内存——从而可直接对照真实的
    ``MAX_UPLOAD_SIZE`` 常量覆盖「超过上限」分支，而不占用 100MB 内存。
    """

    def __init__(self, filename, size):
        self.filename = filename
        self._size = int(size)
        self._pos = 0

    def seek(self, offset, whence=0):
        self._pos = self._size if whence == os.SEEK_END else int(offset)

    def tell(self):
        return self._pos


def _write_minimal_epub(path):
    """写出一个能被 python-magic 识别为 ``application/epub+zip`` 的最小 EPUB。

    关键：首个成员必须是「未压缩存储」的 ``mimetype``，内容为 application/epub+zip。
    """
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", "<container/>")


# ── routes/books.py::_validate_upload_file —— 结构性校验 ──────────────────────
class TestValidateUploadFile:
    def test_accepts_txt(self):
        assert books._validate_upload_file(_upload("novel.txt")) is None

    def test_accepts_epub(self):
        assert books._validate_upload_file(_upload("book.epub")) is None

    def test_rejects_non_whitelisted_extension(self):
        # 白名单外的扩展名（.exe）必须被拒，并在报错中点明该扩展名
        err = books._validate_upload_file(_upload("malware.exe"))
        assert err is not None
        assert ".exe" in err

    def test_rejects_missing_extension(self):
        # 无扩展名文件不在白名单内，必须被拒（不得进入后续入库处理）
        err = books._validate_upload_file(_upload("README"))
        assert err is not None

    def test_rejects_file_exceeding_max_size(self):
        # 超过上限：用替身模拟超大文件，直接对照真实的 MAX_UPLOAD_SIZE（100MB）常量
        oversized = _SizedUpload("big.txt", books.MAX_UPLOAD_SIZE + 1)
        err = books._validate_upload_file(oversized)
        assert err is not None
        assert "过大" in err

    def test_accepts_file_at_size_limit(self):
        # 边界：恰好等于上限（file_size > MAX 才拒绝）应放行
        at_limit = _SizedUpload("edge.txt", books.MAX_UPLOAD_SIZE)
        assert books._validate_upload_file(at_limit) is None

    def test_rejects_empty_file(self):
        err = books._validate_upload_file(_upload("empty.txt", b""))
        assert err is not None
        assert "空" in err

    def test_rejects_missing_file(self):
        assert books._validate_upload_file(None) is not None


# ── services/upload_service.py::process_upload —— python-magic MIME 闸门 ──────
class TestProcessUploadMimeValidation:
    @pytest.fixture(autouse=True)
    def _isolate_processors(self, monkeypatch):
        """隔离出「MIME 分发闸门」本身。

        把真正落库的 ``_process_txt`` / ``_process_epub`` 换成哨兵，使断言只聚焦
        python-magic 的类型判定与「放行 / 拒绝」分支，不触及数据库、ebooklib 等重逻辑。
        """
        self.calls = []
        monkeypatch.setattr(
            upload_service, "_process_txt", lambda *a, **k: (self.calls.append("txt"), 111)[1]
        )
        monkeypatch.setattr(
            upload_service, "_process_epub", lambda *a, **k: (self.calls.append("epub"), 222)[1]
        )

    def test_real_txt_is_accepted(self, tmp_path):
        p = tmp_path / "novel.txt"
        p.write_text("第一章 起源\n" + "正文内容。" * 50, encoding="utf-8")
        assert upload_service.process_upload(str(p), "novel.txt") == 111
        assert self.calls == ["txt"]

    def test_real_epub_is_accepted(self, tmp_path):
        p = tmp_path / "book.epub"
        _write_minimal_epub(str(p))
        assert upload_service.process_upload(str(p), "book.epub") == 222
        assert self.calls == ["epub"]

    def test_extensionless_text_dispatched_by_real_mime(self, tmp_path):
        # 没有扩展名时完全依据 python-magic 的真实 MIME 放行（此处判定为 text/plain）
        p = tmp_path / "plain_novel"
        p.write_text("A plain text novel without any extension.\n" * 30, encoding="utf-8")
        assert upload_service.process_upload(str(p), "plain_novel") == 111
        assert self.calls == ["txt"]

    def test_forged_unsupported_type_is_rejected(self, tmp_path):
        # 内容真实类型为 image/gif（python-magic 判定），既非纯文本也非 EPUB：
        # 不受支持的内容类型必须被拒，且不得调用任何入库处理器。
        p = tmp_path / "cover.gif"
        p.write_bytes(b"GIF89a\x01\x00\x01\x00\x00\x00\x00;")
        with pytest.raises(ValueError) as excinfo:
            upload_service.process_upload(str(p), "cover.gif")
        assert "不支持" in str(excinfo.value)
        assert self.calls == []


# ── 两阶段上传：服务层 extract_metadata_only / confirm_upload ──────────────────
class TestExtractMetadataOnly:
    """第一阶段：仅提取元数据，不创建 Book、不写章节。"""

    def test_txt_metadata_success(self, tmp_path):
        p = tmp_path / "我的小说.txt"
        p.write_text("第一章 起源\n" + "正文内容。" * 50, encoding="utf-8")
        meta = upload_service.extract_metadata_only(str(p), "我的小说.txt")
        assert meta["title"] == "我的小说"
        assert meta["source_format"] == "TXT"
        assert meta["temp_path"] == str(p)
        assert meta["file_size"] == os.path.getsize(str(p))

    def test_unsupported_type_is_rejected(self, tmp_path):
        # 与 process_upload 同一 MIME 闸门：图片内容既非纯文本也非 EPUB，必须被拒
        p = tmp_path / "cover.gif"
        p.write_bytes(b"GIF89a\x01\x00\x01\x00\x00\x00\x00;")
        with pytest.raises(ValueError) as excinfo:
            upload_service.extract_metadata_only(str(p), "cover.gif")
        assert "不支持" in str(excinfo.value)

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            upload_service.extract_metadata_only(str(tmp_path / "ghost.txt"), "ghost.txt")


@pytest.fixture
def api_app(tmp_path, monkeypatch):
    """注册 books 蓝图的最小 Flask 应用 + 隔离 SQLite / uploads / library。

    同时把 upload_service.LIBRARY_FOLDER 指向临时目录，使 confirm_upload 的
    真实落库（复制文件到库路径）不触碰仓库或本机数据。
    """
    from flask import Flask
    from server.models import db, init_models

    library_dir = tmp_path / "library"
    library_dir.mkdir()
    monkeypatch.setattr(upload_service, "LIBRARY_FOLDER", str(library_dir))

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()

    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{tmp_path / 'test.db'}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["TESTING"] = True
    app.config["SECRET_KEY"] = "test-secret"
    app.config["UPLOAD_FOLDER"] = str(upload_dir)
    db.init_app(app)
    app.register_blueprint(books.bp)
    with app.app_context():
        init_models()
        db.create_all()
        yield app


@pytest.fixture
def api_client(api_app):
    return api_app.test_client()


class TestConfirmUploadService:
    """第二阶段：用户确认元数据后的真实落库（TXT 全流程）。"""

    def test_confirm_txt_success(self, api_app, tmp_path):
        from server.models import db
        from server.models.book import Book

        src = tmp_path / "uploads" / "确认小说.txt"
        src.write_text("第一章 开端\n内容甲。\n第二章 发展\n内容乙。\n", encoding="utf-8")
        meta = upload_service.extract_metadata_only(str(src), "确认小说.txt")

        book_id = upload_service.confirm_upload(meta)

        book = db.session.get(Book, book_id)
        assert book is not None
        assert book.title == "确认小说"
        assert book.page_count >= 1  # 章节确已拆分入库

    def test_confirm_missing_temp_file_raises(self, api_app, tmp_path):
        meta = {
            "title": "幽灵书",
            "source_format": "TXT",
            "filename": "ghost.txt",
            "temp_path": str(tmp_path / "uploads" / "ghost.txt"),
        }
        with pytest.raises(FileNotFoundError):
            upload_service.confirm_upload(meta)


# ── 两阶段上传：路由层 /upload-preview /upload-confirm /upload-cancel ──────────
class TestUploadPreviewEndpoint:
    def test_preview_txt_success(self, api_client):
        # 注：纯中文文件名会被 secure_filename 剥光而在白名单阶段被拒（现有行为），
        # 此处用 ASCII 文件名聚焦端点契约本身。
        resp = api_client.post(
            "/api/books/upload-preview",
            data={"file": (io.BytesIO(("第一章 起源\n" + "正文。" * 50).encode("utf-8")), "preview_novel.txt")},
            content_type="multipart/form-data",
        )
        assert resp.status_code == 200
        meta = resp.get_json()["metadata"]
        assert meta["title"] == "preview_novel"
        # 确认阶段依赖的临时文件引用必须真实存在于磁盘
        assert os.path.isfile(meta["preview_temp_path"])

    def test_preview_missing_file_field_returns_400(self, api_client):
        resp = api_client.post("/api/books/upload-preview", data={})
        assert resp.status_code == 400

    def test_preview_rejected_extension_returns_400(self, api_client):
        # _validate_upload_file 白名单在元数据提取之前拦截
        resp = api_client.post(
            "/api/books/upload-preview",
            data={"file": (io.BytesIO(b"MZ..."), "malware.exe")},
            content_type="multipart/form-data",
        )
        assert resp.status_code == 400


class TestUploadConfirmEndpoint:
    def test_confirm_success_creates_book(self, api_client, api_app, tmp_path):
        # 走真实两阶段流程：先落临时文件并提取元数据，再确认入库
        src = tmp_path / "uploads" / "接口确认小说.txt"
        src.write_text("第一章 开端\n内容甲。\n第二章 发展\n内容乙。\n", encoding="utf-8")
        meta = upload_service.extract_metadata_only(str(src), "接口确认小说.txt")
        meta["preview_temp_path"] = meta.pop("temp_path")  # 路由契约要求此键

        resp = api_client.post("/api/books/upload-confirm", json={"metadata": meta})
        assert resp.status_code == 201
        assert isinstance(resp.get_json()["book_id"], int)

    def test_confirm_non_json_body_returns_400(self, api_client):
        resp = api_client.post(
            "/api/books/upload-confirm", data="not json", content_type="text/plain"
        )
        assert resp.status_code == 400

    def test_confirm_missing_temp_path_returns_400(self, api_client):
        resp = api_client.post("/api/books/upload-confirm", json={"metadata": {"title": "x"}})
        assert resp.status_code == 400


class TestUploadCancelEndpoint:
    def test_cancel_removes_temp_file(self, api_client, tmp_path):
        temp = tmp_path / "uploads" / "preview_cancel.txt"
        temp.write_text("pending", encoding="utf-8")
        resp = api_client.post("/api/books/upload-cancel", json={"temp_path": str(temp)})
        assert resp.status_code == 200
        assert not temp.exists()

    def test_cancel_nonexistent_path_is_idempotent(self, api_client, tmp_path):
        # 取消契约是幂等的：临时文件已不存在也返回 200
        resp = api_client.post(
            "/api/books/upload-cancel", json={"temp_path": str(tmp_path / "gone.txt")}
        )
        assert resp.status_code == 200

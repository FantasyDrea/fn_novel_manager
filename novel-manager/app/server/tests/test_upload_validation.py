# -*- coding: utf-8 -*-
"""文件上传校验的直接回归测试（AGENTS.md 第四节高风险区 #1）。

把「上传校验」从「改动即回退全量套件」升级为可直接回归的契约，覆盖两道闸门：

1. ``routes/books.py::_validate_upload_file`` —— 结构性校验：扩展名白名单、
   缺失扩展名、空文件、以及大小上限（``MAX_UPLOAD_SIZE``，与 config 的
   ``MAX_CONTENT_LENGTH`` 同为 100MB）。
2. ``services/upload_service.py::process_upload`` —— 基于 **python-magic** 的
   **真实内容类型（MIME）** 分发闸门：合法 .txt/.epub 放行，内容类型不受支持的
   文件（如把图片当书上传）被拒。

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

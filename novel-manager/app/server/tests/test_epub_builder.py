# -*- coding: utf-8 -*-
"""导出高风险区单元测试：EPUB 组装 + 临时文件清理。

- utils/epub_builder.py：用轻量 stub 对象充当 Book / Chapter / Author 模型，
  验证 EPUB 组装结果的结构：条目集合、TOC、spine、元数据回退，以及空章节 /
  缺失封面的异常。断言基于实测。
- 导出临时文件清理直接回归（AGENTS.md 第四节 #2）：
  app.py::_cleanup_stale_exports（>1h 的 export_* 被删、未过期文件保留）与
  routes/export.py::_cleanup_file（删除已存在文件、缺失文件不报错）。
  services/export_service.py 改动经检查路由映射到本用例（见 scripts/check_routing.py）。
"""
import os
import time

import pytest

from server.app import _cleanup_stale_exports
from server.routes.export import _cleanup_file
from server.utils.epub_builder import build_epub


class _Author:
    def __init__(self, name):
        self.name = name


class _Book:
    """最小 Book stub。"""

    def __init__(self, uuid="uuid-123", title="测试书", language="zh-CN",
                 authors=None, author_sort=None, description="简介",
                 pubdate="2024-01-01"):
        self.uuid = uuid
        self.title = title
        self.language = language
        self.authors = authors if authors is not None else [_Author("作者甲")]
        self.author_sort = author_sort
        self.description = description
        self.pubdate = pubdate


class _Chapter:
    def __init__(self, index_num, title, content):
        self.index_num = index_num
        self.title = title
        self.content = content


def _item_names(book):
    return {getattr(i, "file_name", None) for i in book.get_items()}


class TestBuildEpubBasic:
    def test_metadata_and_structure(self):
        book = build_epub(_Book(), [
            _Chapter(1, "第一章 开端", "<p>正文一</p>"),
            _Chapter(2, "第二章 发展", "<p>正文二</p>"),
        ])

        assert book.title == "测试书"
        assert _item_names(book) == {
            "ch_0001.xhtml",
            "ch_0002.xhtml",
            "nav.xhtml",
            "style/default.css",
            "toc.ncx",
        }
        assert [t.title for t in book.toc] == ["第一章 开端", "第二章 发展"]
        # spine = nav + 2 章
        assert len(book.spine) == 3

    def test_missing_title_falls_back_to_untitled(self):
        book = build_epub(
            _Book(title="", language="", authors=[], author_sort="排序作者"),
            [_Chapter(1, "", "")],
        )
        assert book.title == "Untitled"
        assert book.language == "zh-CN"


class TestBuildEpubCover:
    def test_cover_adds_image_and_cover_page(self, tmp_path):
        cover = tmp_path / "cover.png"
        cover.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)

        book = build_epub(_Book(authors=[]), [_Chapter(1, "c", "<p>x</p>")],
                          cover_path=str(cover))

        names = _item_names(book)
        assert "images/cover.png" in names
        assert "cover.xhtml" in names
        # spine = nav + 封面页 + 1 章
        assert len(book.spine) == 3


class TestBuildEpubErrors:
    def test_empty_chapters_raise_value_error(self):
        with pytest.raises(ValueError):
            build_epub(_Book(), [])

    def test_missing_cover_raises_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            build_epub(_Book(), [_Chapter(1, "x", "y")],
                       cover_path="C:/nonexistent/none.jpg")


class TestCleanupStaleExports:
    """app.py::_cleanup_stale_exports —— 启动时清理残留导出临时文件（>1h）。

    仅清理匹配 ``export_*`` 且修改时间早于 1 小时的文件；未过期文件与非导出
    文件均保留——这是「导出临时文件不会无限堆积、又不误删他人文件」的边界。
    """

    def test_stale_export_is_removed(self, tmp_path):
        stale = tmp_path / "export_stale.epub"
        stale.write_bytes(b"stale")
        # 修改时间回拨 2 小时，越过 1 小时清理阈值
        old = time.time() - 7200
        os.utime(stale, (old, old))
        assert stale.exists()  # 判别力：确认删除确实发生

        _cleanup_stale_exports(str(tmp_path))

        assert not stale.exists()

    def test_fresh_export_is_retained(self, tmp_path):
        fresh = tmp_path / "export_fresh.zip"
        fresh.write_bytes(b"fresh")
        # 修改时间为 1 分钟前，远未过期
        recent = time.time() - 60
        os.utime(fresh, (recent, recent))

        _cleanup_stale_exports(str(tmp_path))

        assert fresh.exists()

    def test_non_export_file_is_untouched(self, tmp_path):
        # 即便同样陈旧，不匹配 export_* 的文件也不得被清理（pattern 作用域守卫）
        keep = tmp_path / "keep_me.txt"
        keep.write_bytes(b"keep")
        old = time.time() - 7200
        os.utime(keep, (old, old))

        _cleanup_stale_exports(str(tmp_path))

        assert keep.exists()


class TestCleanupFile:
    """routes/export.py::_cleanup_file —— 单个导出临时文件的幂等清理。"""

    def test_existing_file_is_removed(self, tmp_path):
        target = tmp_path / "export_abc.epub"
        target.write_bytes(b"data")
        assert target.exists()  # 判别力：确认删除确实发生

        _cleanup_file(str(target))

        assert not target.exists()

    def test_missing_file_is_noop(self, tmp_path):
        missing = tmp_path / "does_not_exist.epub"
        assert not missing.exists()

        # 文件不存在时必须静默返回，不得抛异常
        _cleanup_file(str(missing))

        assert not missing.exists()

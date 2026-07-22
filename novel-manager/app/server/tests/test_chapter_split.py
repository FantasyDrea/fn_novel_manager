# -*- coding: utf-8 -*-
"""services/upload_service.py 章节切分逻辑单元测试。

_split_text_into_chapters 是最高风险的纯逻辑之一（正则匹配 + 前导文本丢弃 +
无结构回退）。这里锁定其真实行为；断言基于实测输出。
"""
from server.services.upload_service import (
    _split_text_into_chapters,
    _generate_chapter_title,
)


class TestSplitTextIntoChapters:
    def test_splits_two_numbered_chapters(self):
        result = _split_text_into_chapters(
            "第一章 起源\n正文内容一\n第二章 发展\n正文内容二"
        )
        assert [(c["title"], c["content"], c["word_count"]) for c in result] == [
            ("第一章 起源", "正文内容一", 5),
            ("第二章 发展", "正文内容二", 5),
        ]

    def test_no_header_becomes_single_chapter(self):
        result = _split_text_into_chapters("就是一段没有任何章节标题的普通文本内容")
        assert len(result) == 1
        assert result[0]["title"] == "第1章"
        assert result[0]["content"] == "就是一段没有任何章节标题的普通文本内容"

    def test_preface_before_first_header_is_discarded(self):
        result = _split_text_into_chapters("书名导语应被丢弃\n第一章 开始\n真正的正文")
        assert len(result) == 1
        assert result[0]["title"] == "第一章 开始"
        assert result[0]["content"] == "真正的正文"

    def test_markdown_heading_strips_hash_prefix(self):
        result = _split_text_into_chapters("# 序幕标题\n开篇内容")
        assert len(result) == 1
        assert result[0]["title"] == "序幕标题"
        assert result[0]["content"] == "开篇内容"

    def test_empty_text_yields_no_chapters(self):
        assert _split_text_into_chapters("") == []


class TestGenerateChapterTitle:
    def test_uses_trimmed_raw_title(self):
        assert _generate_chapter_title(3, "  第三章 名字  ") == "第三章 名字"

    def test_none_falls_back_to_index(self):
        assert _generate_chapter_title(5, None) == "第5章"

    def test_blank_falls_back_to_index(self):
        assert _generate_chapter_title(7, "   ") == "第7章"

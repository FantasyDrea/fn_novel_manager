# -*- coding: utf-8 -*-
"""utils/ad_filter.py 单元测试。

覆盖：URL/关键词/纯符号行过滤、空行合并、mild 与 aggressive 的差异、
章节内去重，以及跨章节可疑重复检测。断言基于实测行为。
"""
from server.utils.ad_filter import (
    filter_ad_content,
    filter_chapter_content,
    detect_suspicious_content,
)


class TestFilterAdContent:
    def test_removes_url_line(self):
        text = "正文第一句\nwww.spam.com 快来\n正文第二句"
        assert filter_ad_content(text) == "正文第一句\n正文第二句"

    def test_removes_keyword_line(self):
        assert filter_ad_content("请收藏本站\n真正的内容在这里啊") == "真正的内容在这里啊"

    def test_removes_pure_symbol_line(self):
        assert filter_ad_content("正文\n======\n更多正文内容") == "正文\n更多正文内容"

    def test_empty_input_unchanged(self):
        assert filter_ad_content("") == ""

    def test_merges_consecutive_blank_lines(self):
        assert filter_ad_content("a\n\n\n\nb") == "a\n\nb"

    def test_mild_keeps_tip_line(self):
        text = "正文一句话内容\n提示：请无视这一行"
        assert filter_ad_content(text, mode="mild") == text

    def test_aggressive_drops_tip_line(self):
        text = "正文一句话内容\n提示：请无视这一行"
        assert filter_ad_content(text, mode="aggressive") == "正文一句话内容"


class TestFilterChapterContent:
    def test_deduplicates_repeated_paragraphs(self):
        text = "这是重复的一段话内容\n这是重复的一段话内容\n另外一段独立内容"
        assert filter_chapter_content(text) == "这是重复的一段话内容\n\n另外一段独立内容"

    def test_empty_input_unchanged(self):
        assert filter_chapter_content("") == ""


class TestDetectSuspiciousContent:
    def test_detects_repeated_tail_line_across_chapters(self):
        chapters = [
            {"content": "正文A\n关注公众号获取更多章节"},
            {"content": "正文B\n关注公众号获取更多章节"},
            {"content": "正文C\n独一无二的结尾句子内容"},
        ]
        result = detect_suspicious_content(chapters)
        assert result == [
            {
                "suspicious_line": "关注公众号获取更多章节",
                "chapters": [1, 2],
                "occurrence_count": 2,
            }
        ]

    def test_returns_empty_when_fewer_than_three_chapters(self):
        assert detect_suspicious_content([{"content": "x"}, {"content": "y"}]) == []

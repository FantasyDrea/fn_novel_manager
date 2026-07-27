# -*- coding: utf-8 -*-
"""utils/text_utils.py 单元测试。

断言全部基于函数的真实输出（已实测），用于锁定现有行为，不改动业务逻辑。
"""
from server.utils.text_utils import (
    strip_html_tags,
    text_to_html,
    count_words,
    sanitize_filename,
    sanitize_chinese_filename,
    sanitize_html,
    _basic_sanitize_html,
)


class TestStripHtmlTags:
    def test_removes_tags_and_keeps_text(self):
        assert strip_html_tags("<p>第一章</p>") == "第一章"

    def test_multiple_tags_concatenate_text(self):
        assert strip_html_tags('<div class="ad">广告</div><p>正文</p>') == "广告正文"

    def test_unescapes_entities_after_stripping(self):
        # '&amp;lt;' 一次反转义 → '&lt;'
        assert strip_html_tags("&amp;lt;") == "&lt;"

    def test_empty_input_returns_empty(self):
        assert strip_html_tags("") == ""


class TestTextToHtml:
    def test_lines_become_paragraphs(self):
        assert text_to_html("第一章\n内容开始") == "<p>第一章</p>\n<p>内容开始</p>"

    def test_special_chars_are_escaped(self):
        assert text_to_html("a<b>&c") == "<p>a&lt;b&gt;&amp;c</p>"

    def test_empty_lines_skipped_by_default(self):
        assert text_to_html("l1\n\nl2") == "<p>l1</p>\n<p>l2</p>"

    def test_empty_lines_wrapped_when_requested(self):
        assert text_to_html("l1\n\nl2", wrap_empty_lines=True) == (
            "<p>l1</p>\n<p><br></p>\n<p>l2</p>"
        )

    def test_empty_input_returns_empty(self):
        assert text_to_html("") == ""


class TestCountWords:
    def test_mixed_chinese_and_english(self):
        # '你好'=2 汉字 + 'world'=1 英文词
        assert count_words("你好 world") == 3

    def test_digits_not_counted_letters_and_cjk_counted(self):
        # 'Chapter'=1 词，'1' 不计，'开始了'=3 字 → 4
        assert count_words("Chapter 1 开始了") == 4

    def test_repeated_english_words_counted_separately(self):
        assert count_words("hello, hello!") == 2

    def test_empty_input_is_zero(self):
        assert count_words("") == 0


class TestSanitizeFilename:
    def test_removes_illegal_chars_without_replacement(self):
        # 冒号(NFKD 后为 ASCII ':')与 '?' 被删除，而非替换
        assert sanitize_filename("第一章：启程?") == "第一章启程"

    def test_slash_removed_and_whitespace_trimmed(self):
        assert sanitize_filename("  hello/world  ") == "helloworld"

    def test_empty_falls_back_to_untitled(self):
        assert sanitize_filename("") == "untitled"

    def test_all_illegal_falls_back_to_untitled(self):
        assert sanitize_filename("***") == "untitled"


class TestSanitizeChineseFilename:
    def test_keeps_chinese_and_fullwidth_colon(self):
        assert sanitize_chinese_filename("三体：黑暗森林") == "三体：黑暗森林"

    def test_replaces_illegal_with_underscore(self):
        assert sanitize_chinese_filename("hello/world?") == "hello_world"

    def test_collapses_whitespace_to_single_space(self):
        assert sanitize_chinese_filename("a   b") == "a b"

    def test_strips_leading_trailing_underscores(self):
        assert sanitize_chinese_filename("__x__") == "x"

    def test_truncates_to_max_length(self):
        assert sanitize_chinese_filename("长" * 90, max_length=10) == "长" * 10

    def test_empty_falls_back_to_untitled(self):
        assert sanitize_chinese_filename("") == "untitled"


class TestSanitizeHtml:
    def test_unsafe_tag_replaced_by_its_text(self):
        assert sanitize_html("<p>ok</p><script>alert(1)</script>") == "<p>ok</p>alert(1)"

    def test_event_handler_attribute_removed(self):
        assert sanitize_html('<p onclick="x()">hi</p>') == "<p>hi</p>"

    def test_javascript_href_removed(self):
        assert sanitize_html('<a href="javascript:alert(1)">x</a>') == "<a>x</a>"

    def test_safe_href_and_title_kept_unknown_attr_dropped(self):
        out = sanitize_html('<a href="https://e.com" title="t" rel="x">x</a>')
        assert 'href="https://e.com"' in out
        assert 'title="t"' in out
        assert "rel=" not in out

    def test_basic_fallback_strips_script_block(self):
        assert _basic_sanitize_html("<p>ok</p><script>alert(1)</script>") == "<p>ok</p>"

    def test_removes_iframe_and_object_tags(self):
        """危险标签（iframe/object/embed）应被移除"""
        result = sanitize_html('<p>ok</p><iframe src="evil.com"></iframe>')
        assert "iframe" not in result
        assert "ok" in result

    def test_preserves_safe_inline_tags(self):
        """安全内联标签（b/i/em/strong）应保留"""
        result = sanitize_html("<p><b>bold</b> and <i>italic</i></p>")
        assert "<b>bold</b>" in result
        assert "<i>italic</i>" in result

    def test_strips_onclick_and_onload_attributes(self):
        """on* 事件属性应被移除"""
        result = sanitize_html('<div onclick="alert(1)" onload="do()">x</div>')
        assert "onclick" not in result
        assert "onload" not in result
        assert "x" in result

    def test_empty_input_returns_empty(self):
        assert sanitize_html("") == ""
        assert sanitize_html(None) == ""

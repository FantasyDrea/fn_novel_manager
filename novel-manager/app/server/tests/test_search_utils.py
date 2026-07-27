# -*- coding: utf-8 -*-
"""utils/search_utils.py 单元测试。

覆盖搜索增强：关键词拆分、拼音扩展、同义词扩展、搜索词元组（AND/OR 逻辑）。
"""
import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)
_APP_DIR = os.path.dirname(_SERVER_DIR)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from server.utils.search_utils import (  # noqa: E402
    build_search_terms,
    build_search_term_groups,
    apply_search_filter,
    _to_pinyin_lazy,
    _expand_synonyms,
)


class TestBuildSearchTerms:
    def test_splits_by_whitespace_and_comma(self):
        terms = build_search_terms("遮天 玄幻")
        assert "遮天" in terms
        assert "玄幻" in terms

    def test_splits_by_chinese_delimiters(self):
        terms = build_search_terms("遮天，斗破；凡人")
        assert "遮天" in terms
        assert "斗破" in terms
        assert "凡人" in terms

    def test_skips_empty_and_long_tokens(self):
        terms = build_search_terms("   ok   " + "x" * 60)
        assert "ok" in terms
        # 超过 50 字符的关键词应被丢弃
        assert not any(len(t) > 50 for t in terms)

    def test_deduplicates_tokens(self):
        terms = build_search_terms("遮天 遮天")
        assert terms.count("遮天") == 1


class TestPinyinExpansion:
    def test_chinese_word_generates_pinyin(self):
        """含中文的词应生成拼音扩展"""
        terms = build_search_terms("测试")
        # 应包含原始词 + 拼音相关扩展
        assert "测试" in terms
        assert any(t != "测试" and len(t) > 1 for t in terms)

    def test_english_word_no_pinyin_expansion(self):
        """纯英文词不应生成拼音扩展"""
        terms = build_search_terms("hello")
        assert terms == ["hello"]


class TestSynonymExpansion:
    def test_known_keyword_expands(self):
        expanded = _expand_synonyms("完结")
        assert "完本" in expanded
        assert "已完结" in expanded

    def test_unknown_keyword_unchanged(self):
        assert _expand_synonyms("未知词") == "未知词"


class TestSearchTermGroups:
    def test_multi_keyword_and_or_logic(self):
        """每组内 OR（任一命中），组间 AND（全部命中）"""
        groups = build_search_term_groups("天 神")
        assert len(groups) >= 2
        assert "天" in groups[0]
        assert "神" in groups[1]

    def test_skip_single_char_pinyin_in_groups(self):
        """单字关键词组中跳过 <2 字符的拼音首字母"""
        groups = build_search_term_groups("天")
        assert len(groups) == 1
        # 组内不应包含 "t"（单字符拼音首字母太宽泛）
        assert all(len(t) >= 2 for t in groups[0][1:] if t)

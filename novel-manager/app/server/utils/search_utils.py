# utils/search_utils.py — 搜索增强：多字段、多关键词、拼音模糊匹配
"""为书籍搜索提供多关键词拆分、拼音匹配和同义词扩展支持。"""

import re


def _to_pinyin_lazy(s: str) -> str:
    """将中文转为小写拼音首字母 + 全拼，用于 LIKE 模糊匹配。

    Lazily imports pypinyin 以避免在没有 pypinyin 时崩溃。
    转换示例: \"遮天\" -> \"zt zhetian\"
    """
    try:
        from pypinyin import lazy_pinyin, Style
        initials = ''.join(filter(str.isalpha, ''.join(lazy_pinyin(s, style=Style.FIRST_LETTER))))
        full = ''.join(lazy_pinyin(s, style=Style.NORMAL))
        return (initials + ' ' + full).lower().strip()
    except ImportError:
        return s.lower()


# ─── 简单同义词映射（用户可后续扩展） ───
SYNONYMS = {
    '完结': '完本 已完结 已完本 大结局',
    '连载': '连载中 更新中 未完结',
    '断更': '太监 弃坑 暂停更新',
    '玄幻': '仙侠 奇幻 异界',
    '都市': '现代 现实 职场',
}


def _expand_synonyms(keyword: str) -> str:
    """如果关键词命中同义词表，返回关键词 + 扩展词（空格分隔）。"""
    extra = SYNONYMS.get(keyword, '')
    if extra:
        return f'{keyword} {extra}'
    return keyword


def build_search_terms(query_str: str) -> list[str]:
    """将用户搜索字符串拆分为多个搜索词元。

    拆分规则:
      - 按空格 / 逗号 / 顿号 / 分号 拆分
      - 每个词元生成原始词 + 拼音 + 同义词扩展

    Returns:
        用于 SQL LIKE 的搜索词元列表（已去除空白和重复）。
    """
    raw = re.split(r'[\s,，、;；]+', query_str.strip())
    tokens = []
    seen = set()
    for kw in raw:
        kw = kw.strip()
        if not kw or len(kw) > 50:  # 忽略空词和过长词
            continue
        # 原始词
        if kw not in seen:
            tokens.append(kw)
            seen.add(kw)
        # 拼音扩展（仅对含中文的词做）
        if re.search(r'[\u4e00-\u9fff]', kw):
            pinyin_term = _to_pinyin_lazy(kw)
            if pinyin_term and pinyin_term != kw.lower():
                for p in pinyin_term.split():
                    if p and p not in seen:
                        tokens.append(p)
                        seen.add(p)
        # 同义词扩展
        expanded = _expand_synonyms(kw)
        if expanded != kw:
            for w in expanded.split():
                if w and w not in seen:
                    tokens.append(w)
                    seen.add(w)
    return tokens


def build_search_term_groups(query_str: str) -> list[list[str]]:
    """将用户搜索字符串拆分为多个关键词组，每组包含原始词 + 拼音 + 同义词。

    拆分规则:
      - 按空格 / 逗号 / 顿号 / 分号 拆分为独立关键词
      - 每个关键词扩展为: [原始词, 拼音首字母, 全拼, 同义词...]
      - 组内是 OR 关系（任一形式命中即可），组间是 AND 关系（所有关键词都要命中）

    Returns:
        二维列表，例如 [['天', 't', 'tian'], ['神']]
    """
    raw = re.split(r'[\s,，、;；]+', query_str.strip())
    groups = []
    seen_groups = set()
    for kw in raw:
        kw = kw.strip()
        if not kw or len(kw) > 50:
            continue
        if kw in seen_groups:
            continue
        seen_groups.add(kw)

        group = [kw]  # 原始词排第一
        seen_in_group = {kw}

        # 拼音扩展（仅对含中文的词做）
        if re.search(r'[\u4e00-\u9fff]', kw):
            pinyin_str = _to_pinyin_lazy(kw)
            for p in pinyin_str.split():
                # 跳过单字符拼音首字母（如"天"→"t"），太宽泛会匹配到无关内容
                if p and len(p) >= 2 and p not in seen_in_group:
                    group.append(p)
                    seen_in_group.add(p)

        # 同义词扩展
        expanded = _expand_synonyms(kw)
        if expanded != kw:
            for w in expanded.split():
                if w and w not in seen_in_group:
                    group.append(w)
                    seen_in_group.add(w)

        groups.append(group)
    return groups


def apply_search_filter(query, query_str: str, fields: set):
    """根据用户选择的字段对查询应用搜索条件。

    搜索逻辑:
      - 每个输入关键词生成一组匹配词（原始词 + 拼音 + 同义词）
      - 同一组内的匹配词用 OR 连接（任一命中即可）
      - 不同组之间用 AND 连接（所有关键词都要命中）
      - 跨字段（书名/作者/简介/系列）之间用 OR 连接

    Args:
        query: SQLAlchemy query 对象
        query_str: 用户输入的原始搜索字符串
        fields: 启用的搜索字段集合

    Returns:
        应用过滤后的 query 对象
    """
    if not query_str or not fields:
        return query

    groups = build_search_term_groups(query_str)
    if not groups:
        return query

    from sqlalchemy import or_, and_
    from ..models.book import Book, Author, Series, BooksSeriesLink, books_authors_link

    # 每个关键词组生成一个 AND 子条件
    group_conditions = []
    for group in groups:
        # 组内所有词元用 OR 连接
        token_conditions = []
        for token in group:
            pattern = f'%{token}%'
            field_conditions = []
            if 'title' in fields:
                field_conditions.append(Book.title.like(pattern))
            if 'description' in fields:
                field_conditions.append(Book.description.like(pattern))
            if 'author' in fields:
                field_conditions.append(
                    Book.id.in_(
                        Author.query
                        .join(books_authors_link, books_authors_link.c.author == Author.id)
                        .filter(Author.name.like(pattern))
                        .with_entities(books_authors_link.c.book)
                    )
                )
            if 'series' in fields:
                field_conditions.append(
                    Book.id.in_(
                        Series.query
                        .join(BooksSeriesLink, BooksSeriesLink.series_id == Series.id)
                        .filter(Series.name.like(pattern))
                        .with_entities(BooksSeriesLink.book_id)
                    )
                )
            if field_conditions:
                token_conditions.append(or_(*field_conditions))
        if token_conditions:
            # 组内 OR：任一形式命中即可
            group_conditions.append(or_(*token_conditions))

    if group_conditions:
        # 组间 AND：所有关键词都要命中
        query = query.filter(and_(*group_conditions))

    return query

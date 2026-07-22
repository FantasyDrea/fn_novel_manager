"""
文本工具函数模块。

提供 HTML 清洗、纯文本转 HTML、字数统计、文件名安全化等通用工具。
"""

import re
import html as html_module
import unicodedata
from typing import List


# 中文汉字 Unicode 范围
_CJK_UNIFIED_IDEOGRAPHS = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]')
# 英文单词匹配（连续的字母组成）
_ENGLISH_WORD = re.compile(r'[a-zA-Z]+')
# 文件名中不允许的字符
_UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# HTML 标签匹配
_HTML_TAG = re.compile(r'<[^>]+>')

# 允许在章节内容中保留的安全 HTML 标签（白名单）
_SAFE_TAGS = {'p', 'br', 'em', 'strong', 'b', 'i', 'u', 'span', 'div',
              'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'pre',
              'code', 'ul', 'ol', 'li', 'a', 'img', 'hr', 'sub', 'sup'}
# 允许保留的安全属性
_SAFE_ATTRS = {'a': {'href', 'title'}, 'img': {'src', 'alt', 'title'},
               'span': {'class'}, 'div': {'class'}, 'p': {'class'}}


def strip_html_tags(html_text: str) -> str:
    """
    移除文本中的所有 HTML 标签，保留纯文本内容。

    适用场景：从网页抓取的小说内容清洗 HTML 标记，或用户粘贴的富文本净化。
    HTML 实体（如 &amp; &lt; &gt;）也会被还原为对应字符。

    Args:
        html_text: 含 HTML 标签的原始文本

    Returns:
        移除标签后的纯文本

    Examples:
        >>> strip_html_tags('<p>第一章</p>')
        '第一章'
        >>> strip_html_tags('<div class="ad">广告</div><p>正文</p>')
        '广告正文'
        >>> strip_html_tags('&amp;lt;')
        '&lt;'
    """
    if not html_text:
        return ''
    # 先移除所有 HTML 标签
    cleaned = _HTML_TAG.sub('', html_text)
    # 还原 HTML 实体
    cleaned = html_module.unescape(cleaned)
    return cleaned


def text_to_html(plain_text: str, wrap_empty_lines: bool = False) -> str:
    """
    将纯文本转换为基本 HTML 格式。

    以换行符（\\n）为段落分隔符，每段包裹在 <p> 标签中。
    文本中的 HTML 特殊字符（< > & 等）会被自动转义。

    Args:
        plain_text: 纯文本内容
        wrap_empty_lines: 是否将空行也包裹为 <p><br></p>，默认跳过空行

    Returns:
        转换后的 HTML 字符串

    Examples:
        >>> text_to_html('第一章\\n内容开始')
        '<p>第一章</p>\\n<p>内容开始</p>'
    """
    if not plain_text:
        return ''

    lines = plain_text.split('\n')
    paragraphs: List[str] = []

    for line in lines:
        stripped = line.rstrip('\r')
        if not stripped.strip():
            if wrap_empty_lines:
                paragraphs.append('<p><br></p>')
            continue
        # 转义 HTML 特殊字符
        safe_text = html_module.escape(stripped)
        paragraphs.append(f'<p>{safe_text}</p>')

    return '\n'.join(paragraphs)


def count_words(text: str) -> int:
    """
    统计文本字数：中文按字符计，英文按完整单词计。

    中文汉字（含 CJK 统一表意文字及扩展区 A）每个字计 1 个词；
    英文连续字母序列每段计 1 个词。

    Args:
        text: 待统计文本

    Returns:
        总词数

    Examples:
        >>> count_words('你好 world')
        3
        >>> count_words('Chapter 1 开始了')
        4
    """
    if not text:
        return 0

    chinese_count = len(_CJK_UNIFIED_IDEOGRAPHS.findall(text))
    english_count = len(_ENGLISH_WORD.findall(text))

    return chinese_count + english_count


def sanitize_filename(name: str, replacement: str = '_') -> str:
    """
    将字符串转换为安全的文件名。

    处理逻辑：
    1. Unicode 规范化（NFKD），将全角字符折叠为兼容形式
    2. 移除操作系统不允许的字符：< > : " / \\ | ? *
    3. 移除控制字符（0x00-0x1f）
    4. 将空白字符序列替换为指定替换符
    5. 去除首尾的点和下划线

    Args:
        name: 原始名称
        replacement: 替换非法字符的字符串，默认 '_'

    Returns:
        安全的文件名字符串，不会为空

    Examples:
        >>> sanitize_filename('第一章：启程?')
        '第一章_启程'
        >>> sanitize_filename('  hello/world  ')
        'hello_world'
    """
    if not name:
        return 'untitled'

    # NFKD 规范化：将全角字符分解为基本形式
    normalized = unicodedata.normalize('NFKD', name)

    # 移除操作系统文件名中的禁用字符
    cleaned = _UNSAFE_FILENAME_CHARS.sub('', normalized)

    # 空白字符序列统一替换
    cleaned = re.sub(r'\s+', replacement, cleaned)

    # 去除首尾特殊字符
    cleaned = cleaned.strip('._- ')

    return cleaned or 'untitled'


def sanitize_chinese_filename(name: str, max_length: int = 80) -> str:
    """将书籍标题/作者名转换为安全的文件/目录名，保留中文字符。

    处理逻辑：
    1. 移除操作系统不允许的字符：< > : " / \\ | ? *
    2. 移除控制字符
    3. 去除首尾空白和下划线
    4. 限制长度

    Args:
        name: 原始名称（如书名、作者名）
        max_length: 最大长度，超长部分截断

    Returns:
        安全的文件名字符串，保留中文

    Examples:
        >>> sanitize_chinese_filename('三体：黑暗森林')
        '三体：黑暗森林'
        >>> sanitize_chinese_filename('hello/world?')
        'hello_world'
    """
    if not name:
        return 'untitled'

    # 移除文件系统不允许的字符，但保留中文和常见标点
    cleaned = _UNSAFE_FILENAME_CHARS.sub('_', name)
    # 空白字符序列统一替换为单个空格
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    # 去除首尾特殊字符
    cleaned = cleaned.strip('._- ')
    # 合并连续下划线
    cleaned = re.sub(r'_+', '_', cleaned)
    # 长度限制
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip('._- ')

    return cleaned or 'untitled'


def sanitize_html(html_content: str) -> str:
    """
    对 HTML 内容进行白名单消毒，仅保留安全标签和属性。

    移除所有 <script>/<style>/<iframe>/<object> 等危险标签，
    移除 on* 事件属性和 javascript: 协议，防止 XSS 攻击。

    Args:
        html_content: 待消毒的 HTML 字符串

    Returns:
        消毒后的安全 HTML
    """
    if not html_content:
        return ''

    try:
        from bs4 import BeautifulSoup, Comment
    except ImportError:
        # 如果 bs4 不可用，回退到基础消毒
        return _basic_sanitize_html(html_content)

    soup = BeautifulSoup(html_content, 'html.parser')

    # 移除 HTML 注释
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        comment.extract()

    # 移除危险标签
    for tag in soup.find_all(True):
        if tag.name not in _SAFE_TAGS:
            # 将不安全标签替换为其文本内容
            tag.replace_with(tag.get_text())
        else:
            # 移除不安全属性
            allowed_attrs = _SAFE_ATTRS.get(tag.name, set())
            for attr_name in list(tag.attrs.keys()):
                if attr_name not in allowed_attrs:
                    del tag[attr_name]
                elif attr_name == 'href':
                    href = tag[attr_name].strip().lower()
                    # 禁止 javascript: 和 data: 协议
                    if href.startswith(('javascript:', 'data:', 'vbscript:')):
                        del tag[attr_name]

    return str(soup)


def _basic_sanitize_html(html_content: str) -> str:
    """基础 HTML 消毒（无 BeautifulSoup 时的回退方案）。"""
    # 移除 script/style/iframe 标签及其内容
    dangerous_pattern = re.compile(
        r'<\s*(script|style|iframe|object|embed|form|input)[^>]*>.*?</\s*\1\s*>',
        re.IGNORECASE | re.DOTALL
    )
    cleaned = dangerous_pattern.sub('', html_content)

    # 移除自关闭危险标签
    cleaned = re.sub(r'<\s*(script|style|iframe|object|embed)[^>]*/\s*>', '', cleaned, flags=re.IGNORECASE)

    # 移除事件处理器属性 (on*)
    cleaned = re.sub(r'\s+on\w+\s*=\s*["\'][^"\']*["\']', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\s+on\w+\s*=\s*\S+', '', cleaned, flags=re.IGNORECASE)

    # 移除 javascript: 协议
    cleaned = re.sub(r'href\s*=\s*["\']\s*javascript:[^"\']*["\']', '', cleaned, flags=re.IGNORECASE)

    return cleaned

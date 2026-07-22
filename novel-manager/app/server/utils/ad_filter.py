# utils/ad_filter.py — 广告/乱码内容过滤
"""对上传的小说文本内容进行基于规则和统计的广告/乱码过滤。

设计原则：
- 默认使用温和模式（保留不确定的内容）
- 支持强力模式（激进清理）
- 所有规则可独立开关
"""
import re
from typing import Optional


# ── 规则集 ─────────────────────────────────────────────

# 明显广告关键词（温和模式启用）
_AD_KEYWORD_PATTERNS = [
    re.compile(r'.*(更多|精品|热门|推荐|最新|最好看).*(小说|书籍|阅读|在线|下载|观看).*'),
    re.compile(r'.*请(记住|收藏|关注|支持).*(本站|网址|网站|地址).*'),
    re.compile(r'.*(欢迎|感谢).*(访问|光临|阅读).*(本站|网站).*'),
    re.compile(r'.*(如果喜欢|如果觉得不错|觉得好看).*(请|欢迎|别忘了).*'),
    re.compile(r'.*(求.*?(推荐票|月票|收藏|订阅|打赏|鲜花)).*'),
    re.compile(r'.*(本章未完|未完待续|点击下一页|下一页|翻页).*'),
    re.compile(r'.*(看最快|看最新|更多精彩|最快更新).*(章节|内容|小说).*'),
    re.compile(r'.*(www\.|https?://|http://).+'),
    re.compile(r'.*(QQ|微信|公众号).*(群|号|:.{4,}).*'),
    re.compile(r'.*(加群|入群|进群).*'),
    re.compile(r'.*(爱|看|阅).*?(小说|书|文|网).*'),
]

# 强力模式额外规则
_AGGRESSIVE_PATTERNS = [
    re.compile(r'.*(看最快|看最新|更多.*?章节|.*?最快更新).*'),
    re.compile(r'.*(如发现|若发现).*(内容|章节).*(缺失|错误|断更).*'),
    re.compile(r'.*(PS[:：]|p\\.s\\.).*'),
    re.compile(r'.*(提示|注|备注)[:：].*'),
]

# 纯符号行模式（可能是乱码）
_PURE_SYMBOL_LINE = re.compile(r'^[\s\-=*#_~.,;:!?@$%^&+|/\\<>\[\]{}()（）《》【】""''，。；：！？…—·]{3,}$')

# 极短异常行（少于 3 个有效字符）
_SHORT_LINE_THRESHOLD = 3


def filter_ad_content(text: str, mode: str = 'mild') -> str:
    """基于规则的广告内容过滤。

    对文本按行处理，移除匹配广告规则的行。

    Args:
        text: 待过滤的文本内容（多行）
        mode: 过滤模式 'mild'（温和）或 'aggressive'（强力）

    Returns:
        过滤后的文本
    """
    if not text or not text.strip():
        return text

    patterns = list(_AD_KEYWORD_PATTERNS)
    if mode == 'aggressive':
        patterns.extend(_AGGRESSIVE_PATTERNS)

    lines = text.split('\n')
    # 第一遍：标记要移除的行
    keep_flags = [True] * len(lines)

    for i, line in enumerate(lines):
        stripped = line.strip()

        # 跳过空行
        if not stripped:
            continue

        # 规则：连续的纯符号行（乱码）
        if _PURE_SYMBOL_LINE.match(stripped):
            keep_flags[i] = False
            continue

        # 规则：广告关键词匹配
        for pattern in patterns:
            if pattern.match(stripped):
                keep_flags[i] = False
                break

    # 第二遍：移除被标记的行，合并连续空行
    cleaned: list[str] = []
    prev_empty = False
    for i, line in enumerate(lines):
        if not keep_flags[i]:
            continue
        stripped = line.rstrip('\r')
        is_empty = not stripped.strip()
        if is_empty and prev_empty:
            continue  # 合并连续空行
        prev_empty = is_empty
        cleaned.append(stripped)

    return '\n'.join(cleaned)


def filter_chapter_content(text: str) -> str:
    """对单个章节内容进行广告过滤（温和模式）。

    用于在章节拆分后、入库前清理每章内容。
    也会移除章节正文中完全重复的段落。

    Args:
        text: 章节纯文本内容

    Returns:
        过滤后的内容
    """
    if not text or not text.strip():
        return text

    # 先按行过滤广告
    filtered = filter_ad_content(text, mode='mild')

    # 检测并移除完全重复的非空段落
    paragraphs = [p.strip() for p in filtered.split('\n') if p.strip()]
    if len(paragraphs) > 1:
        seen: set[str] = set()
        unique: list[str] = []
        for p in paragraphs:
            # 只对长度 > 5 的段落做去重（避免误删短标题）
            if len(p) > 5:
                if p in seen:
                    continue
                seen.add(p)
            unique.append(p)
        filtered = '\n\n'.join(unique)

    return filtered


def detect_suspicious_content(chapters: list[dict]) -> list[dict]:
    """跨章节检测可疑的重复内容（阶段二：智能检测）。

    识别在多章末尾重复出现的相同句子，通常是网站自动插入的广告。

    Args:
        chapters: 章节列表，每项含 'content' 字段

    Returns:
        [{'chapter_index': int, 'suspicious_line': str, 'occurrence_count': int}, ...]
    """
    if len(chapters) < 3:
        return []

    # 收集每章最后 3 行
    last_lines_map: dict[str, list[int]] = {}
    for i, ch in enumerate(chapters):
        if not ch.get('content'):
            continue
        lines = ch['content'].strip().split('\n')
        # 取最后 2 行（广告常出现在章末）
        tail = [l.strip() for l in lines[-2:] if l.strip() and len(l.strip()) > 5]
        for line in tail:
            last_lines_map.setdefault(line, []).append(i + 1)  # 章节号从 1 开始

    # 找出出现 >= 2 次的
    suspicious = []
    for line, indices in last_lines_map.items():
        if len(indices) >= 2:
            suspicious.append({
                'suspicious_line': line[:80],  # 截断显示
                'chapters': indices,
                'occurrence_count': len(indices),
            })

    # 按出现次数降序排列
    suspicious.sort(key=lambda x: -x['occurrence_count'])
    return suspicious

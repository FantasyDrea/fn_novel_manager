# services/reading_service.py — 阅读进度服务
"""提供阅读进度的查询和持久化功能。

每个书籍只保留一条阅读进度记录（book_id 唯一约束）。
需要在 Flask 应用上下文中使用（SQLAlchemy session 绑定）。
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from ..models import db
from ..models.reading import ReadingProgress

logger = logging.getLogger(__name__)


def get_progress(book_id: int) -> Optional[dict]:
    """获取指定书籍的阅读进度。

    Args:
        book_id: 数据库中的书籍 ID

    Returns:
        dict: 包含 book_id、chapter_index、scroll_percent、last_read_at
              的进度数据字典；如果从未记录过进度则返回 None
    """
    progress = ReadingProgress.query.filter_by(book_id=book_id).first()
    if progress is None:
        return None

    return progress.to_dict()


def save_progress(book_id: int, chapter_index: int, scroll_percent: float) -> None:
    """保存或更新指定书籍的阅读进度。

    使用 upsert 策略：已有记录则更新，无记录则创建。
    每次保存自动刷新 last_read_at 时间戳。

    Args:
        book_id: 数据库中的书籍 ID
        chapter_index: 当前阅读的章节序号（从 1 开始）
        scroll_percent: 当前章节内的滚动进度百分比 (0.0 ~ 100.0)
    """
    # 参数校验
    if chapter_index < 1:
        raise ValueError(f'chapter_index 必须 >= 1，实际值: {chapter_index}')

    # 滚动百分比限制在合理范围内
    clamped_percent = max(0.0, min(100.0, float(scroll_percent)))

    now_utc = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')

    progress = ReadingProgress.query.filter_by(book_id=book_id).first()

    if progress is None:
        progress = ReadingProgress(
            book_id=book_id,
            chapter_index=chapter_index,
            scroll_percent=clamped_percent,
            last_read_at=now_utc
        )
        db.session.add(progress)
    else:
        progress.chapter_index = chapter_index
        progress.scroll_percent = clamped_percent
        progress.last_read_at = now_utc

    db.session.commit()
    logger.debug(
        '阅读进度已保存: book_id=%d, ch=%d, scroll=%.1f%%',
        book_id, chapter_index, clamped_percent
    )

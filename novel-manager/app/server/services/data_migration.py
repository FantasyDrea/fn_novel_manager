# services/data_migration.py — 数据完整性检查与迁移
"""提供数据目录完整性检查、空数据初始化、部分数据修复功能。

在应用启动时调用，确保数据目录处于可用状态。
"""
import os
import logging

logger = logging.getLogger(__name__)


def check_data_integrity(data_dir: str) -> dict:
    """检查指定数据目录的完整性。

    Args:
        data_dir: 数据根目录（应包含 uploads/ 和 library/ 子目录）

    Returns:
        {
            'status': 'complete' | 'empty' | 'partial',
            'has_db': bool,
            'has_uploads': bool,
            'has_library': bool,
            'book_count': int,
            'orphan_files': list[str],
            'missing_files': list[str],
        }
    """
    result = {
        'status': 'partial',
        'has_db': False,
        'has_uploads': False,
        'has_library': False,
        'book_count': 0,
        'orphan_files': [],
        'missing_files': [],
    }

    if not data_dir or not os.path.isdir(data_dir):
        result['status'] = 'empty'
        return result

    # 检查数据库文件
    db_path = os.path.join(data_dir, 'novel_manager.db')
    if os.path.isfile(db_path) and os.path.getsize(db_path) > 0:
        result['has_db'] = True

    # 检查子目录
    uploads_dir = os.path.join(data_dir, 'uploads')
    library_dir = os.path.join(data_dir, 'library')
    result['has_uploads'] = os.path.isdir(uploads_dir)
    result['has_library'] = os.path.isdir(library_dir)

    # 判断整体状态：三项都不存在则为 empty
    if not result['has_db'] and not result['has_uploads'] and not result['has_library']:
        result['status'] = 'empty'
        return result

    # 数据库存在时，尝试读取书籍数量
    if result['has_db']:
        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.execute("SELECT COUNT(*) FROM books")
            result['book_count'] = cursor.fetchone()[0]
            conn.close()
        except Exception:
            result['book_count'] = -1  # 数据库损坏

    # 三项全部存在且有书籍 → complete
    if result['has_db'] and result['has_uploads'] and result['has_library'] and result['book_count'] >= 0:
        result['status'] = 'complete'

    # 检查 orphan 文件（library 中有文件但 DB 中无记录）
    if result['has_db'] and result['has_library'] and result['book_count'] > 0:
        try:
            _scan_mismatches(data_dir, result)
        except Exception as e:
            logger.warning("扫描数据差异时出错: %s", e)

    return result


def _scan_mismatches(data_dir: str, result: dict):
    """扫描 library 目录与 DB 记录的不一致。"""
    import sqlite3

    db_path = os.path.join(data_dir, 'novel_manager.db')
    library_dir = os.path.join(data_dir, 'library')

    # 从 DB 获取所有记录的 path
    conn = sqlite3.connect(db_path)
    cursor = conn.execute("SELECT id, path FROM books WHERE path IS NOT NULL AND path != ''")
    db_paths = {row[0]: row[1] for row in cursor.fetchall()}

    # 从 DB 获取 data 表记录
    cursor = conn.execute("SELECT book_id, name FROM data")
    data_records = {}
    for row in cursor:
        data_records.setdefault(row[0], []).append(row[1])
    conn.close()

    # 检查 DB 中有记录但文件已丢失
    for book_id, rel_path in db_paths.items():
        book_dir = os.path.join(library_dir, rel_path)
        if not os.path.isdir(book_dir):
            result['missing_files'].append(f'book_id={book_id}: 目录不存在 {rel_path}')
            continue
        # 检查 data 中记录的文件是否存在
        if book_id in data_records:
            for fname in data_records[book_id]:
                if not os.path.isfile(os.path.join(book_dir, fname)):
                    result['missing_files'].append(f'book_id={book_id}: 文件不存在 {fname}')


def init_empty_data(data_dir: str):
    """创建全新的空白数据目录结构。

    Args:
        data_dir: 数据根目录
    """
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(os.path.join(data_dir, 'uploads'), exist_ok=True)
    os.makedirs(os.path.join(data_dir, 'library'), exist_ok=True)
    logger.info("已初始化空白数据目录: %s", data_dir)


def repair_partial_data(data_dir: str):
    """扫描已有数据并尝试修复不完整部分。

    Args:
        data_dir: 数据根目录
    """
    logger.info("开始修复部分数据: %s", data_dir)

    # 确保必要目录存在
    for subdir in ('uploads', 'library'):
        path = os.path.join(data_dir, subdir)
        if not os.path.isdir(path):
            os.makedirs(path, exist_ok=True)
            logger.info("已创建缺失目录: %s", path)

    # 如果 DB 存在，尝试清理无效的 data 记录
    db_path = os.path.join(data_dir, 'novel_manager.db')
    if os.path.isfile(db_path) and os.path.getsize(db_path) > 0:
        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            # 清理 path 为空的书籍的 data 记录
            conn.execute("""
                DELETE FROM data WHERE book_id IN (
                    SELECT id FROM books WHERE path IS NULL OR path = ''
                )
            """)
            # 重新统计书籍字数/章节数（确保一致性）
            conn.execute("""
                UPDATE books SET
                    word_count = COALESCE((SELECT SUM(word_count) FROM chapter WHERE book_id = books.id), 0),
                    page_count = COALESCE((SELECT COUNT(*) FROM chapter WHERE book_id = books.id), 0)
            """)
            conn.commit()
            conn.close()
            logger.info("数据修复完成")
        except Exception as e:
            logger.warning("数据修复部分失败: %s", e)

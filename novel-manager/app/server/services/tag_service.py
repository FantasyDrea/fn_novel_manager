import logging
from sqlalchemy import func
from ..models import db
from ..models.book import Tag, books_tags_link

logger = logging.getLogger(__name__)


def get_all_tags():
    """获取所有标签及其关联的书籍数量（单次聚合查询，无 N+1）。"""
    # 一次性通过 LEFT JOIN + GROUP BY 获取所有标签及计数
    results = (
        db.session.query(
            Tag.id,
            Tag.name,
            func.count(books_tags_link.c.book).label('book_count')
        )
        .outerjoin(books_tags_link, Tag.id == books_tags_link.c.tag)
        .group_by(Tag.id, Tag.name)
        .order_by(Tag.name)
        .all()
    )
    return [{'id': r.id, 'name': r.name, 'book_count': r.book_count} for r in results]


def create_tag(name):
    name = name.strip()
    if not name:
        raise ValueError('标签名不能为空')
    existing = Tag.query.filter_by(name=name).first()
    if existing:
        return {'id': existing.id, 'name': existing.name}
    tag = Tag(name=name)
    db.session.add(tag)
    db.session.commit()
    return {'id': tag.id, 'name': tag.name}


def rename_tag(tag_id, name):
    tag = Tag.query.get(tag_id)
    if not tag:
        raise ValueError('标签不存在')
    tag.name = name.strip()
    db.session.commit()


def delete_tag(tag_id):
    tag = Tag.query.get(tag_id)
    if not tag:
        raise ValueError('标签不存在')
    db.session.delete(tag)
    db.session.commit()


def merge_tags(source_id, target_id):
    """合并标签：将 source 的所有书籍关联转移到 target，然后删除 source"""
    if source_id == target_id:
        raise ValueError('不能合并到自身')
    source = Tag.query.get(source_id)
    target = Tag.query.get(target_id)
    if not source or not target:
        raise ValueError('标签不存在')

    # 获取所有 source 标签的关联
    links = db.session.query(books_tags_link).filter_by(tag=source_id).all()

    # 收集需要更新和删除的关联 ID
    to_update = []
    to_delete = []
    existing_target_book_ids = {
        row.book for row in
        db.session.query(books_tags_link.c.book).filter_by(tag=target_id).all()
    }

    for link in links:
        if link.book in existing_target_book_ids:
            to_delete.append(link.id)  # 目标标签已有此书的关联，删除重复项
        else:
            to_update.append(link.id)  # 转移到目标标签

    # 批量更新
    if to_update:
        db.session.execute(
            books_tags_link.update()
            .where(books_tags_link.c.id.in_(to_update))
            .values(tag=target_id)
        )
    # 批量删除重复项
    if to_delete:
        db.session.execute(
            books_tags_link.delete()
            .where(books_tags_link.c.id.in_(to_delete))
        )

    db.session.delete(source)
    db.session.commit()

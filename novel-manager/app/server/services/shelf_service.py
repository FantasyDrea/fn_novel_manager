import logging
from sqlalchemy import func
from ..models import db
from ..models.shelf import Shelf, books_shelves_link
from ..models.book import Book

logger = logging.getLogger(__name__)


def get_all_shelves():
    """获取所有状态分类及其书籍数量（单次聚合查询）。"""
    results = (
        db.session.query(
            Shelf.id,
            Shelf.name,
            Shelf.created_at,
            func.count(books_shelves_link.c.book_id).label('book_count')
        )
        .outerjoin(books_shelves_link, Shelf.id == books_shelves_link.c.shelf_id)
        .group_by(Shelf.id, Shelf.name, Shelf.created_at)
        .order_by(Shelf.name)
        .all()
    )
    return [
        {
            'id': r.id,
            'name': r.name,
            'book_count': r.book_count,
            'created_at': r.created_at.isoformat() if r.created_at else None,
        }
        for r in results
    ]


def get_shelf(shelf_id):
    return Shelf.query.get(shelf_id)


def create_shelf(name):
    name = name.strip()
    if not name:
        raise ValueError('状态名不能为空')
    existing = Shelf.query.filter_by(name=name).first()
    if existing:
        raise ValueError(f'状态分类 "{name}" 已存在')
    shelf = Shelf(name=name)
    db.session.add(shelf)
    db.session.commit()
    return shelf.to_dict()


def update_shelf(shelf_id, name):
    shelf = Shelf.query.get(shelf_id)
    if not shelf:
        raise ValueError('状态分类不存在')
    name = name.strip()
    if not name:
        raise ValueError('状态名不能为空')
    shelf.name = name
    db.session.commit()
    return shelf.to_dict()


def delete_shelf(shelf_id):
    shelf = Shelf.query.get(shelf_id)
    if not shelf:
        raise ValueError('状态分类不存在')
    db.session.delete(shelf)
    db.session.commit()


def add_book_to_shelf(shelf_id, book_id):
    """将书籍添加到状态分类。重复添加为幂等操作（不报错）。"""
    shelf = Shelf.query.get(shelf_id)
    book = Book.query.get(book_id)
    if not shelf or not book:
        raise ValueError('状态分类或书籍不存在')
    # 检查是否已存在关联
    exists = db.session.query(books_shelves_link).filter_by(
        book_id=book_id, shelf_id=shelf_id
    ).first()
    if not exists:
        from sqlalchemy.exc import IntegrityError
        try:
            stmt = books_shelves_link.insert().values(book_id=book_id, shelf_id=shelf_id)
            db.session.execute(stmt)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            # 重复关联视为幂等操作
            logger.debug("书籍 %d 已在分类 %d 中", book_id, shelf_id)


def remove_book_from_shelf(shelf_id, book_id):
    """从状态分类中移除书籍。"""
    stmt = books_shelves_link.delete().where(
        (books_shelves_link.c.book_id == book_id)
        & (books_shelves_link.c.shelf_id == shelf_id)
    )
    db.session.execute(stmt)
    db.session.commit()


def sync_book_status_shelf(book_id: int, status_name: str):
    """状态变更时同步分类书架：先清除旧的状态关联，再建立新的。

    一本书只应属于一个状态分类（完结/连载中/断更）。
    """
    # 1. 移除该书籍所有状态分类关联
    db.session.execute(
        books_shelves_link.delete().where(
            books_shelves_link.c.book_id == book_id
        )
    )

    # 2. 查找或创建对应状态的 shelf
    shelf = Shelf.query.filter_by(name=status_name).first()
    if not shelf:
        shelf = Shelf(name=status_name)
        db.session.add(shelf)
        db.session.flush()

    # 3. 建立新关联
    db.session.execute(
        books_shelves_link.insert().values(book_id=book_id, shelf_id=shelf.id)
    )
    db.session.commit()

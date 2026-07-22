# folder_service.py — 文件夹 CRUD 与书籍分组管理
import logging
from sqlalchemy import func
from ..models import db
from ..models.folder import Folder, books_folders_link
from ..models.book import Book

logger = logging.getLogger(__name__)


def get_all_folders():
    """获取所有文件夹及其书籍数量（单次聚合查询）。"""
    results = (
        db.session.query(
            Folder.id,
            Folder.name,
            Folder.sort_order,
            func.count(books_folders_link.c.book_id).label('book_count')
        )
        .outerjoin(books_folders_link, Folder.id == books_folders_link.c.folder_id)
        .group_by(Folder.id, Folder.name, Folder.sort_order)
        .order_by(Folder.sort_order, Folder.name)
        .all()
    )
    return [
        {'id': r.id, 'name': r.name, 'sort_order': r.sort_order, 'book_count': r.book_count}
        for r in results
    ]


def get_folder(folder_id):
    return Folder.query.get(folder_id)


def create_folder(name):
    name = name.strip()
    if not name:
        raise ValueError('文件夹名不能为空')
    existing = Folder.query.filter_by(name=name).first()
    if existing:
        raise ValueError(f'文件夹 "{name}" 已存在')
    folder = Folder(name=name)
    db.session.add(folder)
    db.session.commit()
    return folder.to_dict()


def update_folder(folder_id, name):
    folder = Folder.query.get(folder_id)
    if not folder:
        raise ValueError('文件夹不存在')
    name = name.strip()
    if not name:
        raise ValueError('文件夹名不能为空')
    existing = Folder.query.filter(Folder.name == name, Folder.id != folder_id).first()
    if existing:
        raise ValueError(f'文件夹 "{name}" 已存在')
    folder.name = name
    db.session.commit()
    return folder.to_dict()


def delete_folder(folder_id):
    folder = Folder.query.get(folder_id)
    if not folder:
        raise ValueError('文件夹不存在')
    db.session.delete(folder)
    db.session.commit()


def add_book_to_folder(folder_id, book_id):
    """将书籍加入指定文件夹（先清除原有关联，一本书只属于一个文件夹）。"""
    folder = Folder.query.get(folder_id)
    book = Book.query.get(book_id)
    if not folder or not book:
        raise ValueError('文件夹或书籍不存在')

    # 先移除该书的所有文件夹关联（一本书只属于一个文件夹）
    db.session.execute(
        books_folders_link.delete().where(
            books_folders_link.c.book_id == book_id
        )
    )

    # 建立新关联
    stmt = books_folders_link.insert().values(book_id=book_id, folder_id=folder_id)
    db.session.execute(stmt)
    db.session.commit()


def remove_book_from_folder(book_id):
    """将书籍从文件夹中移出（移至"未分类"）。"""
    db.session.execute(
        books_folders_link.delete().where(
            books_folders_link.c.book_id == book_id
        )
    )
    db.session.commit()


def get_folder_book_ids(folder_id: int) -> set:
    """获取指定文件夹内的所有书籍 ID 集合。"""
    rows = db.session.query(books_folders_link.c.book_id).filter(
        books_folders_link.c.folder_id == folder_id
    ).all()
    return {r[0] for r in rows}


def get_unfiled_book_ids() -> set:
    """获取所有未分类的书籍 ID。"""
    all_ids = {r[0] for r in db.session.query(Book.id).all()}
    filed_ids = {r[0] for r in db.session.query(books_folders_link.c.book_id).all()}
    return all_ids - filed_ids


def get_folder_books(folder_id: int) -> list:
    """获取指定分组内的所有书籍对象。"""
    folder = Folder.query.get(folder_id)
    if not folder:
        raise ValueError('分组不存在')
    return folder.books

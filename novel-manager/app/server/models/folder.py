# models/folder.py — 文件夹模型（用于书籍分类管理）
from datetime import datetime, timezone
from . import db

# ─── 多对多关联表 ───
books_folders_link = db.Table(
    'books_folders_link',
    db.Column('id', db.Integer, primary_key=True, autoincrement=True),
    db.Column('book_id', db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False),
    db.Column('folder_id', db.Integer, db.ForeignKey('folders.id', ondelete='CASCADE'), nullable=False),
    db.UniqueConstraint('book_id', 'folder_id')
)


class Folder(db.Model):
    """书籍文件夹 / 分类目录"""
    __tablename__ = 'folders'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(256), nullable=False, unique=True)
    sort_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # 反向引用：属于此文件夹的书籍
    books = db.relationship(
        'Book',
        secondary=books_folders_link,
        backref=db.backref('folders', lazy='select'),
        lazy='select'
    )

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'sort_order': self.sort_order,
            'book_count': len(self.books),
        }

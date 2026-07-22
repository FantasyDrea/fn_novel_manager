from datetime import datetime, timezone
from . import db

books_shelves_link = db.Table(
    'books_shelves_link',
    db.Column('id', db.Integer, primary_key=True, autoincrement=True),
    db.Column('book_id', db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False),
    db.Column('shelf_id', db.Integer, db.ForeignKey('shelves.id', ondelete='CASCADE'), nullable=False),
    db.Column('added_at', db.DateTime, default=lambda: datetime.now(timezone.utc)),
    db.UniqueConstraint('book_id', 'shelf_id')
)


class Shelf(db.Model):
    __tablename__ = 'shelves'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(256), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'book_count': len(self.books) if self.books else 0,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }

# models/reading.py — 阅读进度模型
from datetime import datetime, timezone
from . import db


class ReadingProgress(db.Model):
    __tablename__ = 'reading_progress'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False, unique=True)
    chapter_index = db.Column(db.Integer, nullable=False, default=1)
    scroll_percent = db.Column(db.Float, nullable=False, default=0.0)
    last_read_at = db.Column(db.String(32), nullable=False,
                             default=lambda: datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'))

    book = db.relationship('Book', lazy='joined')

    def to_dict(self):
        return {
            'book_id': self.book_id,
            'chapter_index': self.chapter_index,
            'scroll_percent': self.scroll_percent,
            'last_read_at': self.last_read_at
        }

# models/chapter.py — 章节模型
from . import db


class Chapter(db.Model):
    __tablename__ = 'chapters'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False)
    index_num = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(512), nullable=False)
    content = db.Column(db.Text, nullable=False)  # HTML 格式
    word_count = db.Column(db.Integer, default=0)

    book = db.relationship('Book', back_populates='chapters_list')
    __table_args__ = (
        db.UniqueConstraint('book_id', 'index_num'),
        db.Index('ix_chapters_book_id', 'book_id'),
    )

    def to_dict(self, include_content=True):
        d = {
            'id': self.id,
            'book_id': self.book_id,
            'index_num': self.index_num,
            'title': self.title,
            'word_count': self.word_count
        }
        if include_content:
            d['content'] = self.content
        return d

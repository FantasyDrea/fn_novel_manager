# models/book.py — 书籍相关数据模型（参考 Calibre 结构简化）
import uuid
from datetime import datetime, timezone
from . import db

# ─── 多对多关联表 ───

books_authors_link = db.Table(
    'books_authors_link',
    db.Column('id', db.Integer, primary_key=True, autoincrement=True),
    db.Column('book', db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False),
    db.Column('author', db.Integer, db.ForeignKey('authors.id', ondelete='CASCADE'), nullable=False),
    db.UniqueConstraint('book', 'author')
)

books_tags_link = db.Table(
    'books_tags_link',
    db.Column('id', db.Integer, primary_key=True, autoincrement=True),
    db.Column('book', db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False),
    db.Column('tag', db.Integer, db.ForeignKey('tags.id', ondelete='CASCADE'), nullable=False),
    db.UniqueConstraint('book', 'tag')
)

# ─── 模型定义 ───

class Book(db.Model):
    __tablename__ = 'books'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    title = db.Column(db.String(512), nullable=False, default='Unknown', index=True)
    sort = db.Column(db.String(512), nullable=False, default='Unknown', index=True)
    author_sort = db.Column(db.String(512), index=True)
    pubdate = db.Column(db.String(32))
    series_index = db.Column(db.Float, default=1.0)
    path = db.Column(db.String(1024), nullable=False, default='')
    has_cover = db.Column(db.Boolean, default=False)
    uuid = db.Column(db.String(64), nullable=False, unique=True, default=lambda: str(uuid.uuid4()))
    timestamp = db.Column(db.String(32), nullable=False, index=True,
                          default=lambda: datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'))
    last_modified = db.Column(db.String(32), nullable=False, index=True,
                              default=lambda: datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'))
    description = db.Column(db.Text)
    isbn = db.Column(db.String(32))
    language = db.Column(db.String(16), default='zh-CN')
    source_format = db.Column(db.String(16), default='TXT')
    status = db.Column(db.String(16), default='连载中')  # 状态名称（完结合并连载中断更等）
    page_count = db.Column(db.Integer, default=0)
    word_count = db.Column(db.Integer, default=0, index=True)
    metadata_version = db.Column(db.Integer, default=0)
    # 元数据版本号，每次编辑书籍元数据后递增
    # Data.metadata_version < Book.metadata_version 表示该格式已过时

    # 关系（列表页常用字段使用 joined，其余使用 select 避免过多 JOIN）
    authors = db.relationship('Author', secondary=books_authors_link, back_populates='books',
                              lazy='joined', order_by='Author.sort')
    tags = db.relationship('Tag', secondary=books_tags_link, back_populates='books',
                           lazy='joined', order_by='Tag.name')
    series = db.relationship('BooksSeriesLink', back_populates='book', lazy='joined', uselist=False)
    publisher = db.relationship('BooksPublishersLink', back_populates='book', lazy='select', uselist=False)
    rating_record = db.relationship('BooksRatingsLink', back_populates='book', lazy='select', uselist=False)
    comment_record = db.relationship('Comment', back_populates='book', lazy='select', uselist=False)
    chapters_list = db.relationship('Chapter', back_populates='book', lazy='noload',
                                    order_by='Chapter.index_num')
    formats = db.relationship('Data', back_populates='book', lazy='select')
    shelves = db.relationship('Shelf', secondary='books_shelves_link',
                              backref=db.backref('books', lazy='select'), lazy='select')
    alt_titles = db.relationship('AltTitle', back_populates='book', lazy='joined',
                                 cascade='all, delete-orphan', order_by='AltTitle.id')

    @property
    def rating(self):
        if self.rating_record:
            return self.rating_record.rating_value
        return None

    @property
    def comment_text(self):
        if self.comment_record:
            return self.comment_record.text
        return None

    def to_dict(self, include_chapters=False):
        d = {
            'id': self.id,
            'title': self.title,
            'author_sort': self.author_sort,
            'authors': [{'id': a.id, 'name': a.name} for a in self.authors],
            'tags': [{'id': t.id, 'name': t.name} for t in self.tags],
            'pubdate': self.pubdate,
            'series': self.series.series_rel.name if self.series else None,
            'series_index': self.series_index,
            'has_cover': self.has_cover,
            'cover_url': f'/api/books/{self.id}/cover' if self.has_cover else None,
            'uuid': self.uuid,
            'description': self.description,
            'isbn': self.isbn,
            'language': self.language,
            'source_format': self.source_format,
            'status': self.status,
            'page_count': self.page_count,
            'word_count': self.word_count,
            'publisher': self.publisher.publisher_rel.name if self.publisher else None,
            'rating': self.rating,
            'comment': self.comment_text,
            'timestamp': self.timestamp,
            'last_modified': self.last_modified,
            'formats': [{'format': f.format, 'name': f.name} for f in self.formats],
            'chapter_count': self.page_count or 0,
            'shelves': [{'id': s.id, 'name': s.name} for s in self.shelves],
            'folders': [{'id': f.id, 'name': f.name} for f in self.folders] if self.folders else [],
            'alt_titles': [at.title for at in self.alt_titles] if self.alt_titles else [],
        }
        if include_chapters:
            from .chapter import Chapter
            chapters = Chapter.query.filter_by(book_id=self.id).order_by(Chapter.index_num).all()
            d['chapters'] = [ch.to_dict() for ch in chapters]
        return d


class Author(db.Model):
    __tablename__ = 'authors'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(256), nullable=False, unique=True)
    sort = db.Column(db.String(256))
    link = db.Column(db.String(1024))

    books = db.relationship('Book', secondary=books_authors_link, back_populates='authors')

    def to_dict(self):
        return {'id': self.id, 'name': self.name, 'sort': self.sort, 'link': self.link}


class Tag(db.Model):
    __tablename__ = 'tags'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(256), nullable=False, unique=True)

    books = db.relationship('Book', secondary=books_tags_link, back_populates='tags')

    def to_dict(self):
        return {'id': self.id, 'name': self.name}


class Series(db.Model):
    __tablename__ = 'series'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(256), nullable=False, unique=True)
    sort = db.Column(db.String(256))

    def to_dict(self):
        return {'id': self.id, 'name': self.name}


class BooksSeriesLink(db.Model):
    __tablename__ = 'books_series_link'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False, unique=True)
    series_id = db.Column(db.Integer, db.ForeignKey('series.id', ondelete='CASCADE'), nullable=False)

    book = db.relationship('Book', back_populates='series')
    series_rel = db.relationship('Series', lazy='joined')


class Publisher(db.Model):
    __tablename__ = 'publishers'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(256), nullable=False, unique=True)
    sort = db.Column(db.String(256))

    def to_dict(self):
        return {'id': self.id, 'name': self.name}


class BooksPublishersLink(db.Model):
    __tablename__ = 'books_publishers_link'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False, unique=True)
    publisher_id = db.Column(db.Integer, db.ForeignKey('publishers.id', ondelete='CASCADE'), nullable=False)

    book = db.relationship('Book', back_populates='publisher')
    publisher_rel = db.relationship('Publisher', lazy='joined')


class Rating(db.Model):
    __tablename__ = 'ratings'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    rating = db.Column(db.Float, nullable=False, unique=True)


class BooksRatingsLink(db.Model):
    __tablename__ = 'books_ratings_link'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False, unique=True)
    rating_id = db.Column(db.Integer, db.ForeignKey('ratings.id', ondelete='CASCADE'), nullable=False)

    book = db.relationship('Book', back_populates='rating_record')
    rating_rel = db.relationship('Rating', lazy='joined')

    @property
    def rating_value(self):
        return self.rating_rel.rating if self.rating_rel else None


class Comment(db.Model):
    __tablename__ = 'comments'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False, unique=True)
    text = db.Column(db.Text, nullable=False)

    book = db.relationship('Book', back_populates='comment_record')


class Data(db.Model):
    """记录同一本书的多种文件格式"""
    __tablename__ = 'data'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False)
    format = db.Column(db.String(16), nullable=False)  # 'EPUB', 'TXT', 'PDF' 等
    name = db.Column(db.String(512), nullable=False)  # 文件名
    uncompressed_size = db.Column(db.Integer, default=0)
    metadata_version = db.Column(db.Integer, default=0)
    # 记录生成该格式时对应的书籍元数据版本号

    book = db.relationship('Book', back_populates='formats')
    __table_args__ = (db.UniqueConstraint('book_id', 'format'),)


class AltTitle(db.Model):
    """书籍别名 / 曾用名（多书名支持）"""
    __tablename__ = 'alt_titles'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id', ondelete='CASCADE'), nullable=False)
    title = db.Column(db.String(512), nullable=False)

    book = db.relationship('Book', back_populates='alt_titles')
    __table_args__ = (db.UniqueConstraint('book_id', 'title'),)

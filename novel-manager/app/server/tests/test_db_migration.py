# -*- coding: utf-8 -*-
"""数据库迁移幂等性回归（高风险区：models/* 与 app.py 的迁移逻辑）。

app.py 的 ``create_app`` 每次启动都会在 app 上下文中执行
``db.create_all()`` + ``_migrate_database(db)``（见 app.py 第 102-107 行）。
由于 fnOS 应用每次重启 / 升级都会重跑这段序列，它**必须是幂等的**：
重复运行不得报错、不得改变已有 schema、更不得丢失已入库的数据。

AGENTS.md 第五节将「``models/*`` 或 ``app.py`` 迁移逻辑」路由为「回退全量」，
因此本用例作为完整套件的一员，会在任何模型 / 应用工厂改动时被执行。

覆盖三条路径：
1. ``create_all`` + ``_migrate_database`` 连续两次、且库中已有数据 → 幂等且不丢数据；
2. 旧库缺少 ``metadata_version`` 列 → 首次迁移补列并保留旧数据，二次迁移幂等；
3. 反向验证：刻意「非幂等」的迁移（无存在性守卫、不吞异常）二次运行必抛错，
   以此证明上面的幂等断言具备判别力（否则可能沦为空断言）。
"""
import contextlib
import os
import sys

# 与其它测试一致：确保脱离 conftest 单独运行时 `import server.xxx` 仍可用。
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_DIR = os.path.dirname(_TESTS_DIR)
_APP_DIR = os.path.dirname(_SERVER_DIR)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import pytest  # noqa: E402  （必须在上面的 sys.path 准备之后导入）
from sqlalchemy.exc import OperationalError  # noqa: E402

from server.app import _migrate_database  # noqa: E402
from server.models import db, init_models  # noqa: E402
from server.models.book import Book, Data  # noqa: E402


# ── 临时库 / app 上下文脚手架 ──────────────────────────────────────────────────
def _make_app(db_path):
    """构建仅用于迁移测试的最小 Flask 应用，SQLite 指向隔离的临时文件。"""
    from flask import Flask

    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["TESTING"] = True
    db.init_app(app)
    return app


@contextlib.contextmanager
def _app_db(db_path):
    """在指向临时 SQLite 文件的 app 上下文中提供全局 ``db``；退出时释放连接。

    退出时 ``dispose`` 引擎，确保 Windows 上临时文件句柄及时关闭，避免清理残留。
    """
    app = _make_app(db_path)
    with app.app_context():
        try:
            yield db
        finally:
            db.session.remove()
            db.engine.dispose()


def _startup(database):
    """复刻 ``create_app`` 启动时的「建表 + 迁移」序列（app.py 第 102-107 行）。"""
    init_models()
    database.create_all()
    _migrate_database(database)


# ── 只读探针（每次新建 inspector，避免元数据缓存导致误判）──────────────────────
def _table_names(database):
    return set(database.inspect(database.engine).get_table_names())


def _columns(database, table):
    inspector = database.inspect(database.engine)
    return {col["name"] for col in inspector.get_columns(table)}


def _column_occurrences(database, table, column):
    inspector = database.inspect(database.engine)
    return sum(1 for col in inspector.get_columns(table) if col["name"] == column)


def _scalar(database, sql):
    return database.session.execute(database.text(sql)).scalar()


# ── 旧库脚手架：手工建出「缺少 metadata_version」的历史 schema ─────────────────
def _create_legacy_tables(database):
    """模拟升级前的旧库：``books`` / ``data`` 均无 ``metadata_version`` 列，各插一行。"""
    database.session.execute(database.text(
        "CREATE TABLE books (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL)"
    ))
    database.session.execute(database.text(
        "CREATE TABLE data (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "book_id INTEGER NOT NULL, format TEXT NOT NULL, name TEXT NOT NULL)"
    ))
    database.session.execute(database.text("INSERT INTO books (title) VALUES ('旧书')"))
    database.session.execute(database.text(
        "INSERT INTO data (book_id, format, name) VALUES (1, 'TXT', '旧书.txt')"
    ))
    database.session.commit()


# ══════════════════════════════════════════════════════════════════════════════
# 1) create_all + _migrate_database 连续两次：幂等且不丢数据（库中已有数据）
# ══════════════════════════════════════════════════════════════════════════════
def test_create_all_and_migrate_twice_is_idempotent_and_preserves_data(tmp_path):
    db_path = (tmp_path / "novel_manager.db").as_posix()
    with _app_db(db_path) as database:
        # 首次启动：建表 + 迁移
        _startup(database)

        # 「库中已有数据」：写入一本书 + 一条格式记录，携带非默认 metadata_version
        book = Book(title="幂等测试书", sort="幂等测试书",
                    path="Unknown/幂等测试书", metadata_version=3)
        database.session.add(book)
        database.session.flush()
        book_uuid = book.uuid
        database.session.add(Data(book_id=book.id, format="TXT",
                                  name="幂等测试书.txt", metadata_version=2))
        database.session.commit()

        before_tables = _table_names(database)
        before_book_cols = _columns(database, "books")
        before_data_cols = _columns(database, "data")

        # 第二次启动：必须无害 / 幂等
        _startup(database)

        # schema 不变
        assert _table_names(database) == before_tables
        assert _columns(database, "books") == before_book_cols
        assert _columns(database, "data") == before_data_cols
        assert "metadata_version" in _columns(database, "books")
        assert "metadata_version" in _columns(database, "data")

        # 数据不丢、取值不变
        saved = Book.query.filter_by(uuid=book_uuid).one()
        assert saved.title == "幂等测试书"
        assert saved.metadata_version == 3
        fmt = Data.query.filter_by(book_id=saved.id, format="TXT").one()
        assert fmt.metadata_version == 2
        assert Book.query.count() == 1
        assert Data.query.count() == 1


# ══════════════════════════════════════════════════════════════════════════════
# 2) 旧库缺列：首次迁移补列并保留旧数据，二次迁移幂等
# ══════════════════════════════════════════════════════════════════════════════
def test_migration_adds_missing_metadata_version_and_stays_idempotent(tmp_path):
    db_path = (tmp_path / "legacy.db").as_posix()
    with _app_db(db_path) as database:
        _create_legacy_tables(database)
        assert "metadata_version" not in _columns(database, "books")
        assert "metadata_version" not in _columns(database, "data")

        # 首次迁移：补列，旧数据保留，新列取默认 0
        _migrate_database(database)
        assert "metadata_version" in _columns(database, "books")
        assert "metadata_version" in _columns(database, "data")
        assert _scalar(database, "SELECT COUNT(*) FROM books") == 1
        assert _scalar(database, "SELECT COUNT(*) FROM data") == 1
        assert _scalar(database, "SELECT metadata_version FROM books") == 0
        assert _scalar(database, "SELECT title FROM books") == "旧书"

        # 二次迁移：幂等——列仍唯一、数据不丢
        _migrate_database(database)
        assert _column_occurrences(database, "books", "metadata_version") == 1
        assert _column_occurrences(database, "data", "metadata_version") == 1
        assert _scalar(database, "SELECT COUNT(*) FROM books") == 1
        assert _scalar(database, "SELECT metadata_version FROM books") == 0


# ══════════════════════════════════════════════════════════════════════════════
# 3) 反向验证：刻意非幂等的迁移二次运行必失败（证明幂等断言具备判别力）
# ══════════════════════════════════════════════════════════════════════════════
def test_nonidempotent_migration_reproduces_failure(tmp_path):
    # 非幂等迁移：无「列是否已存在」守卫、且不吞 OperationalError
    bad_db = (tmp_path / "bad.db").as_posix()
    with _app_db(bad_db) as database:
        _create_legacy_tables(database)

        def bad_migration():
            database.session.execute(database.text(
                "ALTER TABLE books ADD COLUMN metadata_version INTEGER DEFAULT 0"
            ))
            database.session.commit()

        bad_migration()  # 首次成功补列
        with pytest.raises(OperationalError):
            bad_migration()  # 二次：duplicate column → 抛错（可复现失败）
        database.session.rollback()

    # 对照：真实 _migrate_database 在同样的旧库上二次运行不抛错且列唯一（幂等）
    good_db = (tmp_path / "good.db").as_posix()
    with _app_db(good_db) as database:
        _create_legacy_tables(database)
        _migrate_database(database)
        _migrate_database(database)
        assert _column_occurrences(database, "books", "metadata_version") == 1

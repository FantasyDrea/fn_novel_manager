# 飞牛书籍小说管理器 -- 全面优化实施计划

## 项目概览

基于 Flask + SQLAlchemy + SQLite 的书籍管理 Web 应用，打包为 fnOS FPK。经过全面代码审查，共计发现 **4 个 P0 紧急 BUG、6 个 P1 高优问题、6 个 P2 代码质量优化、8 个 P3 配置完善项**。

---

## 第一阶段：P0 紧急修复（BUG 类）

### P0-1: 修复 `_sync_alt_titles()` 导入路径错误

**文件**: `novel-manager/app/server/services/book_service.py` 第 290 行

**问题**: `from .book import AltTitle` 是相对 services 包的导入，但 AltTitle 定义在 models 包中，应改为 `from ..models.book import AltTitle`。当前错误使 alt_titles 更新功能完全不可用。

**修改**: 第 290 行改为 `from ..models.book import AltTitle`

---

### P0-2: 修复 `Book.to_dict()` 中 `self.shelves` 的 `lazy='dynamic'` 陷阱

**文件**: `novel-manager/app/server/models/book.py` 第 63 行、第 106 行

**问题**: `lazy='dynamic'` 使 `self.shelves` 返回查询对象而非列表，`if self.shelves` 永远为真，条件分支无意义。

**修改**: 将关系 lazy 策略改为 `lazy='select'`（与其他关系保持一致），`to_dict()` 中移除无意义的条件判断。

---

### P0-3: 修复 `_sync_book_status_shelf()` 覆盖所有书架关联

**文件**: `novel-manager/app/server/routes/main.py` 第 11-32 行

**问题**: 修改书籍状态时，先删除所有 shelf 关联再只添加新状态的关联，导致用户自定义分类关联丢失。

**修改**: 改为"检查存在、缺失则添加"策略，仅确保目标 shelf 关联存在，不删除其他关联。

---

### P0-4: 修复 `tag_service.py` `merge_tags()` 迭代时修改集合的问题

**文件**: `novel-manager/app/server/services/tag_service.py` 第 55-67 行

**问题**: 在循环中混合 update/delete 操作，可能产生主键冲突。

**修改**: 采用批量策略，先收集所有需要更新和删除的 ID，再一次性执行批量操作。

---

## 第二阶段：P1 高优先级修复

### P1-1: 修复 `gunicorn -w 2` 多 worker 与 SQLite 的冲突

**文件**: `novel-manager/cmd/main` 第 84 行

**问题**: SQLite 使用文件级锁，多进程并发写入触发 `database is locked` 错误。

**修改**: 改为 `gunicorn -w 1 --threads 4`，用多线程替代多进程。

---

### P1-2: 修复 `update_book()` 中 `author_sort` 可能被覆盖

**文件**: `novel-manager/app/server/services/book_service.py` 第 326-343 行

**问题**: 当请求只含 `authors` 不含 `author_sort` 时，可能错误覆盖用户已自定义的排序名。

**修改**: 增加 `'author_sort' not in data` 的守卫条件，且增加空列表保护。

---

### P1-3: 修复 `routes/reader.py` 中 `get_progress()` 重复调用

**文件**: `novel-manager/app/server/routes/reader.py` 第 53、70 行

**问题**: `get_progress()` 被调用两次，且第二次获取后未实际被模板使用。

**修改**: 合并为一次调用，当通过 URL 参数 `?chapter=N` 进入时延迟加载进度。

---

### P1-4: 修复导出文件临时清理在客户端断开时泄漏

**文件**: `novel-manager/app/server/routes/export.py`、`app/server/app.py`

**问题**: `after_this_request` 回调在客户端断开时不触发，临时文件残留。

**修改**: 在 `create_app()` 中添加启动时清理超过 1 小时的残留临时文件逻辑。

---

### P1-5: 修复 `cmd/main` 中 `pip install` 每次启动都执行

**文件**: `novel-manager/cmd/main` 第 39-46 行

**问题**: 每次启动都运行 pip install，造成启动延迟和网络依赖。

**修改**: 基于 requirements.txt 的 MD5 哈希做缓存，仅在文件变化时重新安装。

---

### P1-6: 修复 `routes/shelves.py` `api_add_book()` 未处理重复关联

**文件**: `novel-manager/app/server/services/shelf_service.py` 第 52-64 行

**问题**: 并发情况下 check-then-act 可能产生 IntegrityError。

**修改**: 添加 IntegrityError 异常处理，重复关联视为幂等操作返回 200。

---

## 第三阶段：P2 中优先级优化（冗余代码）

### P2-1: 提取公共 `_error_response()` 到共享模块

**涉及文件**: `routes/books.py`、`chapters.py`、`export.py`、`progress.py`、`shelves.py`、`tags.py`

**修改**: 创建 `utils/response_helpers.py`，6 个路由文件改为统一导入。

---

### P2-2: 删除 `utils/txt_splitter.py` 冗余模块

**文件**: `novel-manager/app/server/utils/txt_splitter.py` (687 行)

**问题**: 完整的 687 行分章模块完全未被任何生产代码调用。`upload_service.py` 使用自己的简化版 `_split_text_into_chapters()`。

**修改**: 
1. 删除 `txt_splitter.py`
2. `upload_service.py` 的 `_count_chinese_words()` 改用 `text_utils.count_words()`
3. 删除 `upload_service.py` 中冗余的 `_count_chinese_words()`

---

### P2-3: 消除 `routes/main.py` 中 `index()` 和 `search()` 的代码重复

**文件**: `novel-manager/app/server/routes/main.py`

**修改**: 提取 `_parse_list_params()` 和 `_render_book_list()` 公共函数。

---

### P2-4: 消除 `main.py` 与 `books.py` 的参数解析重复

**文件**: `routes/main.py`、`routes/books.py`

**修改**: 创建 `utils/request_helpers.py`，提取 `parse_book_list_params()` 供两处共用。

---

### P2-5: 消除 `app/run_dev.py` 与 `app/test_app.py` 的环境变量重复

**文件**: `novel-manager/app/run_dev.py`、`app/test_app.py`

**修改**: 创建 `app/server/dev_config.py`，提取 `setup_dev_env()` 函数。

---

### P2-6: 统一 `routes/reader.py` 使用 `chapter_service` 而非直接查询

**文件**: `novel-manager/app/server/routes/reader.py`

**修改**: 删除 `from ..models.chapter import Chapter` 直接导入，改为使用 `chapter_service.get_chapters()`。

---

## 第四阶段：P3 低优先级优化（FPK 配置）

### P3-1: `manifest` 添加多架构支持

**文件**: `novel-manager/manifest`

**修改**: `platform = x86,arm64,armv7`（纯 Python 应用不依赖特定架构）

### P3-2: `cmd/main` 显式导出 UPLOAD_DIR/LIBRARY_DIR 环境变量

**文件**: `novel-manager/cmd/main`

**修改**: 在启动 gunicorn 前显式导出所有数据目录环境变量

### P3-3: `cmd/main` 添加 python3/pip 失败的健壮错误处理

**文件**: `novel-manager/cmd/main`

**修改**: 在 `setup_venv()` 中添加 `command -v` 存在性检查和清晰的错误日志

### P3-4: `cmd/upgrade_init` 添加恢复说明

**文件**: `novel-manager/cmd/upgrade_init`

**修改**: 输出备份文件路径和恢复命令

### P3-5: `cmd/upgrade_callback` 添加数据库完整性验证

**文件**: `novel-manager/cmd/upgrade_callback`

**修改**: 添加 `PRAGMA integrity_check` 验证

### P3-6: `config/resource` 添加 compute 资源配置

**文件**: `novel-manager/config/resource`

**修改**: 添加 CPU 限制 2 核、内存限制 512Mi

### P3-7: `cmd/config_callback` sleep 改为轮询等待

**文件**: `novel-manager/cmd/config_callback`

**修改**: `sleep 1` 改为最多 10 秒的轮询等待进程完全退出

### P3-8: `cmd/main` APP_DIR 路径添加存在性检查

**文件**: `novel-manager/cmd/main`

**修改**: 在 `setup_venv()` 中添加 `APP_DIR` 目录存在性验证

---

## 实施顺序

| 阶段 | 编号 | 修改项 | 依赖 |
|------|------|--------|------|
| P0 | P0-1 | `_sync_alt_titles()` 导入修复 | 无 |
| P0 | P0-2 | `Book.to_dict()` shelves 修复 | 无 |
| P0 | P0-3 | `_sync_book_status_shelf()` 覆盖修复 | 无 |
| P0 | P0-4 | `merge_tags()` 迭代修复 | 无 |
| P1 | P1-1 | gunicorn worker 数修复 | 无 |
| P1 | P1-2 | `update_book()` author_sort 修复 | 无 |
| P1 | P1-3 | `reader.py` get_progress 去重 | 无 |
| P1 | P1-4 | 导出临时文件清理 | 无 |
| P1 | P1-5 | pip install 优化 | 无 |
| P1 | P1-6 | add_book 重复关联处理 | 无 |
| P2 | P2-1 | 提取公共 `error_response` | P0-4 之后 |
| P2 | P2-2 | 删除 `txt_splitter.py` | 无 |
| P2 | P2-3 | `main.py` index/search 去重 | P2-1 之后 |
| P2 | P2-4 | `main.py` 与 `books.py` 参数去重 | P2-3 之后 |
| P2 | P2-5 | `run_dev.py`/`test_app.py` 去重 | P2-1 之后 |
| P2 | P2-6 | `reader.py` 使用 chapter_service | P2-1 之后 |
| P3 | P3-1~8 | FPK 配置完善 | 无强依赖 |

## 验证总览

每个阶段的修改完成后需进行：
1. **P0 验证**: 针对每个 BUG 的专项功能测试 + 回归测试
2. **P1 验证**: 部署环境模拟测试 + 日志审查
3. **P2 验证**: 全功能回归测试 + 代码 Lint 检查
4. **P3 验证**: FPK 打包安装测试 + 资源监控

# 书籍小说管理器 全面升级实施计划

## 一、当前状态分析

### 现有架构
- **后端**：Flask 3.1 + SQLAlchemy 2.0 + SQLite，9 个蓝图，分层清晰
- **前端**：Jinja2 模板 + 原生 JS + 分层 CSS（豆包风格）
- **双重数据库**：`test_data/novel_manager.db`（开发用）+ `var/novel_manager.db`（FPK 打包产生的空库）
- **导出/下载**：EPUB 直接下载，TXT 纯文本下载（无封面/元数据）
- **下载弹窗**：仅显示已有格式的链接，不存在格式显示"暂无此格式文件"（disabled）
- **文件命名**：`_normalize_filename()` 保留上传时的原始文件名（可能是拼音），`_build_library_path()` 正确保留中文目录名
- **FPK 安装向导**：`wizard/install` 仅配置端口，无数据路径选择
- **数据初始化**：`dev_config.py` 直接创建目录和 DB，无路径识别逻辑
- **搜索**：`search_utils.py` 使用 pypinyin 做拼音搜索辅助（这是正确的用法，不需修改）

### 关键模型
- `Data` 表（`book_id`, `format`, `name`, `uncompressed_size`）：记录每种格式的文件信息
- `Book.path`：存储相对于 LIBRARY_FOLDER 的路径
- `Book.has_cover`：封面标志，封面统一命名为 `cover.jpg`

---

## 二、任务分解与实施步骤

### 任务 1：下载弹窗增强 — 格式转换与状态追踪

**文件**：`templates/book_detail.html`、`routes/export.py`、`services/export_service.py`、`models/book.py`

**改动**：

#### 1.1 Data 模型扩展 — 添加元数据版本号
在 `models/book.py` 的 `Data` 表新增字段：
```python
metadata_version = db.Column(db.Integer, default=0)
# 每次书籍元数据（作者/简介/封面/评分等）变更后递增书籍级别版本号
# Data.metadata_version < Book.metadata_version 时表示该格式已过时
```

在 `Book` 表新增字段：
```python
metadata_version = db.Column(db.Integer, default=0)
```

#### 1.2 格式转换 API
在 `routes/export.py` 新增：
- `POST /export/<book_id>/convert/<format>` — 将书籍内容转换为指定格式（EPUB/TXT）
  - 每次转换生成新文件，包含全部当前元数据
  - 更新 Data.metadata_version = Book.metadata_version

#### 1.3 格式状态检查 API
新增 `GET /export/<book_id>/formats-status`：
- 返回每种格式的状态：`available` / `not_available` / `outdated`（有格式但元数据未同步）
- 响应结构：`{ "formats": { "EPUB": "available", "TXT": "outdated" }, "supported": ["EPUB", "TXT"] }`

#### 1.4 前端弹窗改造
修改 `book_detail.html` 的下载弹窗（`download-modal`），根据格式状态显示不同 UI：
- **已有且最新（available）**：显示可点击的下载链接 + "已有此格式"标签
- **已有但过时（outdated）**：显示"内容已更新，点击重新生成"黄色提示
- **不存在（not_available）**：显示"点击生成此格式"按钮（调用转换 API），带 loading 状态

#### 1.5 元数据变更时自动标记格式过期
在 `routes/main.py` 的 `edit_book` 路由中，编辑成功后递增 `Book.metadata_version`，使所有已有格式自动过期。

---

### 任务 2：数据存储优化

#### 2.1 文件中文名存储
**文件**：`services/upload_service.py`、`services/export_service.py`

修改 `_normalize_filename()` 和文件命名逻辑：
```python
def _build_stored_filename(book: Book, format_type: str) -> str:
    """构建存储文件名：《书名》作者名.格式"""
    title = sanitize_chinese_filename(book.title)
    author = book.author_sort or 'Unknown'
    if author != 'Unknown':
        author = sanitize_chinese_filename(author)
        return f'《{title}》{author}.{format_type.lower()}'
    return f'《{title}》.{format_type.lower()}'
```

`_normalize_filename()` 保持不变作为回退，新增转换后的文件重命名逻辑：
- `_process_txt()` / `_process_epub()` / `add_content_to_book()` 中，文件复制后用中文名重命名
- 更新 `Data.name` 字段

#### 2.2 TXT 导出改为 ZIP 压缩包
**文件**：`routes/export.py`、`services/export_service.py`

修改 `export_to_txt()`：
- 实际生成 ZIP 文件（使用 Python 标准库 `zipfile`）
- ZIP 内容结构：
  ```
  《书名》作者名.zip
  ├── 《书名》作者名.txt      # 纯文本内容（UTF-8-BOM）
  ├── 《书名》作者名_封面.jpg  # 封面图片（如果有）
  └── metadata.json            # 元数据 JSON（作者/简介/标签/评分等）
  ```
- MIME 类型从 `text/plain` 改为 `application/zip`
- 路由 `_build_download_name()` 中 TXT 扩展名改为 `.zip`

#### 2.3 EPUB 导出也包含完整元数据
- 已有的 `epub_builder.py` 已包含大部分元数据，补充：标签、评分、别名
- 确保 EPUB 内含有的元数据是最完整的

#### 2.4 封面文件命名
**文件**：`services/upload_service.py`

修改 `_process_epub()` 中封面保存逻辑：
```python
# 封面保存为：《书名》作者名_封面.jpg
cover_filename = f'《{safe_title}》{safe_author}_封面.jpg'
cover_path = os.path.join(library_path, cover_filename)
```

同时支持读取旧格式 `cover.jpg`（向后兼容）。

---

### 任务 3：FPK 安装引导 — 数据存放路径选择

**文件**：`wizard/install`

在安装向导中增加数据路径选择步骤：
```json
{
  "stepTitle": "数据存放位置",
  "items": [
    {
      "type": "text",
      "field": "wizard_data_dir",
      "label": "数据存储路径",
      "initValue": "",
      "helpText": "书籍文件、封面和数据库将存放在此目录。留空则使用默认系统目录。建议选择有足够空间的路径。"
    }
  ]
}
```

在 `cmd/main` 的 `start_process()` 中：
- 读取 `settings.conf` 中的 `DATA_DIR` 配置项
- 设置环境变量 `CUSTOM_DATA_DIR`
- 创建必要子目录

在 `config.py` 中：
- 新增读取 `CUSTOM_DATA_DIR` 环境变量，优先级高于 `DATA_DIR`

在 `cmd/config_callback`（如果不存在则创建）：
- 处理安装向导的表单提交，将 `wizard_data_dir` 写入 `settings.conf`

---

### 任务 4：后端路径识别与数据迁移

**文件**：新建 `services/data_migration.py`

#### 4.1 数据完整性检查
```python
def check_data_integrity(data_dir: str) -> dict:
    """检查数据目录是否完整
    
    Returns:
        {
            'status': 'complete' | 'empty' | 'partial',
            'has_db': bool,
            'has_uploads': bool,
            'has_library': bool,
            'book_count': int,
            'orphan_files': list[str],  # 库中存在但 DB 中无记录的文件
            'missing_files': list[str],  # DB 中有记录但文件已丢失的条目
        }
    """
```

#### 4.2 空数据初始化
```python
def init_empty_data(data_dir: str):
    """创建全新数据库和数据目录"""
    os.makedirs(data_dir, exist_ok=True)
    os.makedirs(os.path.join(data_dir, 'uploads'), exist_ok=True)
    os.makedirs(os.path.join(data_dir, 'library'), exist_ok=True)
    # 数据库表由 Flask 自动创建
```

#### 4.3 部分数据修复
```python
def repair_partial_data(data_dir: str):
    """扫描已有数据并修复缺失部分"""
    # 1. 扫描 library/ 目录，对找到的文件尝试匹配到书籍
    # 2. 清理 DB 中指向不存在文件的 Data 记录
    # 3. 重新统计书籍字数/章节数
```

#### 4.4 集成到启动流程
在 `app.py` 的 `create_app()` 中，初始化数据库之前调用：
```python
from .services.data_migration import check_data_integrity, init_empty_data, repair_partial_data
status = check_data_integrity(current_app.config.get('LIBRARY_FOLDER', ''))
if status['status'] == 'empty':
    init_empty_data(data_dir)
elif status['status'] == 'partial':
    repair_partial_data(data_dir)
```

---

### 任务 5：数据库清理

**当前状态**：
- `test_data/novel_manager.db` — 开发测试数据库（包含测试数据）
- `var/novel_manager.db` — FPK 打包结构产生的空/冗余数据库

**操作**：
1. 删除 `var/novel_manager.db`
2. 如果 `var/` 目录为空，一并删除
3. 在 `.trae/documents/` 中记录清理日志

---

### 任务 6：代码审计与广告过滤方案

#### 6.1 已知问题检查清单

| 类别 | 检查项 | 涉及文件 |
|------|--------|----------|
| **安全** | SQL 注入（SQLAlchemy ORM 已防护，但需检查原生 SQL） | 全项目 |
| **安全** | 路径遍历攻击（`book_service.py` 已有 `_validate_library_path`） | 已处理 |
| **安全** | XSS 防护（`text_utils.py` `sanitize_html` + Jinja2 自动转义） | 已处理 |
| **安全** | CSRF 保护（`security.py`） | 已处理 |
| **安全** | 文件上传类型校验（应有 MIME + 扩展名双重检查） | `upload_service.py` |
| **性能** | N+1 查询问题（Book 模型使用了 `joined`/`select` 懒加载，需审计列表查询） | `book_service.py` |
| **性能** | 大文件内存占用（TXT 全文读入内存，大文件可能 OOM） | `upload_service.py` |
| **性能** | 章节内容 Text 字段查询优化（阅读器逐章加载已有优化） | 已处理 |
| **稳定性** | 事务边界模糊（`process_upload` 中 flush 后可能失败导致部分数据残留） | `upload_service.py` |
| **稳定性** | 并发上传冲突（使用 UUID 临时文件，需验证有无竞态） | `routes/export.py` |
| **代码质量** | 大量重复代码（`add_content_to_book` 与 `_process_epub` 中章节提取逻辑几乎完全重复） | `upload_service.py` |
| **代码质量** | 魔法数字（如 `ITEM_DOCUMENT = 9` 硬编码） | `upload_service.py` 多处 |

#### 6.2 需立即修复的问题

1. **文件上传类型校验加强**（`upload_service.py` `process_upload()`）
   - MIME 检测 + 扩展名校验双重确认，拒绝不一致的文件

2. **事务原子性**（`upload_service.py`）
   - 将 `process_upload` 整体包裹在 `try/except` 中，失败时回滚

3. **路径安全加固**（`services/book_service.py` 和 `upload_service.py`）
   - 确保所有文件操作路径都在 LIBRARY_DIR 范围内

4. **大文件分块处理**（`upload_service.py`）
   - TXT 大于 50MB 时使用流式逐行读取，避免一次加载到内存

5. **代码去重**（`upload_service.py`）
   - 抽取 `_process_epub()` 和 `add_content_to_book()` 中的 EPUB 章节提取公共逻辑

#### 6.3 智能广告/乱码过滤方案初稿

**问题分析**：用户上传的 TXT/EPUB 文件常包含：
- 网站广告语（"更多精彩小说尽在..."、"请记住本站网址..."、"本章未完请点击下一页..."）
- URL 链接
- HTML/JS 残留代码
- 章节间重复的导航文本

**方案设计**（分阶段实现）：

**阶段一：基于规则的即时过滤**
在 `_split_text_into_chapters()` 之后，对每章内容执行：
```python
def filter_ad_content(text: str) -> str:
    """基于规则的广告内容过滤"""
    # 规则1: 移除含特定关键词的行
    ad_patterns = [
        r'.*(更多|精品|热门|推荐).*(小说|书籍|阅读|在线).*',
        r'.*请(记住|收藏|关注).*(本站|网址|网站).*',
        r'.*(www\.|https?://|http://).+',
        r'.*(QQ|微信).*(群|号).*',
        r'.*(未完待续|本章未完|点击下一页|下一页).*',
        r'.*(如果喜欢|如果觉得).*(请|欢迎).*',
    ]
    # 规则2: 移除连续的纯符号行（乱码）
    # 规则3: 移除完全相同的段落（重复广告）
    # 规则4: 移除过短的异常行
```
- **启用方式**：默认开启温和模式（仅移除明显广告），用户可在设置中选择"强力模式"
- **位置**：在 `upload_service.py` 中新增 `utils/ad_filter.py`

**阶段二：统计智能检测**
- 对全书内容分析，统计高频行/短语
- 自动识别跨章节重复出现的可疑句子（如同一段话在每章末尾出现）
- 标记但不自动删除，让用户确认

**阶段三：用户自定义规则**
- 在管理界面提供正则表达式输入框
- 用户可添加自己的过滤规则
- 规则持久化到数据库

---

## 三、文件变更汇总

| 文件 | 操作 | 说明 |
|------|------|------|
| `models/book.py` | 编辑 | Data 表新增 metadata_version，Book 表新增 metadata_version |
| `services/export_service.py` | 编辑 | TXT 改为 ZIP 导出；新增格式转换函数 |
| `routes/export.py` | 编辑 | 新增 convert 和 formats-status API；TXT MIME 改 zip |
| `services/upload_service.py` | 编辑 | 文件中文名存储；类型校验加强；事务原子性；代码去重 |
| `templates/book_detail.html` | 编辑 | 下载弹窗重构（格式状态 + 转换按钮） |
| `wizard/install` | 编辑 | 新增数据路径选择步骤 |
| `cmd/main` | 编辑 | 读取自定义数据路径环境变量 |
| `cmd/config_callback` | 新建 | 处理安装向导表单向 settings.conf 写入 |
| `config.py` | 编辑 | 支持 CUSTOM_DATA_DIR |
| `services/data_migration.py` | 新建 | 数据完整性检查/初始化/修复 |
| `app.py` | 编辑 | 启动时调用数据迁移检查 |
| `utils/ad_filter.py` | 新建 | 广告/乱码过滤工具 |
| `utils/text_utils.py` | 编辑 | 新增 sanitize_chinese_filename 工具函数 |
| `static/js/pages/book-detail.js` | 编辑 | 下载弹窗格式转换交互逻辑 |
| `static/css/components/modals.css` | 编辑 | 下载弹窗新样式（状态标签、转换按钮） |

---

## 四、执行顺序

1. **先清理**：删除 `var/novel_manager.db`（任务 5）
2. **基础设施**：Data 模型扩展 + 路径识别模块（任务 4 + 任务 1.1）
3. **核心功能**：中文文件名存储 + ZIP导出（任务 2）
4. **界面改造**：下载弹窗重构（任务 1.2~1.5，依赖任务 1.1 和任务 2）
5. **打包适配**：FPK 安装向导（任务 3）
6. **安全加固**：上传校验 + 事务原子性 + 代码去重（任务 6.2）
7. **广告过滤**：ad_filter.py 实现 + 集成（任务 6.3 阶段一）

---

## 五、验证要点

1. 上传中文名文件的 EPUB → 库中存储为 `《书名》作者名.epub`
2. 下载 TXT → 得到 `.zip` 文件，解压后有 TXT + 封面 + metadata.json
3. 编辑元数据后 → 下载弹窗中格式显示"内容已更新"
4. 点击转换按钮 → 生成新格式并自动开始下载
5. FPK 安装向导 → 可选择数据路径
6. 第一次启动（无数据）→ 自动创建空白数据库
7. 存在旧数据 → 自动识别并加载，不覆盖
8. 上传含广告的 TXT → 广告行被过滤

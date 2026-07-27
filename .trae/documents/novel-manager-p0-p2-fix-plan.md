# NovelManager P0+P1+P2 全面修复计划

## 概述

基于 2026-07-25 全项目审查报告，对 8 项 P0/P1/P2 问题分批修复。按优先级分 3 批执行，每批结束后运行相关测试验证。

| 批次 | 优先级 | 问题数 | 涉及模块 |
|------|--------|--------|----------|
| 第一批 | P0 | 2 | routes/main.py, reader.js |
| 第二批 | P1 | 3 | upload_service.py, app.py, tests/ |
| 第三批 | P2 | 3 | upload_service.py, reader.js, reader.html |

---

## 第一批：安全准入 + 核心功能 (P0)

### 修复 #1：表单路由缺少管理员权限检查

**现状**：
- `routes/main.py:edit_book` (POST /book/<id>/edit) 无 `@require_admin` 装饰器
- `routes/main.py:delete_book_page` (POST /book/<id>/delete) 无 `@require_admin` 装饰器
- 对比：API 端点 `routes/books.py:delete_book` (DELETE /api/books/<id>) 已正确添加 `@require_admin`

**影响**：任意通过网关认证的用户可编辑/删除任意书籍。

**修复方案**：
1. 在 `routes/main.py` 中导入 `require_admin`
2. 为 `edit_book()` 函数添加 `@require_admin` 装饰器
3. 为 `delete_book_page()` 函数添加 `@require_admin` 装饰器

**验证**：现有 `test_security.py` 已有完整的 `require_admin` 单元测试，装饰器本身行为已验证。部署后手动确认：
- 非管理员用户访问编辑/删除表单路由返回 401
- 管理员正常操作不受影响

**文件变更**：仅 `novel-manager/app/server/routes/main.py`（2 行新增 + 1 行导入）

---

### 修复 #8：阅读器页面未保存阅读进度

**现状**：
- 后端 API `/api/reading/progress` (POST) 已完全就绪（`routes/progress.py`），支持新建/更新
- `templates/base.html` 已全局注入 CSRF Token，前端 AJAX 自动携带
- 但 `static/js/pages/reader.js` 中**没有任何调用**进度保存 API 的代码
- 用户阅读时进度仅存在于服务端按需查询（`/read/<book_id>` 进入时恢复），不自动保存

**影响**：用户阅读后刷新页面、重新进入同一本书，所有阅读位置丢失。

**修复方案**：
1. 在 `reader.js` 的 `navigateChapter()` 函数中，章节切换前先保存当前进度
2. 在页面 `beforeunload` 事件中保存当前滚动位置和进度
3. 添加定时自动保存（每 30 秒），在内容区域有滚动活动时触发

**实现细节**：
- 导航保存：在 `navigateChapter(direction)` 顶部添加 `saveCurrentProgress()` 调用
- 离开保存：`window.addEventListener('beforeunload', saveCurrentProgress)`（使用 `navigator.sendBeacon` 保证可靠性）
- 定时保存：`setInterval(saveCurrentProgress, 30000)`，仅在页面可见且用户有交互时触发
- 滚动进度计算：基于 `reader-content-area` 的 `scrollTop / (scrollHeight - clientHeight)` 转换为百分比

**验证**：
- 阅读某章节并滚动，刷新页面后自动恢复到同一章节
- 翻到下一章，返回上一章，进度保持
- 关闭标签页后重新打开，进度恢复

**文件变更**：仅 `novel-manager/app/server/static/js/pages/reader.js`（约 40 行新增）

---

## 第二批：代码质量 + 运维 + 测试 (P1)

### 修复 #5：EPUB 章节提取代码重复

**现状**：
- `upload_service.py:_extract_epub_chapters()` (第 308-471 行) 和 `upload_service.py:add_content_to_book()` 内 EPUB 处理 (第 591-691 行) 存在 ~80 行近乎相同的代码
- 重复代码包括：导航页跳过关键词、简介页检测、标题提取、body 提取、章节标题剥离、广告过滤
- `_extract_epub_chapters` 直接写 DB + 更新 book 统计，而 `add_content_to_book` 的函数内 EPUB 分支也独立操作 DB

**修复方案**：
1. 将共通的「EPUB 文档 → 章节 dict 列表」逻辑抽取为独立函数 `_parse_epub_documents(epub_book, book_description, existing_chapter_count)`
2. 该函数返回 `list[dict]`（title/content/word_count），**不涉及 DB 操作**
3. `_extract_epub_chapters()` 和 `add_content_to_book()` 的 EPUB 分支均调用该函数，各自处理 DB 写入差异
4. 函数签名：
```python
def _parse_epub_documents(epub_book, book_description: str = '', current_index: int = 0) -> list[dict]:
    """返回: [{'title': str, 'content': str, 'word_count': int}, ...]"""
```

**验证**：
- 上传 EPUB 文件→章节数/字数与修复前一致
- 为已有书籍上传 EPUB 正文→替换成功
- 重新分章 EPUB→正常

**文件变更**：仅 `novel-manager/app/server/services/upload_service.py`（重构，不改变行为）

---

### 修复 #9：日志系统未配置

**现状**：
- 所有模块使用 `logging.getLogger(__name__)` 但 `create_app()` 从未配置 root logger 或应用级 handler
- 生产环境 (gunicorn) 下日志可达性依赖外部配置，可能丢失

**修复方案**：
1. 在 `create_app()` 开头调用 `_configure_logging(app)` 私有函数
2. 配置内容：
   - 开发模式 (`DEV_MODE=true`)：向 stderr 输出，级别 DEBUG（console handler）
   - 生产模式：向 stderr 输出，级别 WARNING（gunicorn 会捕获 stderr）
   - 统一格式：`%(asctime)s [%(levelname)s] %(name)s: %(message)s`
   - 第三方库（SQLAlchemy、Flask）级别设为 WARNING 避免噪音

```python
def _configure_logging(app):
    import sys
    from ..config import DEV_MODE
    level = logging.DEBUG if DEV_MODE else logging.WARNING
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    ))
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)
    # 抑制第三方库噪音
    logging.getLogger('sqlalchemy').setLevel(logging.WARNING)
    logging.getLogger('werkzeug').setLevel(logging.WARNING)
```

**验证**：
- 开发模式下启动服务，控制台可见 DEBUG 级日志
- 生产模式下只输出 WARNING 及以上

**文件变更**：仅 `novel-manager/app/server/app.py`（约 20 行新增）

---

### 修复 #12：关键路由/服务测试覆盖补充

**现状**：以下高风险路径无测试覆盖：
- `export_service.py` 导出逻辑
- `routes/export.py` 导出路由
- `routes/progress.py` 进度保存 API
- `text_utils.py:sanitize_html` XSS 防护
- `search_utils.py` 拼音匹配 / 同义词扩展
- `main.py:edit_book` / `main.py:delete_book_page` 表单路由

**修复方案**（分步、只补关键缺口）：

1. **导出服务单元测试** (`tests/test_export.py`——新建)：
   - `test_export_to_epub_creates_valid_file`：创建含章节的书籍→导出 EPUB→验证文件存在、大小 > 0
   - `test_export_to_epub_raises_on_missing_book`：不存在的 book_id→抛出 ValueError
   - `test_export_to_epub_raises_on_no_chapters`：有书无章节→抛出 ValueError
   - `test_export_to_txt_creates_valid_zip`：导出 ZIP→验证含 .txt、metadata.json
   - `test_convert_to_format_dispatches`：convert_to_format 正确分发

2. **HTML 消毒单元测试** (`tests/test_text_utils.py`——追加)：
   - `test_sanitize_html_removes_script_tags`
   - `test_sanitize_html_removes_onclick_attrs`
   - `test_sanitize_html_preserves_safe_tags`
   - `test_sanitize_html_blocks_javascript_href`

3. **搜索增强单元测试** (`tests/test_search_utils.py`——新建)：
   - `test_build_search_terms_splits_by_delimiters`
   - `test_pinyin_expansion_for_chinese`
   - `test_synonym_expansion`
   - `test_search_term_groups_and_or_logic`

4. **进度 API 端到端测试** (`tests/test_progress.py`——新建)：
   - `test_save_new_progress`
   - `test_update_existing_progress`
   - `test_get_nonexistent_progress_returns_404`

**验证**：
```bash
cd novel-manager/app/server
.venv/Scripts/python.exe -m pytest tests/test_export.py tests/test_search_utils.py tests/test_progress.py tests/test_text_utils.py -v
```

**文件变更**：
- 新建 `tests/test_export.py`（约 80 行）
- 新建 `tests/test_search_utils.py`（约 60 行）
- 新建 `tests/test_progress.py`（约 60 行）
- 追加 `tests/test_text_utils.py`（约 40 行）

---

## 第三批：死代码清理 + 阅读体验 (P2)

### 修复 #3：MIME 分发逻辑死代码

**现状**：`upload_service.py:process_upload()` 第 749-751 行：
```python
if mime_type == 'text/plain' or ext == '.txt':
    if ext != '.txt' and mime_type != 'text/plain':
        raise ValueError(...)  # 永远不可达
```
外层的 `or` 条件保证至少一个为 True 才能进入分支，内层 `if` 要求两者都非预期值——与外层互斥。

**修复方案**：
- 删除第 749-751 行不可达的 `if` 块及其抛出语句
- 将 MIME 分发简化为清晰的 if/elif 结构：
```python
if mime_type == 'text/plain' or ext == '.txt':
    return _process_txt(file_path, original_filename, chapter_regex, chapter_regex_group)
elif mime_type == 'application/epub+zip' or ext == '.epub':
    return _process_epub(file_path, original_filename)
else:
    raise ValueError(f"不支持的文件类型: {mime_type} ({original_filename})")
```

**验证**：
- 现有 `test_upload_validation.py` 中 `TestProcessUploadMimeValidation` 全部通过
- 上传合法 TXT/EPUB 正常工作

**文件变更**：仅 `novel-manager/app/server/services/upload_service.py`（删除 ~10 行）

---

### 修复 #4：封面提取无效代码

**现状**：`upload_service.py:_extract_epub_cover()` 第 277-279 行：
```python
for guide_item in epub_book.get_metadata('OPF', 'guide'):
    pass
```
无任何实际逻辑，仅执行一个空遍历。

**修复方案**：
- 直接删除第 277-279 行
- 或替换为注释说明「OPF guide 方式保留用于未来扩展」

**文件变更**：仅 `novel-manager/app/server/services/upload_service.py`（删除 3 行）

---

### 修复 #16：阅读器 AJAX 翻页

**现状**：
- `reader.js:navigateChapter()` 使用 `window.location.href` 整页刷新
- 每次翻页重新加载整个阅读器页面（模板 + CSS + JS），体验不流畅
- 阅读设置（字号/主题/宽度）通过 localStorage 恢复，但整页刷新有闪烁

**修复方案**：
1. 在 `reader.html` 的 `reader-content` 区域添加一个 `#reader-ajax-target` 包裹层
2. 在 `reader.js` 中新增 `loadChapterAjax(chapterIndex)` 函数：
   - 调用 `GET /api/chapters/<book_id>/<chapter_index>` 获取章节 JSON
   - 使用 `fetch` + DOM 替换更新标题、内容、进度条
   - 使用 `history.pushState` 更新 URL（支持浏览器前进/后退）
3. 修改 `navigateChapter()`：优先使用 AJAX 加载，失败时回退到整页刷新
4. 监听 `popstate` 事件处理浏览器前进/后退
5. 顶部工具栏标题同步更新

**实现要点**：
```javascript
async function loadChapterAjax(chapterIndex) {
  const resp = await fetch(`/api/chapters/${bookId}/${chapterIndex}`);
  const data = await resp.json();
  // 更新标题
  document.querySelector('.chapter-title').textContent = data.title;
  // 更新内容（保留 safe_content 过滤后的 HTML）
  document.querySelector('#reader-content .chapter-body').innerHTML = data.content;
  // 更新进度条
  updateProgress(chapterIndex, data.total_chapters);
  // 更新 URL
  history.pushState({chapter: chapterIndex}, '', `?chapter=${chapterIndex}`);
  // 更新工具栏标题
  updateToolbarTitle(chapterIndex, data.title);
  // 保存进度
  saveCurrentProgress(chapterIndex);
  // 滚动到顶部
  document.getElementById('reader-content-area').scrollTop = 0;
}
```

**验证**：
- 点击下一章/上一章，内容无闪烁切换
- 浏览器前进/后退按钮正常工作
- 工具栏标题/进度条同步更新
- 离线/网络错误时回退到整页刷新

**文件变更**：
- `novel-manager/app/server/templates/reader.html`（内容区域结构调整）
- `novel-manager/app/server/static/js/pages/reader.js`（核心逻辑重写，约 60 行新增）

---

## 文件变更汇总

| 文件 | 批次 | 变更类型 | 预计行数 |
|------|------|----------|----------|
| `routes/main.py` | 1 | 新增 + 修改 | +3 |
| `static/js/pages/reader.js` | 1+3 | 新增 | +100 |
| `services/upload_service.py` | 2+3 | 重构 + 删除 | ~40 |
| `app.py` | 2 | 新增 | +20 |
| `tests/test_export.py` | 2 | 新建 | ~80 |
| `tests/test_search_utils.py` | 2 | 新建 | ~60 |
| `tests/test_progress.py` | 2 | 新建 | ~60 |
| `tests/test_text_utils.py` | 2 | 追加 | +40 |
| `templates/reader.html` | 3 | 修改 | ~15 |

**总计**：修改 9 个文件，变更约 420 行。

---

## 执行顺序与验证

### 每批后的验证命令

```bash
cd novel-manager/app/server

# 第一批验证
.venv/Scripts/python.exe -m pytest tests/test_security.py -v

# 第二批验证
.venv/Scripts/python.exe -m pytest tests/test_export.py tests/test_search_utils.py tests/test_progress.py tests/test_text_utils.py tests/test_upload_validation.py -v

# 第三批验证
.venv/Scripts/python.exe -m pytest tests/test_upload_validation.py -v

# 最终全量回归
.venv/Scripts/python.exe -m pytest -v
```

### 开发服务器验证
每批完成后启动开发服务器 (`python run_dev.py`)，在浏览器中手动验证关键流程。

---

## 假设与决策

1. **CSRF 保护**：`base.html` 已全局注入 CSRF Token 到所有 AJAX 请求，因此表单端点只需补充 `@require_admin` 即可满足安全要求。HTML 表单模板（`book_detail.html`）已包含 `<input type="hidden" name="csrf_token">`。
2. **日志输出**：统一使用 stderr 而非文件，因为 gunicorn 会捕获 stderr 并转发到其日志系统。符合 fnOS 应用容器化部署惯例。
3. **AJAX 翻页降级**：当 AJAX 请求失败（网络错误/超时）时回退到整页刷新，确保功能不中断。
4. **测试不触及数据库状态**：新建的测试文件遵循项目惯例（`conftest.py` 用临时数据目录），相互隔离。
5. **修复 #5 不改变 EPUB 处理行为**：仅为代码结构重构，输入输出保持一致。

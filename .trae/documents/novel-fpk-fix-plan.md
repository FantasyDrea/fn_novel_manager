# 书籍小说管理器 — 功能补全与问题修复计划

## 一、审查总结

代码审查发现 **16 个问题**，其中 **6 个致命**、**4 个高优先级**、**4 个中等**、**2 个低优先级。核心原因是前后端分头开发未做集成联调，导致模板变量名与路由传入数据不一致。

## 二、致命问题修复（6项）

### 2.1 reader.html 模板变量名修正
**文件**: `templates/reader.html`
- `chapter` → `current_chapter`（当前章节数据）
- `chapters` → `chapter_list`（章节列表）
- `chapter.index` → `chapter_index`
- `ch.index` → `ch.index_num`
- `book.title` → 保留（book 由路由传入）
- 第23行 `data-total-chapters` 改用 `total_chapters`

### 2.2 index.html 模板变量与辅助函数
**文件**: `templates/index.html` + `app.py`
- `tags` → `all_tags`
- `series` → `all_series`
- `pagination.pages` → `pagination.total_pages`
- 在 `app.py` 中注册 `update_filter(**kwargs)` 和 `paginate_url(page_num)` 作为 Jinja 全局函数，保留当前所有查询参数
- 修复分页按钮 `has_prev`/`has_next` 判断逻辑（基于 `page > 1` 和 `page < total_pages`）

### 2.3 book_detail.html 缺失字段
**文件**: `templates/book_detail.html`
- 路由需传入 `chapters` 变量（章节列表）
- `book.cover_url` → 无此字段，使用占位图
- `book.download_epub` / `book.download_txt` → 直接使用 `book.formats` 列表判断
- `book.added_date` → `book.timestamp`
- `book.total_words` → `book.word_count`
- 格式遍历 `{{ fmt }}` → `{{ fmt.format }}`
- 作者遍历 `{{ author }}` → `{{ author.name }}`
- 标签遍历 `{{ tag }}` → `{{ tag.name }}`
- `author|join(', ')` → 先用 map 提取 name

### 2.4 搜索参数名统一
**文件**: `templates/base.html` + `routes/main.py`
- 统一使用 `search` 作为搜索参数名（修改 base.html 和 book_detail.html 中的 `q` → `search`）

### 2.5 book_card.html 组件作者字段
**文件**: `templates/components/book_card.html`
- `book.author` → `book.authors[0].name`（取第一个作者）

### 2.6 阅读器 TOC url_for 参数
**文件**: `templates/reader.html` → 章节导航链接修正为 `reader.read_book` + `chapter=ch.index_num`

## 三、高优先级功能补全（4项）

### 3.1 EPUB 上传后提取章节
**文件**: `services/upload_service.py`
- `_process_epub()` 中通过 ebooklib 遍历 spine 中的 XHTML 条目，提取每个章节的标题和正文
- 将提取的章节内容以 HTML 格式存入 Chapter 表

### 3.2 封面图片路由
**文件**: `routes/books.py`
- 新增 `GET /api/books/<book_id>/cover` 路由，返回 JPG 封面图
- `Book.to_dict()` 补充 `cover_url` 字段

### 3.3 阅读器 JS URL 修正
**文件**: `templates/reader.html` 内联 JS
- 章节跳转 URL 改为 `/read/{bookId}?chapter={newIndex}`
- 硬编码的 `/book/` + bookId 改为通过 data 属性传递的 URL

### 3.4 编辑表单 publisher 字段
**文件**: `routes/main.py` `edit_book()`
- 添加对 `publisher` 表单字段的处理

## 四、中等优先级修复（4项）

### 4.1 排序参数映射
**文件**: `templates/index.html`
- 排序下拉的值映射：`recent`→`timestamp`, `title`→`title`, `author`→`author_sort`, `rating`→`rating`

### 4.2 book_detail.html 路由补全
**文件**: `routes/main.py`
- `book_detail()` 路由新增传入 `chapters` 变量（通过 book_service 或 chapter_service 获取）

### 4.3 表单 action URL 验证
**文件**: `templates/upload.html`
- 上传表单的 action 确认指向正确的 API 端点

### 4.4 分页状态键名统一
**文件**: `templates/index.html`
- 将 `pagination.pages` → `pagination.total_pages`，用 `page > 1` 判断 has_prev

## 五、低优先级清理（2项）

### 5.1 删除零散独立 JS 模块
- 独立的 reader-*.js 模块与内联 JS 冲突且未被加载，保留内联 JS（功能完整），删除独立模块文件

### 5.2 reader.html CSS 主题加载清理
- 确认主题 CSS 文件与 JS class 切换一致，移除冗余引用

## 六、实施步骤

### 步骤1：修复 reader.html（致命）
- 全面修正模板变量名
- 修正 TOC 导航 url_for 参数
- 修正内联 JS 中的 URL 构造

### 步骤2：修复 index.html + 添加 Jinja 辅助函数（致命）
- 修正模板变量名（tags→all_tags, series→all_series, pagination.pages→total_pages）
- 在 app.py 中注册 update_filter 和 paginate_url 全局函数
- 修正分页按钮逻辑

### 步骤3：修复 book_detail.html（致命）
- 路由传入 chapters 变量
- 修正所有不存在的字段引用
- 修正格式/作者/标签的遍历渲染

### 步骤4：统一搜索参数名（致命）
- base.html + book_detail.html 中 `q` → `search`

### 步骤5：修复 book_card.html（致命）
- author 字段引用修正

### 步骤6：EPUB 章节提取 + 封面路由（高）
- 扩展 upload_service._process_epub()
- 新增 cover API 路由
- 补充 to_dict() 的 cover_url

### 步骤7：排序映射 + publisher 编辑（中）
- index.html 排序下拉 value 映射
- main.py edit_book() 添加 publisher

### 步骤8：清理独立 JS 模块（低）
- 删除 static/js/reader-*.js 四个文件

### 步骤9：重启验证
- 重启服务器，测试首页、上传页、阅读器的完整流程

## 七、涉及文件清单

| 文件 | 修改类型 |
|------|----------|
| `templates/reader.html` | 大幅修正（变量名、JS URL、TOC 链接） |
| `templates/index.html` | 修正（变量名、分页、排序、辅助函数调用） |
| `templates/book_detail.html` | 修正（缺失字段、遍历方式、搜索参数） |
| `templates/base.html` | 修正（搜索参数名 q→search） |
| `templates/upload.html` | 验证（可能无需改） |
| `templates/components/book_card.html` | 修正（author 字段） |
| `app.py` | 新增 Jinja 全局函数 |
| `routes/main.py` | 修正（搜索参数、publisher、chapters 传入） |
| `routes/books.py` | 新增（封面路由） |
| `services/upload_service.py` | 扩展（EPUB 章节提取） |
| `models/book.py` | 新增强（to_dict 补充 cover_url） |
| `static/js/reader-*.js` | 删除 |

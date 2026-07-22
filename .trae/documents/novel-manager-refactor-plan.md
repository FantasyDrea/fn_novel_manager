# 书籍管理器 — 书架功能与模块化重构计划

## 一、总体目标

1. 新增书架管理功能（创建、删除、书籍移入/移出）
2. 新增标签管理中心（独立管理页，支持 CRUD）
3. 代码模块化重构（CSS 拆分 + JS 提取 + 变量统一）
4. 每步完成后运行验证

## 二、当前状态分析

### 问题1：CSS 架构混乱
- `main.css` 1772 行单文件，难以维护
- `base.html` 内联 `<style>` 480 行，定义了一套与 main.css 不同命名的变量（`--text`/`--bg`/`--border-light` 等），存在双套变量体系
- 两处 `:root` 定义部分重叠，优先级依赖加载顺序

### 问题2：JS 全部内联在模板中
- `upload.html`（170行）、`book_detail.html`（55行）、`index.html`（15行）、`reader.html`（200行）各有内联 `<script>` 块
- 无法复用、无法压缩、无法独立测试

### 问题3：无书架功能
- 当前只有 Tag/Series 两种分组方式
- 书架是用户自定义的书籍集合，语义不同于标签

### 问题4：标签无管理入口
- 标签仅通过书籍编辑表单（逗号分隔输入）创建/关联
- 无法重命名、删除、合并标签

## 三、实施计划

### 阶段一：CSS 变量统一 + 模块化拆分

#### 步骤1.1：统一 CSS 变量到 `core/variables.css`
**新建文件**: `static/css/core/variables.css`
- 合并 main.css `:root`（第9-84行）和 base.html `:root`（第15-31行）的全部变量
- 消除二义性：`--text`/`--text-secondary`/`--text-muted`/`--bg`/`--card-bg` 等别名仅保留一份定义，通过注释标注映射关系
- `--border-light` 独立定义为 `color-mix(in srgb, var(--border) 50%, transparent)`
- `--sidebar-width: 248px` 作为布局级变量保留
- 保留语义清晰的变量名（`--radius-input` 和 `--radius-md` 虽然值相同但语义不同，都保留）

#### 步骤1.2：拆分 main.css 为模块文件
**新建目录与文件**:
```
static/css/
  core/
    variables.css    # :root 唯一变量定义
    reset.css        # body/navbar 基础重置（main.css 86-135行）
  layout/
    navbar.css       # 导航栏（main.css + base.html 样式合并）
    sidebar.css      # 侧边栏（main.css + base.html 样式合并）
    main-layout.css  # .app-layout/.app-content（base.html 样式迁移）
    detail-layout.css# 详情页布局（main.css 846-1012行）
  components/
    buttons.css      # 按钮/Pill 按钮（main.css 294-395行 + base.html .btn-pill）
    forms.css        # 表单控件（main.css 397-468行）
    tags.css         # 标签/徽章（main.css 469-573行）
    cards.css        # 图书卡片 + 列表表格（main.css 646-843行 + base.html 表格样式）
    tables.css       # 数据表格（main.css 1015-1097行 + base.html .data-table）
    modals.css       # 模态框（main.css 1220-1295行）
    upload.css       # 上传区域（main.css 1298-1356行）
    pagination.css   # 分页（main.css 1099-1149行）
    toolbar.css      # 工具栏 + 视图切换（main.css 576-643行）
  states/
    empty-state.css  # 空状态（main.css 1152-1185行 + base.html 覆写）
    alerts.css       # 提示消息（main.css 1188-1217行）
  responsive.css     # 响应式断点（main.css 1557-1772行 + base.html 640px 断点）
```
- 原 `main.css` 重命名为 `main.css.bak` 保留对照

#### 步骤1.3：消除 base.html 内联 `<style>` 块
- 逐段将 base.html 内联样式迁移到对应 CSS 文件
- 每迁移一段，删除对应的内联规则
- 最终 `base.html` 的 `<style>` 块完全删除

#### 步骤1.4：更新 base.html CSS 加载顺序
```html
<link rel="stylesheet" href="{{ url_for('static', filename='css/core/variables.css') }}">
<link rel="stylesheet" href="{{ url_for('static', filename='css/core/reset.css') }}">
<link rel="stylesheet" href="{{ url_for('static', filename='css/layout/navbar.css') }}">
<link rel="stylesheet" href="{{ url_for('static', filename='css/layout/sidebar.css') }}">
<link rel="stylesheet" href="{{ url_for('static', filename='css/layout/main-layout.css') }}">
<!-- 其余文件按需加载或全部加载 -->
<link rel="stylesheet" href="{{ url_for('static', filename='css/reader.css') }}">
<!-- 加载顺序: 变量 → 重置 → 布局 → 组件 → 状态 → 响应式 -->
```

### 阶段二：JS 模块化提取

#### 步骤2.1：创建通用 JS 模块
**新建文件**:
- `static/js/common/modal.js` — 从 `book_detail.html` 提取通用模态框（open/close/esc/遮罩点击），暴露 `openModal(id)`/`closeModal(id)` 全局函数
- `static/js/common/url-params.js` — 从 `index.html` 提取 `updateSort()`/`updateView()`，泛化为 URL 参数操作

#### 步骤2.2：创建页面 JS 文件
**新建文件**:
- `static/js/pages/upload.js` — 从 `upload.html` 提取全部上传逻辑。路由 URL 通过 HTML 元素的 `data-*` 属性传入
- `static/js/pages/book-detail.js` — 从 `book_detail.html` 提取评分交互，保留 `setRating()` 全局函数
- `static/js/pages/reader.js` — 从 `reader.html` 提取全部阅读器逻辑

#### 步骤2.3：模板中 data-* 属性注入
- `upload.html`: 在表单容器上添加 `data-upload-action`、`data-book-detail-url`
- `reader.html`: 在 `.reader-page` 上添加 `data-read-url-template`、`data-back-url`

#### 步骤2.4：替换模板内联 `<script>` 为 `<script src>`
- `base.html` 底部加载 `modal.js`（全局通用）
- 各页面 `extra_scripts` 块改为 `<script src="...">` 引用

### 阶段三：书架功能

#### 步骤3.1：新增数据模型
**新建文件**: `models/shelf.py`
```python
class Shelf(db.Model):
    __tablename__ = 'shelves'
    id       # 主键
    name     # 书架名，唯一
    created_at / updated_at

books_shelves_link  # 多对多关联表
    book_id  → FK books.id
    shelf_id → FK shelves.id
    added_at # 加入时间
```
- Book 模型新增 `shelves` 反向关系
- Book.to_dict() 补充 `shelves` 字段

#### 步骤3.2：新增服务层
**新建文件**: `services/shelf_service.py`
- `get_all_shelves()` — 所有书架（含书籍计数）
- `create_shelf(name)` / `delete_shelf(id)` / `rename_shelf(id, name)`
- `add_book(shelf_id, book_id)` / `remove_book(shelf_id, book_id)`
- `get_shelf_books(shelf_id, page, per_page)` — 分页查询

**新建文件**: `services/tag_service.py`
- 从 `book_service.py` 迁移 `get_all_tags()` 和标签同步逻辑
- 新增 `rename_tag(id, name)` / `delete_tag(id)` / `merge_tags(src, dst)`

#### 步骤3.3：新增路由
**新建文件**: `routes/shelves.py`
- 页面路由: `GET /shelves`（书架列表页）、`GET /shelves/<id>`（书架的书籍列表，复用 index.html 布局）
- API 路由: `GET/POST /api/shelves`、`PUT/DELETE /api/shelves/<id>`
- API 路由: `POST /api/shelves/<id>/books`（添加）、`DELETE /api/shelves/<id>/books/<book_id>`（移除）

**新建文件**: `routes/tags.py`
- API 路由: `GET/POST /api/tags`、`PUT/DELETE /api/tags/<id>`
- 页面: `GET /tags`（标签管理页）

#### 步骤3.4：更新现有文件
- `app.py`: 注册新蓝图
- `routes/main.py` / `routes/books.py`: 标签/书架查询改用新服务
- `routes/books.py` (`upload_book`): 上传后自动将书加入"未分类"书架
- `templates/index.html` 侧边栏: 新增书架筛选区域（参照标签筛选实现）
- `models/__init__.py`: 导入新模型

#### 步骤3.5：新增模板
- `templates/shelves.html` — 书架管理页（列表 + 新建/重命名/删除）
- `templates/tags.html` — 标签管理页（列表 + 新建/重命名/删除/合并）

### 阶段四：标签管理

#### 步骤4.1：标签管理页面
- `GET /tags`：列出所有标签（名称、关联书籍数）
- 支持：创建新标签、重命名、删除（附带确认对话框）、合并（选两个标签合并为一个）
- 删除时应检查是否有书籍引用，有则提示

#### 步骤4.2：书籍编辑页标签体验优化
- 在书籍编辑模态框中，标签输入框改为自动补全（展示已有标签供选择），同时支持输入新标签名
- 用逗号分隔多标签保持不变

## 四、执行顺序

| 阶段 | 步骤 | 依赖 | 验证方式 |
|------|------|------|---------|
| 一 | 1.1-1.4 CSS 拆分 | 无 | 每步后加载所有页面，检查无样式错乱 |
| 二 | 2.1-2.4 JS 提取 | 无 | 每步后测试对应页面交互功能 |
| 三 | 3.1-3.5 书架功能 | 阶段一、二 | API 测试 + 页面功能测试 |
| 四 | 4.1-4.2 标签管理 | 阶段三 | 标签 CRUD 全流程测试 |

## 五、关键设计决策

1. **书架 vs 标签**：书架是用户收藏分组（如"想读""已读"），标签是书籍属性（如"科幻""悬疑"）。两者独立建模。
2. **侧边栏筛选**：书架和标签在侧边栏并列展示，都用 pill 标签形式，视觉一致。
3. **上传自动归类**：新上传的书籍自动加入"未分类"书架。
4. **变量名统一**：以 main.css 基于豆包设计系统的变量名为准，base.html 别名全部移除。

## 六、涉及文件清单

| 操作 | 文件 |
|------|------|
| 新建 | `static/css/core/variables.css`, `reset.css` |
| 新建 | `static/css/layout/navbar.css`, `sidebar.css`, `main-layout.css`, `detail-layout.css` |
| 新建 | `static/css/components/buttons.css`, `forms.css`, `tags.css`, `cards.css`, `tables.css`, `modals.css`, `upload.css`, `pagination.css`, `toolbar.css` |
| 新建 | `static/css/states/empty-state.css`, `alerts.css` |
| 新建 | `static/css/responsive.css` |
| 新建 | `static/js/common/modal.js`, `url-params.js` |
| 新建 | `static/js/pages/upload.js`, `book-detail.js`, `reader.js` |
| 新建 | `models/shelf.py` |
| 新建 | `services/shelf_service.py`, `tag_service.py` |
| 新建 | `routes/shelves.py`, `tags.py` |
| 新建 | `templates/shelves.html`, `tags.html` |
| 修改 | `base.html` — 删除 `<style>` 块，更新 CSS/JS 引用 |
| 修改 | `main.css` → 重命名为 `.bak` |
| 修改 | `app.py` — 注册新蓝图 |
| 修改 | `models/__init__.py` — 导入 Shelf |
| 修改 | `models/book.py` — Book 新增 shelves 关系 |
| 修改 | `routes/main.py` — 标签查询改用 tag_service |
| 修改 | `routes/books.py` — 上传后自动加入"未分类"书架 |
| 修改 | `templates/index.html` — 侧边栏新增书架筛选 |
| 修改 | `templates/upload.html` — data-* 属性注入，JS 提取 |
| 修改 | `templates/book_detail.html` — JS 提取 |
| 修改 | `templates/reader.html` — JS 提取 |

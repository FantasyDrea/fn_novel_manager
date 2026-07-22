# 章节标题识别修复 + 上传页增强计划

## 一、问题诊断

### 根因：`_split_text_into_chapters()` 两处逻辑缺陷

**缺陷 A — 标题只取捕获组后缀，丢弃章节号前缀**

`upload_service.py` 第 127-131 行：
```python
groups = m.groups()
current_title = groups[-1] if groups else None
if not current_title or not current_title.strip():
    current_title = m.group(0).strip()
```

正则模式 1 的捕获组 `(.*?)$` 只捕获了标题后缀。对 `第一章 穿越之始`：
- `m.group(0)` = `"第一章 穿越之始"`（完整匹配，未使用）
- `groups[-1]` = `"穿越之始"`（仅后缀，被用作标题）

**应改为始终使用 `m.group(0).strip()` 作为标题**。

**缺陷 B — 正文前的书名/导语被误判为"第1章"**

测试文件第一行 `修真界日常`（书名），不匹配任何章节模式，被积累到 `current_lines`。当遇到 `第一章 穿越之始` 触发保存时，`current_title=None`，`_generate_chapter_title(1, None)` 回退生成 `"第1章"`。

**应丢弃第一个章节标题之前的所有前导文本**。

### 当前不兼容的章节格式

| 格式 | 示例 | 状态 |
|------|------|------|
| `第X章` + 阿拉伯数字 | `第1章 穿越` | 支持 |
| `第X章` + 中文数字 | `第一章 穿越` | 支持 |
| `Chapter X` | `Chapter 1` | 支持 |
| `序章/楔子/尾声/番外` | 支持但标题只取后缀 | 部分支持 |
| `第X回`（章回体） | `第一回 穿越` | **不支持** — 分类词缺 `回` |
| `X.` 纯数字编号 | `1. 穿越` / `1、穿越` | **不支持** — 需第前缀 |
| `【第X章】XXX` | `【第一章】穿越` | **不支持** — 首字符非第 |
| Markdown 标题 | `# 第一章` / `## 第一章` | **不支持** — # 未被跳过 |
| 卷-章嵌套 | `卷一 第一章` | **不支持** — 仅匹配单层 |
| 无分类词中文数字 | `一、穿越` | **不支持** — 缺第前缀 |

---

## 二、修复计划

### 步骤 1：修复章节标题提取逻辑

**文件**: `services/upload_service.py`

1.1 将标题提取改为使用完整匹配行 `m.group(0).strip()`，删除 `groups[-1]` 逻辑

1.2 丢弃第一个章节标题之前的积累文本（书名/导语）；用一个 `found_first_header` 布尔标记，直到遇到第一个章节标题才设置 `current_title`

### 步骤 2：扩展章节识别正则

**文件**: `services/upload_service.py`

在 `CHAPTER_PATTERNS` 列表中新增以下模式：

```python
# 模式 4: 第X回/第X折/第X幕（章回体/戏曲/剧本）
re.compile(r'^[ \t]*第\s*[一二三四五六七八九十百千万零\d]+\s*[回折幕]\s*[：:]*\s*(.*?)$'),

# 模式 5: 纯数字编号（1. / 1、/ 1）  
re.compile(r'^[ \t]*\d+[\.\、)\s]+\s*(.+)$'),

# 模式 6: 括号/方括号包裹的章节（【第一章】/（一）/ <第一章>）
re.compile(r'^[ \t]*[【\[\(<（]\s*(?:第\s*[一二三四五六七八九十百千万零\d]+\s*[章节卷部篇集回折])\s*[】\]\)>）]\s*[：:]*\s*(.*?)$'),

# 模式 7: Markdown 标题（# / ## / ###）
re.compile(r'^[ \t]*#{1,3}\s*(.+)$'),

# 模式 8: 卷X / 部X 独立行
re.compile(r'^[ \t]*(?:第)?[卷部篇]\s*[一二三四五六七八九十百千万零\d]+\s*[：:]*\s*(.*?)$'),
```

**注意**: 纯数字模式需要放在所有 `第` 前缀模式之后，因为它的匹配范围更宽泛，可能产生误匹配。

### 步骤 3：修正章节计数

**文件**: `services/upload_service.py`

步骤 1 中丢弃了前导文本，第一个真实章节的 `index_num` 应为 1（不是旧逻辑中的 2）。代码中 `chapter_count` 从 0 起计数，每个新章节 `chapter_count += 1`，在丢弃前导文本的情况下逻辑无需额外改动——只是前导文本不再被视作章节。

### 步骤 4：上传页面 — 添加"返回首页"按钮

**文件**: `templates/upload.html`

在页面标题区（`upload-page-header`）右侧或底部添加一个 pill 按钮：
```html
<a href="{{ url_for('main.index') }}" class="btn btn-ghost btn-pill back-home-btn">
    <svg>...</svg> 返回书库
</a>
```

样式在 `components/upload.css` 中追加：
```css
.back-home-btn {
    margin-top: var(--space-md);
}
```

### 步骤 5：上传页面 — 添加自定义正则匹配

**文件**: `templates/upload.html` + `routes/books.py` + `services/upload_service.py`

5.1 在上传区域的**下方**添加可折叠的"高级选项"区域：
```html
<details class="upload-advanced">
    <summary class="upload-advanced-summary">高级选项：自定义章节匹配</summary>
    <div class="upload-advanced-body">
        <div class="form-group">
            <label class="form-label">章节标题正则表达式</label>
            <input type="text" id="chapter-regex" class="form-input"
                   placeholder="例如：^第[一二三四五六七八九十百千\d]+章\s+.*">
            <span class="form-hint">留空则使用默认规则自动识别。「第X章」部分会被保留作为标题</span>
        </div>
        <div class="form-group">
            <label class="form-label">分组名称（可选）</label>
            <select id="chapter-regex-group" class="form-input" style="width:auto;">
                <option value="0">完整匹配（推荐）</option>
                <option value="1">第1组（括号内内容）</option>
            </select>
            <span class="form-hint">选择"完整匹配"保留整个匹配行作为标题；选择"第1组"只取括号捕获的内容</span>
        </div>
        <p class="form-hint" style="margin-top:8px;">
            提示：如果正则中包含命名组 <code>(?P&lt;title&gt;...)</code>，将优先使用该组的值作为章节标题。
        </p>
    </div>
</details>
```

5.2 修改 `routes/books.py` 的 `upload_book()`：将前端传来的 `chapter_regex` 和 `chapter_regex_group` 传递给 `process_upload()`

5.3 修改 `services/upload_service.py`：
- `process_upload()` 新增参数 `chapter_regex: str | None = None, chapter_regex_group: int = 0`
- `_split_text_into_chapters()` 新增相同参数
- 如果提供了自定义正则，编译后**插入到** `CHAPTER_PATTERNS` 列表最前面（优先级最高）
- 自定义正则的标题提取按 `chapter_regex_group` 指定的组号取值

5.4 修改 `js/pages/upload.js`：在 AJAX 提交前读取高级选项的值，通过 `FormData` 一并发送

### 步骤 6：添加本地预览（可选增强）

在上传页面添加"预览拆分结果"的功能：用户输入正则后，在页面底部显示按规则拆分出的章节标题列表，让用户在实际提交前确认拆分效果。此步骤作为可选增强，如果时间有限可推迟。

---

## 三、涉及文件清单

| 操作 | 文件 |
|------|------|
| 修改 | `services/upload_service.py` — 修复标题提取 + 扩展正则 + 支持自定义正则 |
| 修改 | `templates/upload.html` — 返回首页按钮 + 高级选项 UI |
| 修改 | `components/upload.css` — 返回按钮 + 高级选项样式 |
| 修改 | `routes/books.py` — 接收自定义正则参数 |
| 修改 | `js/pages/upload.js` — 传递自定义正则到 FormData |

## 四、验证步骤

1. 重新上传 `test_novel.txt`，确认章节标题显示为 `第一章 穿越之始`（非 `穿越之始`）
2. 确认没有多余的第1章 `修真界日常`
3. 创建一个包含特殊格式章节的测试文件上传验证
4. 在上传页使用自定义正则测试拆分
5. 点击"返回书库"按钮确认跳转正常

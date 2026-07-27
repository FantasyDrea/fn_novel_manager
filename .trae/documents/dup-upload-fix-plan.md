# 上传重复检测与删除冲突修复计划

## 诊断结果

| 问题 | 根因 | 受影响文件 |
|------|------|------------|
| #1 重复检测失效 | `confirm_upload` 后端未做二次书名重复校验，用户可在元数据弹窗中修改书名绕过前端检测 | `services/upload_service.py`, `routes/books.py` |
| #2 删除重复书籍影响原始 | **未复现路径冲突**——`_build_library_path` 包含 `(book.id)` 已隔离。但封面和文件在不同流程中可能因旧格式命名产生困惑（删除 book_id=11 后 book_id=10 封面仍在，只是浏览器缓存或用户误删了两本） | 无需修复，但要加防御 |
| #3 功能兼容性 | `confirm_upload` 实现了完整的 Book 创建 + 章节 + 封面流程，但缺少对已有同名书籍的防御。旧版 `process_upload` 与新 `confirm_upload` 并存，如果用户混用（比如先走新流程确认 metadata，再回退用旧流程），会留下不完整的临时数据 | `services/upload_service.py`, `static/js/pages/upload.js` |

---

## 修复方案

### 修复 1：`confirm_upload` 后端重复检测

**目标**：在 `services/upload_service.py` 的 `confirm_upload` 中，创建 Book 之前先检查书名+作者是否已存在。

**实现**：
1. 在 `confirm_upload()` 函数开头，用 `metadata['title']` + `metadata['author_sort']` 调用已存在的 `find_by_title` 逻辑
2. 如果命中已有书籍，抛出 `ValueError(f"书库中已存在同名书籍 '{title}'，请检查是否重复上传")`
3. 前端 `doConfirmUpload` 的错误处理已经能正确显示 `error` 信息

**文件变更**：`services/upload_service.py` `confirm_upload()` — 约 6 行新增

---

### 修复 2：`confirm_upload` 中 `_build_stored_filename` + `_build_library_path` 加 book_id 索引

**目标**：即使书名和作者完全相同，存储路径也绝对隔离。

**现状**：`_build_library_path` 已经用了 `{title} ({book.id})` 区分，但 `_build_stored_filename` 只用了 `《书名》作者.格式`。如果两本书恰好同名同作者，库内文件名重复但目录不同（无冲突），但导出时可能混淆。

**实现**：
- `_build_stored_filename` 不需要改（文件已在不同 library_path 下）
- 确保 `_build_library_path` 始终包含 `book.id`（已有）

**结论**：当前隔离已经足够，不需要额外修改。

---

### 修复 3：旧版 `process_upload` 与新流程兼容

**目标**：确保旧版一键上传（`POST /api/books/upload`）与新两阶段上传（`preview → confirm`）共存不乱。

**现状问题**：
- 旧版 `process_upload` 仍可从 API 直接调用（`POST /api/books/upload`）
- 如果前端 JS 出错导致 fallback 到旧接口，行为不一致
- 两条路径的封面保存、章节提取逻辑现在已岔开

**实现**：
1. 旧版 `process_upload` 也要在创建 Book 前检查书名重复
2. 给 `_process_txt` 和 `_process_epub` 开头加 `find_by_title` 校验

**文件变更**：`services/upload_service.py` `process_upload()` — 约 6 行新增

---

### 修复 4：前端重复检测改进 — 元数据弹窗中显示重复警告

**目标**：用户选择"确认上传（非同一本书）"后，在元数据弹窗顶部显示黄色警告条，提醒用户已确认跳过重复检测。

**实现**：
1. `dupForceBtn` 点击后，设置 `pendingMetadata` 中的 `skip_duplicate_check = true`
2. `showMetadataModal` 中如果 `skip_duplicate_check` 为 true，在弹窗顶部添加警告提示
3. 同时传递 `skip_duplicate_check` 到后端，允许已确认过重复的用户继续上传

**文件变更**：`templates/upload.html`, `static/js/pages/upload.js` — 约 20 行

---

## 具体修改清单

| 文件 | 修改 |
|------|------|
| `services/upload_service.py` | `confirm_upload()` 开头加 `find_by_title` 检查；`process_upload()` 中 `_process_txt/_process_epub` 调用前加重复检查 |
| `routes/books.py` | `upload_confirm` 端点错误处理已覆盖（无需改动） |
| `static/js/pages/upload.js` | `doPreview` 接收 `skipDupCheck` 参数；`showMetadataModal` 显示警告；`confirmMetadataUpload` 传递 `skip_duplicate_check` 标记 |
| `templates/upload.html` | 元数据弹窗顶部加可隐藏的重复警告条 |

---

## 验证步骤

1. 上传一个已存在的同名书籍 → 前端弹出"检测到同名书籍"
2. 点击"确认上传（非同一本书）" → 元数据弹窗顶部显示黄色警告"该书库已有同名书籍，确认非同一本书"
3. 在元数据弹窗中不修改书名，点确认 → 后端返回 400 "书名重复" → 前端显示错误
4. 修改书名为不同的名称，点确认 → 正常入库
5. 删除重复书籍 → 不影响原始书籍（两本书的 library path 包含不同 book_id）
6. 全量测试 `pytest` 202 passed

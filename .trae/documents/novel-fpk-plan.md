# 飞牛书籍小说管理 FPK 应用实施计划

## 一、项目概述

**应用名称**: NovelManager（书籍小说管理器）  
**应用类型**: Native 应用（Python 3.12 + Flask 后端服务）  
**目标用户**: 飞牛NAS用户，需要私人书籍/小说管理 + 在线阅读能力  

### 核心功能

| 功能 | 描述 |
|------|------|
| 书籍管理 | 类 Calibre 的书籍元数据管理（作者/标签/系列/评分） |
| 智能上传 | TXT 上传后自动检测编码、智能切分章节、转网页格式 |
| 在线阅读 | 小说网站风格阅读器，章节导航、4套主题、字体/字号调节 |
| 格式导出 | 将库中书籍导出为 EPUB 或 TXT 格式 |
| 文件下载 | 下载 EPUB/TXT 等格式的书籍文件 |

---

## 二、技术选型

| 层次 | 选型 | 理由 |
|------|------|------|
| 运行时 | Python 3.12 | 文本处理生态丰富（chardet编码检测、ebooklib/EPUB生成） |
| Web框架 | Flask 3.x | 轻量全栈，适合NAS单用户场景 |
| 数据库 | SQLite + SQLAlchemy | Calibre同款，零配置，个人书库万册无压力 |
| EPUB处理 | ebooklib | 纯Python，支持EPUB2/3创建读写 |
| 编码检测 | chardet | TXT文件编码自动识别（GBK/UTF-8/Big5等） |
| WSGI | Gunicorn | 生产级Python WSGI服务器 |
| 前端 | 原生HTML/CSS/JS | 避免重型框架，降低打包体积，阅读器性能更优 |

---

## 三、FPK 目录结构

```
novel-manager/
├── app/
│   ├── server/                    # Python 后端服务
│   │   ├── app.py                 # Flask 应用工厂入口
│   │   ├── config.py              # 配置管理（读取 settings.conf）
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── book.py            # Book, Author, Tag, Series 等模型
│   │   │   ├── chapter.py         # Chapter 模型
│   │   │   └── reading.py         # ReadingProgress 模型
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── book_service.py    # 书籍CRUD、搜索、筛选
│   │   │   ├── upload_service.py  # 文件上传+编码检测+章节切分
│   │   │   ├── chapter_service.py # 章节管理
│   │   │   ├── export_service.py  # EPUB/TXT导出
│   │   │   └── reading_service.py # 阅读进度管理
│   │   ├── utils/
│   │   │   ├── __init__.py
│   │   │   ├── txt_splitter.py    # TXT智能章节切分核心
│   │   │   ├── epub_builder.py    # EPUB生成封装
│   │   │   └── text_utils.py      # HTML标签清理等工具
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── main.py            # 首页路由
│   │   │   ├── books.py           # 书籍管理API
│   │   │   ├── reader.py          # 阅读器页面路由
│   │   │   ├── chapters.py        # 章节API
│   │   │   ├── export.py          # 导出API
│   │   │   └── progress.py        # 阅读进度API
│   │   ├── templates/             # Jinja2 模板
│   │   │   ├── base.html          # 基础布局
│   │   │   ├── index.html         # 书库首页（网格/列表视图）
│   │   │   ├── book_detail.html   # 书籍详情页
│   │   │   ├── reader.html        # 阅读器页面
│   │   │   ├── upload.html        # 上传页面
│   │   │   └── components/
│   │   │       ├── book_card.html  # 书籍卡片组件
│   │   │       └── chapter_nav.html # 章节目录组件
│   │   ├── static/
│   │   │   ├── css/
│   │   │   │   ├── main.css       # 全局样式
│   │   │   │   ├── reader.css     # 阅读器样式
│   │   │   │   └── themes/        # 4套阅读主题
│   │   │   │       ├── light.css
│   │   │   │       ├── dark.css
│   │   │   │       ├── sepia.css
│   │   │   │       └── eyecare.css
│   │   │   └── js/
│   │   │       ├── reader-core.js     # 阅读器核心（章节加载/渲染）
│   │   │       ├── reader-nav.js      # 章节目录/上下章导航
│   │   │       ├── reader-settings.js # 字体/主题设置面板
│   │   │       └── reader-progress.js # 阅读进度上报
│   │   └── requirements.txt       # Python依赖
│   └── ui/                        # fnOS UI入口
│       ├── config                 # 入口配置（桌面图标）
│       └── images/
│           ├── icon_64.png
│           └── icon_256.png
├── cmd/                           # 生命周期脚本
│   ├── main                       # 启动/停止/状态检查
│   ├── install_init               # 安装前初始化
│   ├── install_callback           # 安装后回调（写入默认配置）
│   ├── uninstall_init
│   ├── uninstall_callback
│   ├── upgrade_init
│   ├── upgrade_callback
│   ├── config_init
│   └── config_callback            # 端口变更时重启
├── config/
│   ├── privilege                  # 权限配置（package模式）
│   └── resource                   # 资源配置（数据共享目录）
├── wizard/
│   ├── install                    # 安装向导（端口配置）
│   └── uninstall                  # 卸载向导（数据保留选项）
├── manifest                       # 应用元信息
├── ICON.PNG                       # 64×64 图标
├── ICON_256.PNG                   # 256×256 图标
└── LICENSE
```

---

## 四、数据模型设计

### 核心表

**books** — 书籍主表
- id, title, author_sort, pubdate, series_index, path, has_cover, uuid, timestamp, last_modified, description, isbn, language, source_format, page_count, word_count

**authors** — 作者表（多对多关联 books_authors_link）

**tags** — 标签/分类表（多对多关联 books_tags_link）

**series** — 系列/丛书表（一对多关联 books_series_link）

**publishers** — 出版社表（一对多关联 books_publishers_link）

**ratings** — 评分表（一对多关联 books）

**comments** — 书评/备注表（一对一关联 books）

**data** — 文件格式记录表（一对多关联 books，记录同一本书的多种格式文件）

**chapters** — 章节表（本系统核心扩展，一对一关联 books）
- id, book_id, index_num, title, content(HTML), word_count

**reading_progress** — 阅读进度表
- id, book_id, chapter_index, scroll_percent, last_read_at

---

## 五、TXT 智能章节切分方案

采用多级正则匹配策略，按优先级依次尝试：

1. **标准中文数字章节**: `第[零〇一二三四五六七八九十百千万\d]+[章节卷]` — 如"第一章"
2. **变体标识**: `第X[节回部集篇]` — 如"第三回"
3. **特殊章节**: 序章、楔子、尾声、终章、后记、番外、外传、特别篇
4. **带标点标题**: `第X章：xxx` / `第X章--xxx`
5. **纯数字/括号格式**: `1. 标题` / `[001] 标题`
6. **回退机制**: 连续3+空行作为分界，或每800-1200行一个逻辑章节

额外处理：
- 相邻匹配行距离<50行 → 视为同一章节内的次级标题
- 前置无关内容（版权声明/广告）→ 归入 index=0 的"前置内容"
- 章节标题完全相同时 → 合并到前一章

---

## 六、EPUB 导出方案

基于 ebooklib 库：

1. 从数据库读取书籍元数据（标题、作者、语言、UUID）
2. 读取所有章节（content 已是 HTML 格式）
3. 为每个章节创建 `EpubHtml` 对象，组装 spine 和 toc
4. 如有封面图片，设置为 EPUB cover
5. 调用 `epub.write_epub()` 输出文件

TXT 导出：依次拼接章节标题+正文（去除HTML标签），写入纯文本文件。

---

## 七、在线阅读器设计

### 页面布局
```
┌─────────────────────────────────────────────────┐
│ [← 返回]  书名 · 第N章    [字体] [主题] [目录]  │ ← 顶部工具栏
├─────────────────────────────────────────────────┤
│                                                  │
│               第一章 楔子                         │
│                                                  │
│   正文内容（最大宽度800px，居中，自适应）          │
│   ...                                            │
│                                                  │
├─────────────────────────────────────────────────┤
│      ← 上一章        30.5%        下一章 →       │ ← 底部导航
└─────────────────────────────────────────────────┘
```

### 4套阅读主题（CSS变量切换）
- 白天模式：浅米色背景 + 深灰文字
- 夜间模式：深灰背景 + 浅灰文字
- 羊皮纸模式：暖黄背景 + 棕色文字
- 护眼模式：淡绿背景 + 深绿文字

### 可调节项
- 字号：12px - 28px
- 行高：1.4 - 2.5
- 字体：宋体/黑体/默认
- 内容宽度：600px - 全宽

### 快捷键
- ← → 上下章节切换
- F 全屏切换
- Esc 退出全屏

---

## 八、FPK 关键配置

### manifest 核心字段
```ini
appname        = NovelManager
version        = 1.0.0
display_name   = 书籍小说管理器
desc           = 私人书籍与小说管理工具，支持在线阅读和 EPUB/TXT 格式导出
source         = thirdparty
platform       = x86
install_dep_apps = python312
service_port   = 5000
desktop_uidir  = ui
```

### config/privilege（package 模式）
```json
{
  "defaults": { "run-as": "package" },
  "username": "novel_user",
  "groupname": "novel_group"
}
```

### config/resource（数据共享目录）
```json
{
  "data-share": {
    "shares": [
      {
        "name": "books",
        "permission": { "rw": ["novel_user"] }
      }
    ]
  }
}
```

### app/ui/config（入口配置 — 统一网关CGI方式）
```json
{
  ".url": {
    "NovelManager.Application": {
      "title": "书籍小说管理器",
      "icon": "images/icon_{0}.png",
      "type": "iframe",
      "protocol": "",
      "gatewaySocket": "app.sock",
      "gatewayPrefix": "/app/novel",
      "url": "/app/novel",
      "allUsers": true
    }
  }
}
```

### wizard/install（安装向导）
```json
[
  {
    "stepTitle": "应用配置",
    "items": [
      {
        "type": "text",
        "field": "wizard_port",
        "label": "服务端口",
        "initValue": "5000",
        "rules": [
          { "required": true, "message": "请输入端口号" },
          { "pattern": "^[0-9]+$", "message": "端口号必须是数字" }
        ]
      }
    ]
  }
]
```

---

## 九、cmd/main 生命周期脚本要点

- 配置 Python 3.12 环境: `export PATH=/var/apps/python312/target/bin:$PATH`
- 首次启动时创建 venv + 安装依赖
- 端口优先级: `settings.conf 的 PORT` > `TRIM_SERVICE_PORT` > 默认 5000
- 用 PID 文件管理进程，支持优雅停止（TERM → 10s等待 → KILL）
- status 返回 0（运行中）/ 3（未运行）

---

## 十、实施步骤

### 步骤 1：创建 FPK 项目骨架
- 建立完整目录结构（app/server/, app/ui/, cmd/, config/, wizard/）
- 编写 manifest、config/privilege、config/resource
- 配置 app/ui/config（CGI入口 + 统一网关）
- 准备图标资源（ICON.PNG 64×64 + ICON_256.PNG + ui/images/）
- 编写 wizard/install 安装向导

### 步骤 2：编写生命周期脚本（cmd/）
- cmd/main：启动/停止/状态检查（Python venv + gunicorn）
- cmd/install_init、install_callback：初始化数据目录和默认配置
- cmd/uninstall_init、uninstall_callback：数据清理逻辑
- cmd/upgrade_init、upgrade_callback：数据库迁移
- cmd/config_init、config_callback：端口变更处理

### 步骤 3：实现 Python 后端核心
- Flask 应用工厂 + 配置读取（settings.conf 自读）
- SQLAlchemy 模型层（所有表结构）
- 数据库初始化 + Alembic 迁移

### 步骤 4：实现 TXT 智能切分模块
- txt_splitter.py：多级正则匹配 + 回退策略
- 编码检测（chardet）+ 转换为 UTF-8
- 切分后的章节以 HTML 格式入库

### 步骤 5：实现上传服务
- upload_service.py：文件接收、MIME校验、编码检测、切分调用、入库
- 元数据提取（EPUB通过ebooklib解析OPF，TXT从文件名推断）
- 封面提取（EPUB取cover，TXT无封面）

### 步骤 6：实现 EPUB/TXT 导出
- epub_builder.py：基于 ebooklib 的 EPUB 生成
- export_service.py：导出API + 文件下载

### 步骤 7：实现前端页面（Jinja2模板 + 原生JS）
- base.html 基础布局
- index.html 书库首页（网格视图、搜索、筛选）
- book_detail.html 书籍详情（元数据编辑、章节列表）
- upload.html 上传页面
- reader.html 阅读器页面（完整交互）

### 步骤 8：实现阅读器前端 JS
- reader-core.js：章节加载、内容渲染、滚动监听
- reader-nav.js：章节目录面板、上下章切换、键盘快捷键
- reader-settings.js：字体/字号/主题/行高设置面板
- reader-progress.js：防抖上报阅读进度

### 步骤 9：实现书籍管理 API
- books.py：列表/详情/搜索/删除/编辑元数据
- chapters.py：章节列表/内容获取/重新切分
- progress.py：阅读进度上报与查询
- export.py：EPUB/TXT 导出下载

### 步骤 10：打包与测试
- 确认所有必需文件齐全
- fnpack build 打包
- appcenter-cli install-local 测试安装
- 验证所有功能正常

---

## 十一、假设与决策

1. **单用户场景**: 面向 NAS 个人/家庭使用，不做多用户权限隔离
2. **Native应用非Docker**: 使用 Python Native 应用方式，通过统一网关CGI接入
3. **SQLite**: 不使用外部数据库，数据全部存储在应用数据目录下
4. **不支持MOBI/AZW**: 首版仅支持 TXT 和 EPUB 格式的导入导出
5. **EPUB导出依赖ebooklib**: 纯Python方案，无需系统级calibre依赖
6. **CGI + 统一网关**: 使用 fnOS 统一网关接入，不暴露独立端口给用户

---

## 十二、验证要点

1. TXT上传后章节切分正确性（测试多种章节格式）
2. EPUB导入后元数据提取完整性
3. 阅读器四套主题切换正常、字号/行高调节生效
4. EPUB/TXT导出文件可用阅读器正常打开
5. 阅读进度在页面刷新后保持
6. fnpack build 无报错
7. 应用在 fnOS 上安装、启动、停止正常
8. 卸载时数据保留/删除选项正常工作

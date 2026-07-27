# AGENTS.md — 书籍小说管理器 (NovelManager) 智能体导航

> 本文件是仓库的智能体入口：帮助 AI/协作者快速定位代码、识别高风险区、并在改动后运行正确的检查。
> 仓库根 = 本目录 (`fn_novel_manager/`)；实际 FPK 应用位于 `novel-manager/`。下文所有路径均相对仓库根。

## 一、项目定位

- **是什么**：飞牛 NAS (fnOS) 第三方应用 (`.fpk`)，私人书籍/小说管理器。TXT 智能分章、在线阅读、EPUB/TXT 导出、类 Calibre 元数据管理。
- **技术栈**：Python 3.12 + Flask 3（应用工厂 `create_app`）+ Flask-SQLAlchemy + SQLite；生产用 gunicorn，默认端口 5000。
- **打包信息**：见 `novel-manager/manifest`（`appname=NovelManager`、`version=1.0.0`、`service_port=5000`、`install_dep_apps=python312`、`platform=x86,arm64,armv7`）。
- **网关接入**：`novel-manager/app/ui/config` 定义桌面入口（`gatewaySocket=app.sock`、`gatewayPrefix=/app/novel`）。
- **远程仓库**：已配置 `origin = git@github.com:FantasyDrea/fn_novel_manager.git`（Private），`master` 已推送并跟踪 `origin/master`（`git remote -v` / `git branch -vv` 核对于 2026-07-28）；连接方式 SSH over 443（`~/.ssh/config` 已配置 `Port 443`），备用 HTTPS `https://github.com/FantasyDrea/fn_novel_manager.git`；默认分支 `master`。

## 二、常用命令

> 测试/开发在 `novel-manager/app/server`（或 `novel-manager/app`）下执行；打包在 `novel-manager/` 下进行。

| 目的 | 命令（在指定目录执行） |
| --- | --- |
| Windows 开发服务器 | `cd novel-manager/app` → `python run_dev.py`（→ http://127.0.0.1:5000，自动置 `DEV_MODE=true`） |
| 启动前健康检查（doctor） | `cd novel-manager/app/server` → `make doctor`（Windows 无 make 等价 `.venv/Scripts/python.exe doctor.py`）：只读诊断 Python/环境变量/数据目录/依赖/端口，并提示本地 pre-commit 快速反馈钩子是否已安装（可选、非阻塞，WARN 不影响退出码），输出通过/警告/失败报告；存在 FAIL 退出码 1，`cmd/main start` 启动前亦会执行 |
| 运行测试（Windows） | `cd novel-manager/app/server` → `.venv/Scripts/python.exe -m pytest` |
| 运行测试（fnOS/CI） | `cd novel-manager/app/server` → `make test` / `make test-fast`（等价 `pytest -q`） |
| 静态检查（lint） | `cd novel-manager/app/server` → `make lint`（ruff 全树只读审计，覆盖 utils/services/routes/models；当前会暴露存量债务）；`make lint-js`（eslint 审计 static/js 前端脚本，需先 `npm install`）；`make lint-changed` 只对本地改动文件跑 ruff + eslint（ratchet，与门禁同源） |
| 按改动跑检查路由 | `cd novel-manager/app/server` → `make check`（第五节“改动 X→跑 Y”的可执行载体：先对改动源码跑 ratchet lint（ruff + eslint），再只跑本地改动对应的测试；`make list-checks` 只看路由决策，`make check-all` 跑全量） |
| 安装提交前门禁（可选） | `cd novel-manager/app/server` → `make install-hooks`（安装 git `pre-commit`：提交时先对改动源码跑 ratchet lint（ruff），再按第五节路由自动跑相应测试）；**可选的本地快速反馈**，权威变更接收门禁为 CI（见第五节） |
| 安装测试依赖 | `make test-install`（= `pip install -r requirements-dev.txt`，即 pytest + ruff） |
| 生产启停 | `cd novel-manager` → `bash cmd/main start/stop/status`（gunicorn `--factory app:create_app`） |
| 打包 / 安装测试 | fnOS 工具链 `fnpack` 打包 `novel-manager/`，`appcenter-cli` 安装验证（外部工具，仓库内不含脚本） |

## 三、目录职责表

### 仓库根 (`fn_novel_manager/`)
| 路径 | 职责 |
| --- | --- |
| `novel-manager/` | FPK 应用根：打包清单、生命周期脚本、配置、向导、应用代码、`ICON*`、`LICENSE` |
| `novel-manager/manifest` | FPK 元数据（名称/版本/端口/依赖/平台/描述） |
| `novel-manager/app/run_dev.py` | Windows 本地开发入口（调用 `dev_config.setup_dev_env`） |
| `novel-manager/app/server/` | Flask 应用（详见下方） |
| `novel-manager/app/ui/config` | 桌面图标与网关注册（iframe + `app.sock` + `/app/novel`） |

### FPK 生命周期 (`novel-manager/cmd/`)
| 脚本 | 触发时机 / 职责 |
| --- | --- |
| `main` | 启停与状态：建 venv、按 `requirements.txt` md5 增量装依赖、gunicorn 绑定 `unix:app.sock` + `127.0.0.1:PORT` |
| `install_init` / `install_callback` | 安装前检查 / 安装后写 `settings.conf`（端口）并建 `library`、`uploads` |
| `config_init` / `config_callback` | 配置变更前 / 变更后写数据目录与端口到 `settings.conf` 并重启服务 |
| `upgrade_init` / `upgrade_callback` | 升级前备份 `novel_manager.db` / 升级后 `PRAGMA integrity_check` |
| `uninstall_init` / `uninstall_callback` | 卸载前占位 / 按向导选项决定是否 `rm -rf` 数据 |

### 权限与资源 (`novel-manager/config/`, `novel-manager/wizard/`)
| 文件 | 职责 |
| --- | --- |
| `config/privilege` | 运行身份：`run-as=package`、`username=novel_user`、`groupname=novel_group` |
| `config/resource` | 数据共享 `books`（`novel_user` 读写）+ CPU（limit 2）/内存（limit 512Mi）限额 |
| `wizard/install` / `wizard/uninstall` | 安装向导（数据目录 + 端口）/ 卸载向导（保留 or 删除数据） |

### Flask 应用 (`novel-manager/app/server/`)
| 目录/文件 | 职责 |
| --- | --- |
| `app.py` | 应用工厂 `create_app`：注册蓝图、`init_security`、`_migrate_database`、清理残留导出、默认书架初始化 |
| `config.py` | `Config`、`DEV_MODE`、数据目录解析（`CUSTOM_DATA_DIR`→`DATA_DIR`）、`SECRET_KEY` 持久化、`MAX_CONTENT_LENGTH=100MB` |
| `dev_config.py` | 本地开发环境变量装配（数据目录 + `DEV_MODE=true`） |
| `models/` | SQLAlchemy 模型：`book`(Book/Author/Tag/Data)、`chapter`、`reading`、`shelf`、`folder` |
| `routes/` | Flask 蓝图（前缀见下表） |
| `services/` | 业务逻辑：`book/chapter/upload/export/folder/reading/shelf/tag_service` + `data_migration` |
| `utils/` | 工具：`security`(CSRF/网关)、`text_utils`、`ad_filter`、`epub_builder`、`search_utils`、`request/response_helpers` |
| `templates/` · `static/` | Jinja2 页面 / CSS·JS 资源；`static/js` 前端脚本由 eslint 检查（配置 `eslint.config.mjs` / `package.json`） |
| `tests/` | pytest 用例（映射见第五节） |

蓝图前缀（`app.py` 注册）：`main`→`/`、`books`→`/api/books`、`chapters`→`/api/chapters`、`progress`→`/api/reading`、`reader`→`/read`、`export`→`/export`、`shelves`→`/shelves`、`tags`→`/tags`、`folders`→`/folders`。

## 四、高风险区（改动需重点验证）

1. **文件上传** — `app/server/routes/books.py`（`/api/books` 下的上传端点族）+ `app/server/services/upload_service.py`
   - 端点：单步直传 `POST /api/books/upload`（`process_upload` 直接入库）；**两阶段上传** `POST /api/books/upload-preview`（暂存临时文件，`extract_metadata_only` 仅提取元数据预览、不建 Book 记录，响应携带 `preview_temp_path`）→ 用户确认/修改元数据 → `POST /api/books/upload-confirm`（JSON 请求体须含 `metadata.preview_temp_path`，`confirm_upload` 以确认后的元数据建 Book 并分章入库）；放弃则 `POST /api/books/upload-cancel` 清理临时文件；已有书籍补正文走 `POST /api/books/<id>/upload-content`（`add_content_to_book`，不建新 Book）。`upload` / `upload-confirm` 新建书籍成功后自动加入默认「已完结」状态分类（失败仅回滚该关联，非致命）。
   - 校验：三个 multipart 文件端点（`upload` / `upload-preview` / `upload-content`）统一走 `_validate_upload_file`：白名单 `ALLOWED_EXTENSIONS={.txt,.epub}`、`secure_filename`、非空且大小 ≤100MB；`upload_service` 用 `python-magic` 校验真实 MIME、`chardet` 探测编码。
   - 分章：`upload_service.CHAPTER_PATTERNS` 正则；广告清洗：`utils/ad_filter.py`。
   - 检查：`pytest tests/test_chapter_split.py tests/test_ad_filter.py tests/test_upload_validation.py`（后者直接回归 `_validate_upload_file` 与 `process_upload` 基于 python-magic 的真实 MIME 校验）。
   - 前端：上传交互脚本 `static/js/pages/upload.js`（拖放 / 进度 / 重复检测）由 eslint 静态检查兜底，见第五节 `static/js/**` 行（`make lint-js` / `make check`）。
2. **导出** — `app/server/routes/export.py`（`/export`）+ `services/export_service.py` + `utils/epub_builder.py`
   - 生成 EPUB / TXT(zip)；临时文件经 `after_this_request` 与 `app.py:_cleanup_stale_exports`（>1h）清理。
   - 检查：`pytest tests/test_epub_builder.py tests/test_export.py`（后者直接回归导出服务的 EPUB/TXT(zip) 生成与格式分发）。
3. **CSRF 与网关认证** — `app/server/utils/security.py`（由 `app.py` 的 `init_security` 装配）
   - CSRF：对非 `GET/HEAD/OPTIONS` 校验 Token；**DEV_MODE 下（经 `enforce_dev_mode_guardrail` 兜底判定后）完全豁免 CSRF 检查**；Token 校验失败时，已认证网关用户的 JSON 请求或 `/api/` 路径请求豁免；表单请求（非 JSON 且非 `/api/`）缺 Token 返回 403。
   - 网关认证：仅信任来自 unix socket 的可信网关来源（`REMOTE_ADDR` 为空），读取 `X-Trim-Userid` / `X-Trim-Isadmin` / `X-Trim-Username` → `g.current_user`；回退 TCP 端口到达的 `X-Trim-*` 头一律视为匿名；`DEV_MODE=true` 时模拟管理员绕过。
   - 授权装饰器：`require_admin`（如 `books.py` 的删除书籍 `DELETE /api/books/<id>`）、`require_auth`。
   - 检查：`pytest tests/test_security.py`。
4. **网关 socket 绑定** — `cmd/main` 的 `unix:${TRIM_APPDEST}/app.sock` 必须与 `app/ui/config` 的 `gatewaySocket` / `gatewayPrefix` 一致，改动任一处都要同步。

## 五、任务 → 检查路由（改动 X 时运行 Y）

> 测试命令均在 `novel-manager/app/server` 下执行（Windows 用 `.venv/Scripts/python.exe -m pytest ...`）。
>
> **本表已可执行**：映射沉淀在 `app/server/scripts/check_routing.py`（纯函数，单一事实来源），
> 由 `make check` / `scripts/run_checks.py` 按 git 改动自动路由到对应测试，并由 `pre-commit`
> 钩子在提交前强制执行（`make install-hooks` 安装）。`tests/test_check_routing.py` 锁定本表映射，
> 改动路由表若偏离本节即测试失败。**改动本表时请同步更新 `check_routing.py` 与该测试**。
>
> **Lint 门禁（与路由并行）**：在跑 pytest 之前，`run_checks.py` 会对本次改动中位于
> `utils/services/routes/models` 下的 `.py` 运行 `ruff check` + `ruff format --check`（ratchet：
> 只查改动文件，存量债务随触碰逐步偿还，不因历史格式差异卡死提交）；pre-commit 与 CI
> （`.github/workflows/ci.yml`）同源接入。未装 ruff 的机器降级跳过，一旦就绪即强制执行；
> 全树审计见 `make lint`。
>
> **前端 Lint 门禁（eslint，与路由并行）**：`run_checks.py` 会对本次改动中位于 `static/js`
> 下的 `.js` 运行 eslint（配置 `app/server/eslint.config.mjs` / `package.json`，规则基线为
> eslint recommended + 放宽 `no-unused-vars.caughtErrors`）。降级策略与 ruff 一致：未装
> node / eslint 依赖的机器跳过，一旦就绪即强制执行；`make check` / `make lint-changed` 均已接入，
> 全量审计见 `make lint-js`。CI（`.github/workflows/ci.yml`）另设 Node 安装 + `make lint-js`
> 全量审计步骤（与 `make check-all` 同为权威门禁）。前端脚本走 eslint 而非 pytest，故本节
> 路由表中 `static/js/**` 行以 eslint 为检查方式（不映射到 `test_*.py`）。
>
> **前端行为测试门禁（node:test + jsdom，与路由并行）**：对已在 `check_routing.py::JS_TEST_ROUTES`
> 建档的页面脚本（`static/js/pages/upload.js` → `tests/js/test_upload.mjs`、
> `static/js/pages/reader.js` → `tests/js/test_reader.mjs`），`run_checks.py` 在 eslint 之外
> 还会运行 `node --test` 行为用例（`make check` 已接入，全量运行见 `make test-js`）。降级策略
> 与 eslint 一致：未装 node / jsdom 的机器跳过，一旦就绪即强制执行。新增**含交互逻辑**的页面
> 脚本时，请参照 `tests/js/test_upload.mjs` 的 node:test + jsdom 范式建立行为用例并在
> `JS_TEST_ROUTES` 注册（`tests/test_check_routing.py` 会校验路由两端文件真实存在）；
> 纯展示性脚本可仅走 eslint，无需注册。
>
> **门禁当前生效状态（remote 已接入；仓库已改为 Public，②③ 已核实生效，核对日期 2026-07-28）**：本仓库
> **已配置 git remote**（`origin = git@github.com:FantasyDrea/fn_novel_manager.git`，`master`
> 已推送并跟踪 `origin/master`），`.github/workflows/ci.yml` 已具备在远端 push / PR 时运行的
> 条件。三步激活待办的进度：**①配置 GitHub remote 并推送——已完成（2026-07-28 经
> `git remote -v` / `git branch -vv` 复核）**；②经 `Settings → Rules → Import a ruleset` 或
> `gh api` 导入 `.github/rulesets/require-high-risk-gate.json`——**已核实生效（2026-07-28）**；
> ③在默认分支 `master` 将 `high-risk gate (make check-all)` 勾选为必需状态检查——
> **已核实生效（2026-07-28）**。历经三步阻塞后于 2026-07-28 解除并完成：① 无凭据匿名调用 404；
> ② fine-grained PAT 无任何仓库访问权仍 404；③ 具管理员权限的 classic PAT 虽 `permissions.admin=true`，
> 但 Private 仓库受 **GitHub 免费计划**限制，rulesets 与 branch-protection 端点均 403。
> **解除**：仓库已改为 Public，`GET .../rulesets` 由 403 转 200；随即用 `curl.exe` 直连 REST 执行
> `POST .../rulesets` 导入模板，返回 HTTP 201，创建 ruleset `id=19844234`、`name=require-high-risk-gate`、
> `enforcement=active`、`include=~DEFAULT_BRANCH`（即 `master`）、`bypass_actors=[]`。
> 远端核对：`.[].name` → `require-high-risk-gate`；ruleset 明细
> `.rules[].parameters.required_status_checks[].context` → `high-risk gate (make check-all)`，与 `ci.yml`
> 的 `jobs.gate.name` 完全一致。**结论**：②③ 已在默认分支 `master` 生效，`high-risk gate (make check-all)`
> 现为必需状态检查——CI 失败将真正阻断该分支的 PR / 推送合并；变更前仍建议本地 `make check` 与可选
> `pre-commit`（见第二节 `make install-hooks`）以提前反馈。
>
> **门禁权威性（重要）**：CI（`.github/workflows/ci.yml`，push / PR 触发，`make check-all`
> 忽略路由跑**完整**高风险区套件）设计为**权威变更接收门禁**——任一 lint / 用例失败即应阻断变更接收。
> **但强制力不由 workflow 文件自身赋予**：GitHub Actions 只负责*运行并上报状态*（成功 / 红叉），
> 是否真正阻断合并取决于分支保护配置。因此**必须**在默认分支（本仓库当前为 `master`）的
> **Branch Protection 或 Repository Ruleset** 中，把 CI job **`high-risk gate (make check-all)`**
> 勾选为 **Required status check（必需状态检查）**。该名称取自 `ci.yml` 的 `jobs.gate.name`
> （`name: high-risk gate (make check-all)`），是状态检查列表中显示、需精确勾选的**权威名称**；
> 改此 `name` 须同步更新本处与远端配置。**未启用该必需状态检查时，本门禁不具强制力**——CI 失败
> 仅显示红叉，PR / 推送仍可被合并，本节所述“阻断变更接收”不成立。此项属**仓库 / 远端配置，
> workflow 文件无法自证**，需在 GitHub `Settings → Branches`（Branch protection）或
> `Settings → Rules`（Rulesets）中核对。可选（便于审计）：仓库提供 ruleset-as-code 模板
> `.github/rulesets/require-high-risk-gate.json`，经 `Settings → Rules → Import a ruleset` 或
> `gh api` 导入后即把该“必需状态检查”要求固化为可评审、可回溯的配置（不改动、也不依赖 CI 逻辑）。
>
> **远端核对**（remote 已配置，仓库已 Public；需具管理员权限的凭据。当前状态：**已生效**，见下）：
> `gh api repos/FantasyDrea/fn_novel_manager/rulesets --jq '.[].name'`（Ruleset 路径）或
> `gh api repos/FantasyDrea/fn_novel_manager/branches/master/protection/required_status_checks`
> （Branch protection 路径）应能查到 `high-risk gate (make check-all)`，查不到即门禁未生效。
> **最近一次核对（2026-07-28）：VERIFIED / 已生效**——仓库改为 Public 后，本机用 `curl.exe` 直连
> REST（无 `gh`）、以具管理员权限的 classic PAT 完成导入：`POST .../rulesets` 返回 HTTP 201，创建
> ruleset `id=19844234`。随后核对：`GET .../rulesets` 列出 `name=require-high-risk-gate`、
> `enforcement=active`、`target=branch`；ruleset 明细 `.rules[].parameters.required_status_checks[].context`
> = `high-risk gate (make check-all)`、`conditions.ref_name.include=~DEFAULT_BRANCH`。即 ②③ 已在默认分支
> `master` 生效并可远端核对到该必需状态检查。gh 可用时等价命令：
> `gh api repos/FantasyDrea/fn_novel_manager/rulesets --jq '.[].name'` → `require-high-risk-gate`；
> `gh api repos/FantasyDrea/fn_novel_manager/rulesets/19844234 --jq '.rules[].parameters.required_status_checks[].context'`
> → `high-risk gate (make check-all)`。
>
> 本地 `pre-commit`（`make install-hooks`）为**可选的快速反馈**：按第五节路由只跑受影响子集、
> 未装不阻断提交，作用是把问题提前到提交前而非取代 CI。`make doctor` 会提示该钩子是否已安装
> （未安装则输出 WARN 并提示 `make install-hooks`；WARN 不影响退出码，不改变任何启动行为）。
>
> **复发失败 → 路由/规则更新台账（纵向可核查）**：当某类失败 / 诊断摩擦反复出现并促成一次
> 路由或规则更新时，在 `check_routing.py::ROUTING_LEDGER` 追加一条（复发症状 → 规则更新 →
> 真实 `route_key` + 落地窗口 `window`）。台账与路由表同居单一事实来源，由
> `tests/test_check_routing.py` 锁定（每条 `route_key` 须命中真实路由并与实际路由一致），
> 并按 `window` 支撑下一评审窗口对“复发被路由收敛”的可比统计。它是既有路由的**审计线索**，
> 非新增维度、不绕过既有路由——新增条目请沿用真实 `route_key`。
>
> **会话证据缺口与台账复评（Better Loop，暂缓）**：上述 `ROUTING_LEDGER` 的“复发失败被路由
> 收敛”成效**目前无法验证**——Better Loop 回路评审依赖 Qoder 任务回路的会话证据，而该会话源
> 当前未启用，分析器读到的 `eligibleCount = 0`（零会话证据），只能给出静态项目侧结论，无法对
> 台账 `window`（现为 `2026-07`）做跨窗口可比统计。**启用 / 复评最小步骤**：①在 Qoder 启用任务
> 回路会话记录（会话源），使评审可读取历史任务会话；②重跑 Better Loop 分析器（`/better-loop`），
> 以 `eligibleCount > 0` 为“会话证据已可用”的达成标志；③待新会话积累出一个**晚于**台账现有
> `window` 的可比窗口后，再复评台账成效并按需在 `check_routing.py::ROUTING_LEDGER` 追加/订正条目。
> **本条仅为评审可核查性说明，不改动任何运行时逻辑与路由。**

| 改动位置 | 运行 / 验证 | 自动路由 |
| --- | --- | --- |
| `services/upload_service.py`（分章 `CHAPTER_PATTERNS` / MIME 校验） | `pytest tests/test_chapter_split.py`（含 `test_ad_filter.py`、`test_upload_validation.py`，见高风险区 #1） | ✅ `make check` |
| `utils/ad_filter.py` | `pytest tests/test_ad_filter.py` | ✅ `make check` |
| `utils/epub_builder.py` | `pytest tests/test_epub_builder.py` | ✅ `make check` |
| `services/export_service.py`（EPUB/TXT(zip) 生成与格式分发，见高风险区 #2） | `pytest tests/test_epub_builder.py`（含 `test_export.py` 直接回归导出服务） | ✅ `make check` |
| `routes/progress.py` / `services/reading_service.py`（阅读进度保存/查询） | `pytest tests/test_progress.py` | ✅ `make check` |
| `utils/security.py`（CSRF / 网关认证） | `pytest tests/test_security.py` | ✅ `make check` |
| `utils/text_utils.py` | `pytest tests/test_text_utils.py` | ✅ `make check` |
| `utils/search_utils.py`（关键词拆分/拼音/同义词扩展） | `pytest tests/test_search_utils.py` | ✅ `make check` |
| `cmd/main` / `app/ui/config`（网关 socket 绑定，见高风险区 #4） | `pytest tests/test_gateway_binding.py` | ✅ `make check` |
| `cmd/uninstall_callback`（卸载删数据闸门）/ `cmd/upgrade_init`（升级备份）/ `cmd/upgrade_callback`（完整性判定） | `pytest tests/test_lifecycle_guard.py`（从脚本提取纯逻辑并断言：`wizard_data_action` 删数据契约、备份/校验同库、integrity 判定字面值） | ✅ `make check` |
| `scripts/check_routing.py` / `scripts/run_checks.py`（路由载体自守护） | `pytest tests/test_check_routing.py` | ✅ `make check` |
| `routes/books.py` 上传校验（扩展名/大小/MIME） | `pytest tests/test_upload_validation.py` + 手测 `POST /api/books/upload` | ✅ `make check` |
| `static/js/**`（前端脚本，含上传交互 `static/js/pages/upload.js`、阅读器交互 `static/js/pages/reader.js`） | `make lint-js`（eslint 全量审计 static/js）；`make check` 对改动的 `.js` 跑 eslint（ratchet），并对 `JS_TEST_ROUTES` 已建档脚本（upload.js → `tests/js/test_upload.mjs`、reader.js → `tests/js/test_reader.mjs`）跑 node:test 行为用例（全量见 `make test-js`） | ✅ `make check`（eslint + node:test 门禁，非 pytest） |
| `models/*` 或 `app.py` 迁移逻辑 | 删除测试库后重启，确认 `db.create_all` 与 `_migrate_database` 幂等 | ✅ 回退全量 |
| `requirements.txt` | 本地 `pip install -r requirements.txt`；生产由 `cmd/main` 按 md5 自动重装 | ✅ 回退全量 |
| `cmd/*` 其余生命周期脚本（卸载删数据 / 升级备份与完整性脚本已在上表单独建档） | `appcenter-cli` 走安装/升级/卸载全流程，核对 `${TRIM_PKGVAR}/info.log` | ⚠️ 仅提示（需外部工具） |
| `manifest` / `config/*` / `wizard/*` | `fnpack` 重新打包并走安装向导验证 | ⚠️ 仅提示（需外部工具） |

## 六、约定与注意事项

- **本文件仅导航，不含业务逻辑**；改动业务代码请遵循第五节的检查路由。
- **环境变量**：`DATA_DIR`/`DB_PATH`/`UPLOAD_DIR`/`LIBRARY_DIR` 定位数据；`DEV_MODE` 跳过网关认证；端口优先级 `settings.conf PORT` > `TRIM_SERVICE_PORT` > `5000`。
- **工具链/Agent 凭证**：真实令牌（如 `GITHUB_TOKEN`）**永不入库、永不写入本文件**。取用优先级：OS 用户级环境变量（`setx` 设置，子进程自动继承）> `gh auth login`（OS 凭据库，`gh auth token` 取出）> 仓库根 `.env.local`（已被 `.gitignore` 忽略的明文兜底）。变量名契约见根目录 `.env.local.example`（已提交，仅占位符）。人与 AI 均不得在输出/日志/提交中回显完整令牌；一旦泄露立即撤销轮换。
- **测试隔离**：`tests/conftest.py` 使用临时数据目录并置 `DEV_MODE=false`，以分别覆盖“已认证网关用户”与“匿名”两条认证分支。
- **请勿提交运行时产物**：`app/server/.venv/`、`__pycache__/`、`*.db`、`uploads/`、`library/` 属数据/构建产物。

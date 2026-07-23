# AGENTS.md — 书籍小说管理器 (NovelManager) 智能体导航

> 本文件是仓库的智能体入口：帮助 AI/协作者快速定位代码、识别高风险区、并在改动后运行正确的检查。
> 仓库根 = 本目录 (`fn_novel_manager/`)；实际 FPK 应用位于 `novel-manager/`。下文所有路径均相对仓库根。

## 一、项目定位

- **是什么**：飞牛 NAS (fnOS) 第三方应用 (`.fpk`)，私人书籍/小说管理器。TXT 智能分章、在线阅读、EPUB/TXT 导出、类 Calibre 元数据管理。
- **技术栈**：Python 3.12 + Flask 3（应用工厂 `create_app`）+ Flask-SQLAlchemy + SQLite；生产用 gunicorn，默认端口 5000。
- **打包信息**：见 `novel-manager/manifest`（`appname=NovelManager`、`version=1.0.0`、`service_port=5000`、`install_dep_apps=python312`、`platform=x86,arm64,armv7`）。
- **网关接入**：`novel-manager/app/ui/config` 定义桌面入口（`gatewaySocket=app.sock`、`gatewayPrefix=/app/novel`）。

## 二、常用命令

> 测试/开发在 `novel-manager/app/server`（或 `novel-manager/app`）下执行；打包在 `novel-manager/` 下进行。

| 目的 | 命令（在指定目录执行） |
| --- | --- |
| Windows 开发服务器 | `cd novel-manager/app` → `python run_dev.py`（→ http://127.0.0.1:5000，自动置 `DEV_MODE=true`） |
| 启动前健康检查（doctor） | `cd novel-manager/app/server` → `make doctor`（Windows 无 make 等价 `.venv/Scripts/python.exe doctor.py`）：只读诊断 Python/环境变量/数据目录/依赖/端口，并提示本地 pre-commit 快速反馈钩子是否已安装（可选、非阻塞，WARN 不影响退出码），输出通过/警告/失败报告；存在 FAIL 退出码 1，`cmd/main start` 启动前亦会执行 |
| 运行测试（Windows） | `cd novel-manager/app/server` → `.venv/Scripts/python.exe -m pytest` |
| 运行测试（fnOS/CI） | `cd novel-manager/app/server` → `make test` / `make test-fast`（等价 `pytest -q`） |
| 静态检查（lint） | `cd novel-manager/app/server` → `make lint`（ruff 全树只读审计，覆盖 utils/services/routes/models；当前会暴露存量债务）；`make lint-changed` 只对本地改动文件跑 ruff（ratchet，与门禁同源） |
| 按改动跑检查路由 | `cd novel-manager/app/server` → `make check`（第五节“改动 X→跑 Y”的可执行载体：先对改动源码跑 ratchet lint（ruff），再只跑本地改动对应的测试；`make list-checks` 只看路由决策，`make check-all` 跑全量） |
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
| `templates/` · `static/` | Jinja2 页面 / CSS·JS 资源 |
| `tests/` | pytest 用例（映射见第五节） |

蓝图前缀（`app.py` 注册）：`main`→`/`、`books`→`/api/books`、`chapters`→`/api/chapters`、`progress`→`/api/reading`、`reader`→`/read`、`export`→`/export`、`shelves`→`/shelves`、`tags`→`/tags`、`folders`→`/folders`。

## 四、高风险区（改动需重点验证）

1. **文件上传** — `app/server/routes/books.py`（`POST /api/books/upload`）+ `app/server/services/upload_service.py`
   - 校验：`_validate_upload_file` 走白名单 `ALLOWED_EXTENSIONS={.txt,.epub}`、`secure_filename`、大小 ≤100MB；`upload_service` 用 `python-magic` 校验真实 MIME、`chardet` 探测编码。
   - 分章：`upload_service.CHAPTER_PATTERNS` 正则；广告清洗：`utils/ad_filter.py`。
   - 检查：`pytest tests/test_chapter_split.py tests/test_ad_filter.py tests/test_upload_validation.py`（后者直接回归 `_validate_upload_file` 与 `process_upload` 基于 python-magic 的真实 MIME 校验）。
2. **导出** — `app/server/routes/export.py`（`/export`）+ `services/export_service.py` + `utils/epub_builder.py`
   - 生成 EPUB / TXT(zip)；临时文件经 `after_this_request` 与 `app.py:_cleanup_stale_exports`（>1h）清理。
   - 检查：`pytest tests/test_epub_builder.py`。
3. **CSRF 与网关认证** — `app/server/utils/security.py`（由 `app.py` 的 `init_security` 装配）
   - CSRF：对非 `GET/HEAD/OPTIONS` 校验 Token；已认证网关用户访问 `/api/` 或 JSON 请求豁免；表单请求缺 Token 返回 403。
   - 网关认证：读取 `X-Trim-Userid` / `X-Trim-Isadmin` / `X-Trim-Username` → `g.current_user`；`DEV_MODE=true` 时模拟管理员绕过。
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
> **门禁权威性（重要）**：CI（`.github/workflows/ci.yml`，push / PR 触发，`make check-all`
> 忽略路由跑**完整**高风险区套件）为**权威变更接收门禁**——任一 lint / 用例失败即阻断变更接收。
> 本地 `pre-commit`（`make install-hooks`）为**可选的快速反馈**：按第五节路由只跑受影响子集、
> 未装不阻断提交，作用是把问题提前到提交前而非取代 CI。`make doctor` 会提示该钩子是否已安装
> （未安装则输出 WARN 并提示 `make install-hooks`；WARN 不影响退出码，不改变任何启动行为）。

| 改动位置 | 运行 / 验证 | 自动路由 |
| --- | --- | --- |
| `services/upload_service.py`（分章 `CHAPTER_PATTERNS` / MIME 校验） | `pytest tests/test_chapter_split.py`（含 `test_ad_filter.py`、`test_upload_validation.py`，见高风险区 #1） | ✅ `make check` |
| `utils/ad_filter.py` | `pytest tests/test_ad_filter.py` | ✅ `make check` |
| `utils/epub_builder.py` / `services/export_service.py` | `pytest tests/test_epub_builder.py` | ✅ `make check` |
| `utils/security.py`（CSRF / 网关认证） | `pytest tests/test_security.py` | ✅ `make check` |
| `utils/text_utils.py` | `pytest tests/test_text_utils.py` | ✅ `make check` |
| `cmd/main` / `app/ui/config`（网关 socket 绑定，见高风险区 #4） | `pytest tests/test_gateway_binding.py` | ✅ `make check` |
| `cmd/uninstall_callback`（卸载删数据闸门）/ `cmd/upgrade_init`（升级备份）/ `cmd/upgrade_callback`（完整性判定） | `pytest tests/test_lifecycle_guard.py`（从脚本提取纯逻辑并断言：`wizard_data_action` 删数据契约、备份/校验同库、integrity 判定字面值） | ✅ `make check` |
| `scripts/check_routing.py` / `scripts/run_checks.py`（路由载体自守护） | `pytest tests/test_check_routing.py` | ✅ `make check` |
| `routes/books.py` 上传校验（扩展名/大小/MIME） | `pytest tests/test_upload_validation.py` + 手测 `POST /api/books/upload` | ✅ `make check` |
| `models/*` 或 `app.py` 迁移逻辑 | 删除测试库后重启，确认 `db.create_all` 与 `_migrate_database` 幂等 | ✅ 回退全量 |
| `requirements.txt` | 本地 `pip install -r requirements.txt`；生产由 `cmd/main` 按 md5 自动重装 | ✅ 回退全量 |
| `cmd/*` 其余生命周期脚本（卸载删数据 / 升级备份与完整性脚本已在上表单独建档） | `appcenter-cli` 走安装/升级/卸载全流程，核对 `${TRIM_PKGVAR}/info.log` | ⚠️ 仅提示（需外部工具） |
| `manifest` / `config/*` / `wizard/*` | `fnpack` 重新打包并走安装向导验证 | ⚠️ 仅提示（需外部工具） |

## 六、约定与注意事项

- **本文件仅导航，不含业务逻辑**；改动业务代码请遵循第五节的检查路由。
- **环境变量**：`DATA_DIR`/`DB_PATH`/`UPLOAD_DIR`/`LIBRARY_DIR` 定位数据；`DEV_MODE` 跳过网关认证；端口优先级 `settings.conf PORT` > `TRIM_SERVICE_PORT` > `5000`。
- **测试隔离**：`tests/conftest.py` 使用临时数据目录并置 `DEV_MODE=false`，以分别覆盖“已认证网关用户”与“匿名”两条认证分支。
- **请勿提交运行时产物**：`app/server/.venv/`、`__pycache__/`、`*.db`、`uploads/`、`library/` 属数据/构建产物。

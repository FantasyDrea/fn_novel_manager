# NovelManager（书籍管理器）

飞牛 NAS（fnOS）第三方应用（`.fpk`），私人书籍/小说管理器：TXT 智能分章、在线阅读、
EPUB/TXT 导出、类 Calibre 元数据管理。技术栈为 Python 3.12 + Flask 3（应用工厂
`create_app`）+ Flask-SQLAlchemy + SQLite。

> 本文件是**面向人类开发者的入口文档**（可复现启动契约）。
> 面向 AI/协作者的仓库导航见 [`AGENTS.md`](AGENTS.md)；实际应用代码位于 [`novel-manager/`](novel-manager/)。

---

## 目录导航

| 路径 | 说明 |
| --- | --- |
| `novel-manager/app/server/` | Flask 应用（`app.py` 工厂、`config.py`、`models/`、`routes/`、`services/`、`utils/`） |
| `novel-manager/app/run_dev.py` | **本地开发入口**（Windows/POSIX） |
| `novel-manager/app/server/doctor.py` | **启动前健康检查**（只读诊断） |
| `novel-manager/app/server/.env.example` | **环境变量契约**（清单 + 默认值 + 示例） |
| `novel-manager/cmd/main` | **fnOS 生产入口**（gunicorn 启停/状态） |
| `novel-manager/manifest` · `config/` · `wizard/` | FPK 打包清单、权限/资源、安装向导 |

---

## 环境变量契约

应用通过环境变量定位数据与控制行为。**注意：应用不会自动加载 `.env` 文件**，
`.env.example` 仅作为「所有变量的权威清单、默认值与示例」。完整说明见
[`novel-manager/app/server/.env.example`](novel-manager/app/server/.env.example)。

| 变量 | 含义 | 默认 / 优先级 |
| --- | --- | --- |
| `DATA_DIR` | 数据根目录 | `CUSTOM_DATA_DIR` > `DATA_DIR` > `<仓库根>/var`（回退） |
| `CUSTOM_DATA_DIR` | fnOS 向导自定义数据目录 | 优先级最高；本地通常留空 |
| `DB_PATH` | SQLite 数据库文件 | `${DATA_DIR}/novel_manager.db` |
| `UPLOAD_DIR` | 上传临时目录 | `${DATA_DIR}/uploads` |
| `LIBRARY_DIR` | 书库目录 | `${DATA_DIR}/library` |
| `SECRET_KEY` | Flask 会话/CSRF 密钥 | 环境变量 > `${DATA_DIR}/.secret_key` > 自动生成 |
| `DEV_MODE` | 开发模式（跳过网关认证） | `true/1/yes` 生效；生产须为 `false`/留空 |
| `PORT` | 服务端口 | `settings.conf PORT` > `TRIM_SERVICE_PORT` > `5000` |

> `TRIM_SERVICE_PORT` / `TRIM_PKGVAR` / `TRIM_APPDEST` / `TRIM_PKGETC` 由 fnOS 运行时注入，
> 仅生产/打包环境使用，本地开发无需设置。

两种运行方式如何设置这些变量：
- **本地开发**：`run_dev.py` 自动调用 `dev_config.setup_dev_env()` 设置（数据目录指向 `app/test_data`、`DEV_MODE=true`），**无需手动导出**。
- **fnOS 生产**：`cmd/main` 启动时读取 `settings.conf` 并 `export` 上述变量，`DATA_DIR` 等指向 `${TRIM_PKGVAR}`。

---

## 运行方式一：本地开发（`run_dev.py`）

面向 Windows/macOS/Linux 开发机，使用 Flask 内置开发服务器，监听
`http://127.0.0.1:5000`。虚拟环境固定位于 `novel-manager/app/server/.venv`。

### Windows（PowerShell）— 从干净检出开始

```powershell
# 1) 创建虚拟环境并安装运行依赖
cd novel-manager\app\server
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2) Windows 专用：python-magic 需本地 libmagic 二进制，否则 import magic 失败
#    （upload_service 在导入期即依赖它，缺失会导致服务无法启动）
.\.venv\Scripts\python.exe -m pip install python-magic-bin

# 3)（可选）安装测试依赖
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 4) 启动前健康检查（推荐）
.\.venv\Scripts\python.exe doctor.py --dev

# 5) 启动开发服务器（切到 app 目录，用 venv 内的 python 运行）
cd ..
.\server\.venv\Scripts\python.exe run_dev.py
# 浏览器打开 http://127.0.0.1:5000
```

### macOS / Linux

```bash
# 1) 创建虚拟环境并安装运行依赖
cd novel-manager/app/server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# libmagic 一般由系统提供：Debian/Ubuntu `apt install libmagic1`，macOS `brew install libmagic`

# 2)（可选）测试依赖 + 健康检查
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python doctor.py --dev

# 3) 启动开发服务器
cd ..
./server/.venv/bin/python run_dev.py   # http://127.0.0.1:5000
```

> 提示：`run_dev.py` 位于 `app/`，而虚拟环境在 `app/server/.venv/`，因此启动时需从 `app/`
> 目录用 `server/.venv/...` 下的 python 运行。也可先激活虚拟环境后直接 `python run_dev.py`。

---

## 运行方式二：fnOS 生产（`cmd/main`，python312 运行时）

生产环境由 fnOS 平台按 FPK 生命周期驱动，**不要在 Windows 上直接运行 `cmd/main`**
（它是 bash 脚本、依赖 Linux 路径与 fnOS 环境变量）。核心行为（见
[`novel-manager/cmd/main`](novel-manager/cmd/main)）：

- **Python 运行时**：将 `/var/apps/python312/target/bin` 加入 `PATH`（依赖 `manifest` 中的 `install_dep_apps = python312`）。
- **虚拟环境**：在 `${TRIM_PKGVAR}/.venv` 创建，并按 `requirements.txt` 的 md5 变化**增量安装**依赖。
- **数据目录**：`DATA_DIR`/`DB_PATH`/`UPLOAD_DIR`/`LIBRARY_DIR` 指向 `${TRIM_PKGVAR}`，启动时确保 `library`/`uploads` 存在。
- **服务器**：`gunicorn --factory app:create_app`，同时绑定网关 `unix:${TRIM_APPDEST}/app.sock` 与回退 `127.0.0.1:${PORT}`。
- **端口**：`settings.conf PORT` > `TRIM_SERVICE_PORT` > `5000`。

生命周期管理（在 `novel-manager/` 下，由平台调用）：

```bash
bash cmd/main start     # 启动
bash cmd/main stop      # 停止
bash cmd/main status    # 状态（运行返回 0，未运行返回 3）
```

打包与安装测试使用 fnOS 工具链（`fnpack` 打包 `novel-manager/`、`appcenter-cli` 安装验证）。

---

## 健康检查 / doctor

[`novel-manager/app/server/doctor.py`](novel-manager/app/server/doctor.py) 是**只读**的启动前诊断，
不创建目录、不写密钥、不改动任何运行脚本行为。

```powershell
# 在 novel-manager/app/server/ 下（用 venv 内 python）
.\.venv\Scripts\python.exe doctor.py            # 按当前环境变量检查
.\.venv\Scripts\python.exe doctor.py --dev      # 模拟本地开发默认（DATA_DIR=app/test_data）
.\.venv\Scripts\python.exe doctor.py --port 8080 # 指定要检查的端口
```

fnOS 上排查生产环境：

```bash
cd ${TRIM_APPDEST}/server && ${TRIM_PKGVAR}/.venv/bin/python doctor.py
```

检查项：

- **运行时**：Python 版本（建议 3.12，与 fnOS python312 及 CI 一致）。
- **环境变量**：数据目录来源、`DEV_MODE`、`SECRET_KEY`（缺失时提示首次启动会自动生成）。
- **数据目录**：`DATA_DIR`/`UPLOAD_DIR`/`LIBRARY_DIR` 是否存在且可写（缺失但父目录可写 → 提醒将自动创建；父目录不可用 → 失败）。
- **依赖**：核心运行依赖逐项 `import` 校验；`gunicorn` 仅生产需要（本地缺失仅提醒）；`magic` 缺失时给出 Windows 安装提示。
- **端口**：目标端口是否已被占用。

退出码：存在 `FAIL` 返回 `1`，否则返回 `0`（`WARN` 不影响退出码）。

---

## 测试

```powershell
# Windows
cd novel-manager\app\server
.\.venv\Scripts\python.exe -m pytest        # 或 -q 安静模式
```

```bash
# fnOS / CI（Linux，需先 make test-install 安装 pytest）
cd novel-manager/app/server
make test        # 等价 pytest
make test-fast   # 等价 pytest -q
```

### 前端门禁准备（eslint / JS 行为测试）

前端脚本（`static/js`）的检查不走 pytest：需先在 `novel-manager/app/server` 下执行
`npm install` 安装 node 依赖（eslint、jsdom），之后即可运行：

```bash
cd novel-manager/app/server
npm install      # 一次性准备前端门禁依赖
make lint-js     # eslint 全量审计 static/js 前端脚本
make test-js     # node:test + jsdom 全量运行 JS 行为用例
```

命令口径与 [`AGENTS.md`](AGENTS.md) 第二节命令表一致（未装 node 依赖时门禁降级跳过，装好后即强制执行）。

改动业务代码后的检查路由（改 X → 跑 Y）见 [`AGENTS.md`](AGENTS.md) 第五节。

---

## CI 门禁 / 分支保护（导入 Ruleset）

CI（[`.github/workflows/ci.yml`](.github/workflows/ci.yml)）在 push / PR 时运行高风险套件（job 名
`high-risk gate (make check-all)`）。CI 只**运行并上报**状态，能否真正阻断合并取决于默认分支的分支保护——
须把该 job 设为 **Required status check**（背景见 [`AGENTS.md`](AGENTS.md) 第五节）。

仓库随附 ruleset-as-code 模板 [`.github/rulesets/require-high-risk-gate.json`](.github/rulesets/require-high-risk-gate.json)，
把上述 job 固化为默认分支的必需状态检查。**导入方式**：在 GitHub 仓库 **Settings → Rules → Rulesets**，点击
**New ruleset → Import a ruleset**，选择该 JSON 文件导入（亦可用
`gh api repos/{owner}/{repo}/rulesets --method POST --input .github/rulesets/require-high-risk-gate.json`）。

---

## 常见问题

- **启动报 `ModuleNotFoundError: No module named 'magic'` 或 libmagic 相关错误**：Windows 需
  `pip install python-magic-bin`；Linux/macOS 需安装系统 `libmagic`。
- **`run_dev.py` 报找不到 flask 等依赖**：确认使用的是 `server/.venv` 里的 python，而非系统 python。
- **端口 5000 被占用**：先 `doctor.py` 确认占用来源；本地 `run_dev.py` 固定使用 5000。
- **想确认数据目录/环境是否就绪**：运行 `doctor.py`（或 `--dev`），按报告修复 `FAIL` 项后再启动。

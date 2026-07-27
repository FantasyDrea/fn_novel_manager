# Makefile —— 暴露测试与检查路由的命名命令（主要面向 Linux / fnOS / CI）
# Windows 开发机若无 make，可直接运行注释中的等价命令（见 scripts/ 内脚本文档）。
#
# 用法：
#   make test         # 完整输出
#   make test-fast    # 快速安静模式 (== pytest -q，即 test:fast)
#   make test-install # 安装测试依赖
#   make lint         # ruff 全树只读审计（覆盖 utils/services/routes/models）
#   make lint-changed # 只对“本地改动”文件跑 ruff + eslint（ratchet，与 pre-commit/CI 门禁同源）
#   make lint-js      # 对 static/js 下前端脚本跑 eslint（全量只读审计，需先 npm install）
#   make check        # 先对改动源码跑 ratchet lint（ruff + eslint），再按第五节路由只跑对应测试
#   make check-all    # 忽略路由，运行完整套件（等价 make test）
#   make list-checks  # 只打印路由决策，不运行测试
#   make install-hooks# 安装 git pre-commit 钩子（提交前先 lint 改动、再按路由自动跑测试）
#   make doctor       # 启动前只读健康检查（Python/环境变量/数据目录/依赖/端口；存在 FAIL 退出码 1）

PY ?= .venv/Scripts/python.exe
NODE ?= node

.PHONY: test test-fast test-install test-js check check-all list-checks install-hooks lint lint-changed lint-js doctor

## test: 运行完整测试套件（详细输出）
test:
	$(PY) -m pytest

## test-fast: 快速测试（安静模式） —— 对应 test:fast，等价于 `pytest -q`
test-fast:
	$(PY) -m pytest -q

## test-install: 安装测试依赖（pytest + ruff）
test-install:
	$(PY) -m pip install -r requirements-dev.txt

## test-js: 运行前端页面脚本行为测试（node:test + jsdom，需先 `npm install`）
test-js:
	$(NODE) --test "tests/js/*.mjs"

## lint: ruff 静态检查 + 格式检查（全树只读审计，覆盖 utils/services/routes/models）
##       输出 file:line:col: rule；仅提供静态反馈，不改动运行时行为。当前会暴露存量债务，
##       宜逐步偿还；提交 / CI 门禁用 ratchet（见 lint-changed），只要求改动文件干净。
##       如需自动修复可手动运行： $(PY) -m ruff check --fix / $(PY) -m ruff format
lint:
	$(PY) -m ruff check utils services routes models
	$(PY) -m ruff format --check utils services routes models

## lint-changed: 只对“本地改动”里位于 utils/services/routes/models 的 .py 跑 ruff，并对改动的
##       static/js 下 .js 跑 eslint（ratchet）；与 pre-commit / CI 门禁同源（scripts/run_checks.py
##       --lint-only）。新写 / 改动代码须干净，存量债务随触碰逐步偿还。
lint-changed:
	$(PY) scripts/run_checks.py --lint-only

## lint-js: 对 static/js 下前端脚本跑 eslint（全量只读审计，需先在 server 目录 `npm install`）。
##       通过 node 直接调用本地 eslint，不依赖 npm/npx；CI 与本目标同源（见 .github/workflows/ci.yml）。
##       eslint 配置见 eslint.config.mjs / package.json。
lint-js:
	$(NODE) node_modules/eslint/bin/eslint.js static/js

## check: 把 AGENTS.md 第五节“改动 X→跑 Y”落成执行——先对改动源码跑 ratchet lint（ruff + eslint），
##        再只跑本地改动对应的测试子集
check:
	$(PY) scripts/run_checks.py

## check-all: 忽略路由，运行完整测试套件
check-all:
	$(PY) scripts/run_checks.py --all

## list-checks: 只打印路由决策（改动→将运行哪些测试），不实际运行
list-checks:
	$(PY) scripts/run_checks.py --list

## install-hooks: 安装受版本控制的 git pre-commit 钩子到 .git/hooks/
install-hooks:
	$(PY) scripts/install_hooks.py

## doctor: 启动前只读健康检查（Python/环境变量/数据目录/依赖/端口，输出通过/警告/失败报告；
##         存在 FAIL 时退出码为 1，与 cmd/main start 的启动前预检为同一脚本 doctor.py）。
doctor:
	$(PY) doctor.py

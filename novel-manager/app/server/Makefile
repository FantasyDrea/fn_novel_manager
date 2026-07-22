# Makefile —— 暴露测试与检查路由的命名命令（主要面向 Linux / fnOS / CI）
# Windows 开发机若无 make，可直接运行注释中的等价命令（见 scripts/ 内脚本文档）。
#
# 用法：
#   make test         # 完整输出
#   make test-fast    # 快速安静模式 (== pytest -q，即 test:fast)
#   make test-install # 安装测试依赖
#   make check        # 按 AGENTS.md 第五节路由，只跑“本地改动”对应的测试
#   make check-all    # 忽略路由，运行完整套件（等价 make test）
#   make list-checks  # 只打印路由决策，不运行测试
#   make install-hooks# 安装 git pre-commit 钩子（提交前按路由自动跑测试）

PY ?= .venv/Scripts/python.exe

.PHONY: test test-fast test-install check check-all list-checks install-hooks

## test: 运行完整测试套件（详细输出）
test:
	$(PY) -m pytest

## test-fast: 快速测试（安静模式） —— 对应 test:fast，等价于 `pytest -q`
test-fast:
	$(PY) -m pytest -q

## test-install: 安装测试依赖（pytest）
test-install:
	$(PY) -m pip install -r requirements-dev.txt

## check: 把 AGENTS.md 第五节“改动 X→跑 Y”落成执行——只跑本地改动对应的测试子集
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

# -*- coding: utf-8 -*-
"""doctor.py 的只读诊断行为测试。

覆盖新增的「本地 pre-commit 快速反馈门禁」检查（check_precommit_hook）三条分支：
- 未安装钩子 → WARN，且提示 make install-hooks；
- 已安装钩子 → OK；
- 非 git 仓库 / 无 git 可用 → INFO 跳过。

并锁定关键不变量：该检查只产出 WARN/OK/INFO，绝不产出 FAIL，
因此不会影响 doctor / cmd/main 的退出码与启动行为（“不改变任何运行时行为”）。
"""

import os

from server import doctor


def _hook_row(report):
    """从报告中取出唯一一条 pre-commit 钩子结果行 (status, name, detail)。"""
    rows = [r for r in report.rows if r[1] == "pre-commit 钩子"]
    assert len(rows) == 1, f"期望恰好 1 条钩子行，实际 {len(rows)} 条：{rows}"
    return rows[0]


def test_precommit_hook_missing_warns(monkeypatch, tmp_path):
    """git 仓库存在但未安装钩子：输出 WARN，并提示 make install-hooks。"""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    monkeypatch.setattr(doctor, "_git_hooks_dir", lambda: str(hooks))

    report = doctor.Report()
    doctor.check_precommit_hook(report)

    status, _, detail = _hook_row(report)
    assert status == doctor.WARN
    assert "install-hooks" in detail
    assert report.warn == 1
    assert report.ok == 0
    # 关键不变量：不产出 FAIL，退出码/启动行为不受影响。
    assert report.fail == 0


def test_precommit_hook_installed_ok(monkeypatch, tmp_path):
    """git 仓库存在且已安装钩子：输出 OK，无 WARN。"""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "_git_hooks_dir", lambda: str(hooks))

    report = doctor.Report()
    doctor.check_precommit_hook(report)

    status, _, _ = _hook_row(report)
    assert status == doctor.OK
    assert report.ok == 1
    assert report.warn == 0
    assert report.fail == 0


def test_precommit_hook_non_git_repo_info(monkeypatch):
    """非 git 仓库 / 无 git 可用：INFO 跳过，不产出 WARN/OK/FAIL。"""
    monkeypatch.setattr(doctor, "_git_hooks_dir", lambda: None)

    report = doctor.Report()
    doctor.check_precommit_hook(report)

    status, _, _ = _hook_row(report)
    assert status == doctor.INFO
    assert report.warn == 0
    assert report.ok == 0
    assert report.fail == 0


def test_git_hooks_dir_none_when_git_unavailable(monkeypatch):
    """git 不可用（未安装 / 非仓库）时 _git_hooks_dir 应静默返回 None。"""

    def _raise(*_args, **_kwargs):
        raise FileNotFoundError("git not found")

    monkeypatch.setattr(doctor.subprocess, "check_output", _raise)
    assert doctor._git_hooks_dir() is None


def test_git_hooks_dir_resolves_from_git_dir(monkeypatch, tmp_path):
    """给定 git rev-parse 输出的 .git 目录，应拼出其下的 hooks 目录。"""
    monkeypatch.setattr(
        doctor.subprocess, "check_output", lambda *_a, **_k: str(tmp_path) + "\n"
    )
    result = doctor._git_hooks_dir()
    assert result == os.path.join(os.path.abspath(str(tmp_path)), "hooks")

# Better Loop 会话证据修复排查史（一次性记录，2026-07-28）

> 本文档是 AGENTS.md 第五节「会话证据缺口与台账复评」段落外迁的一次性事故叙事归档。
> 当前状态结论与台账复评条件以 AGENTS.md 第五节为准；本文仅保留历史过程供审计回溯，不再更新。

## 背景

`check_routing.py::ROUTING_LEDGER` 的“复发失败被路由收敛”成效此前**无法验证**——
Better Loop 分析器曾读到 `eligibleCount = 0`（零会话证据），当时误判为
“Qoder 任务回路会话源未启用”。

## 排查订正（2026-07-28）

- 根因并非“会话源未启用”：Qoder 任务回路会话记录一直存在于
  `~/.qoder/projects/c-Users-Administrator-Desktop-fn_novel_manager/`（38 个可用会话）。
- 真实原因是 better-loop 插件缓存的 Windows 工作区 slug 计算保留了盘符冒号——
  探测路径为 `c:-Users-...`，而 Windows 目录名不允许含 `:`，该路径永不存在，
  导致 0/5 source roots → `eligibleCount = 0`。

## 修复与验证

- 已对插件缓存 `better-loop/scripts/session-analysis/platforms/qoder.mjs::workspaceToQoderSlug`
  打冒号净化补丁（对齐 better-harness 已有的同类修复）。
- 重跑分析器后 `eligibleCount = 38 / analyzedCount = 38 / confidence = High /
  evidenceMode = session-rich`，达成标志已满足。

## 复发注意事项

- 该补丁位于**插件缓存**，插件升级可能覆盖；若 `/better-loop` 再次报
  `eligibleCount = 0` 且探测 slug 出现 `c:-Users-...`，按同样方式复补或确认上游已修复。

结论：会话证据缺口已解除；剩余步骤（待晚于 `2026-07` 的可比窗口后复评
`ROUTING_LEDGER` 成效）以 AGENTS.md 第五节状态句为准。本条仅为评审可核查性说明，
不改动任何运行时逻辑与路由。

# Ruleset 门禁激活排查史（一次性记录，2026-07-28）

> 本文档是 AGENTS.md 第五节「门禁当前生效状态」权威段落外迁的一次性排查史归档。
> 当前生效状态与远端核对命令以 AGENTS.md 第五节为准；本文仅保留历史过程供审计回溯，不再更新。

## 背景

目标：把 `.github/rulesets/require-high-risk-gate.json` 导入远端仓库
`FantasyDrea/fn_novel_manager`，使 CI job `high-risk gate (make check-all)`
成为默认分支 `master` 的必需状态检查（Required status check）。

## 三步阻塞（导入前）

1. **无凭据匿名调用**：`GET /repos/.../rulesets` 返回 404（GitHub 对无权访问的私有仓库统一返回 404 而非 403）。
2. **fine-grained PAT 无仓库访问权**：未显式授权目标仓库与 Administration 权限的 fine-grained PAT，同样返回 404。
3. **classic PAT（管理员权限）**：`GET /repos/...` 确认 `permissions.admin=true`，但当时仓库为 **Private** 且账户为 **GitHub 免费计划**——免费计划不允许私有仓库启用 Rulesets / Branch protection，`rulesets` 与 `branch-protection` 端点均返回 **403**。

## 解除与导入（2026-07-28）

- 仓库可见性由 Private 改为 **Public**，`GET .../rulesets` 由 403 转 200。
- 本机无 `gh` CLI，用 `curl.exe` 直连 REST，以具管理员权限的 classic PAT 执行
  `POST /repos/FantasyDrea/fn_novel_manager/rulesets` 导入模板
  `.github/rulesets/require-high-risk-gate.json`，返回 **HTTP 201**。
- 创建结果：ruleset `id=19844234`、`name=require-high-risk-gate`、
  `enforcement=active`、`target=branch`、`conditions.ref_name.include=~DEFAULT_BRANCH`
  （即 `master`）、`bypass_actors=[]`。

## 导入后核对

- `GET .../rulesets` → `.[].name` 列出 `require-high-risk-gate`。
- ruleset 明细 `.rules[].parameters.required_status_checks[].context`
  = `high-risk gate (make check-all)`，与 `.github/workflows/ci.yml` 的
  `jobs.gate.name` 完全一致。

结论：必需状态检查已在默认分支 `master` 生效；后续状态变更与核对以
AGENTS.md 第五节权威段落为准。

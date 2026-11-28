# 分支合并与归档说明

日期：2026-11-29  
主线：`main`  
合并提交：`923d201`

## 一、已合并

| 分支 | 提交 | 说明 |
| --- | --- | --- |
| `feat/clause-reference-paths` | `db196d7` | 支持条款引用两跳追踪、混合条号解析和断链解释；基于合并前的 `main`，无落后提交，直接合并。 |

合并后验证：

```text
pytest -q tests/test_evidence_links.py
13 passed

npm run build
构建通过
```

合并完成后已删除远端 `feat/clause-reference-paths` 分支。

## 二、已归档的旧分支

这些分支的原始提交仍通过 annotated tag 完整保留；远端分支引用已删除，避免继续出现在活跃分支列表中。

| 归档 tag | 原分支 | 原提交 | 不直接合并的原因 |
| --- | --- | --- | --- |
| `archive/feat-clause-extraction` | `feat/clause-extraction` | `58016ff` | 早期条款抽取分支；后续 `main` 已有更新的抽取、匹配和证据实现，合并会把旧版本带回来。 |
| `archive/feat-generic-contract-fallback` | `feat/generic-contract-fallback` | `1044716` | 基于旧基线的本地兜底实验；`main` 已有更新的通用风险审查和“其他合同”兜底行为。 |
| `archive/feat-english-dialect-clauses` | `feat/english-dialect-clauses` | `6796fe2` | 英文/方言功能已通过 #37 进入 `main`；该分支剩余提交是较早的文档和报告修改，且落后于主线。 |
| `archive/feat-full-completion` | `feat/full-completion` | `bff3cc9` | 该阶段工作已通过 #36 整合；旧分支缺少后续的工作流、证据链和金额条件修复。 |
| `archive/feat-full-completion-latest` | `feat/full-completion-latest` | `684019f` | 基于 `fa6aa0d` 的旧集成分支，落后主线较多；直接合并会删除或回退后续新增的工作流和证据文件。 |

### 为什么不直接合并旧分支

旧分支不是“更新的功能分支”，而是基于旧 `main` 的历史快照。它们与当前 `main` 的差异中包含大量对现有文件的旧版本覆盖；直接合并会：

- 回退后续的工作流功能；
- 删除当前证据链和金额条件实现；
- 引入已经修复过的旧问题。

因此保留为只读 tag，而不是继续作为可合并分支。

## 三、恢复方式

需要查看或恢复某个归档分支时：

```powershell
git switch -c restore/feat-full-completion archive/feat-full-completion
```

或在 GitHub 的 Tags 页面直接查看 `archive/...` 标签。

## 四、当前状态

```text
main = 923d201
已合并：feat/clause-reference-paths
已归档：5 个历史分支
```

`peng-fang-v1.0.0` tag 仍指向合并前的 `a469ce6`，作为历史版本保留。

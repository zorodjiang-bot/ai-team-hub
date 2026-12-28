---
name: ship-clean
description: 规范提交、按模块拆 commit、阶段验收、合入主线或推送时，核查变更影响，复验最终候选并按授权交付。
---

# 交付检查

## 先定范围

查 `git status`、已暂存和未暂存差异、未跟踪文件及候选提交范围。只选本任务改动，不覆盖或夹带他人修改、临时文件和运行产物。核对其他工作树的重叠文件。

有 `.ai-team/team.json` 时，上游岗先查契约影响。已提交范围用实际基线和候选替换示例引用。在送审工作树另查未提交改动。已有完整文件清单时可重复 `--path`，覆盖新增、删除和重命名前后路径。

```sh
ai-team-hub contract impact --project . --base main --head HEAD
ai-team-hub contract impact --project .
ai-team-hub contract impact --project . --path src/api.py --path tests/test_api.py
```

MCP 用 `team_sync(action="impact", base="main", head="HEAD")` 或 `team_sync(action="impact", changed_paths=[...])`。核对 `direct_roles`、`impacted_roles` 和 `contracts`，逐项查清 `unowned_paths`、`warnings`。空结果不证明无影响。按 L2 通知受影响岗，QA 独立复验同一候选，总监只兜底未归属、冲突和阻塞。无编制时沿实际依赖手查。

## 填写五项回执

逐项填写 `review`，每项用一句话给结论和证据。不适用写原因，未验证列缺口。阻塞未解暂停合入。

| 键 | 要核实的内容 |
| --- | --- |
| contracts | 字段、数据口径、时间、缓存与上下游兼容性 |
| runtime | 调度、后台进程、并发锁、超时和配置变化 |
| tests | 每个缺陷或漏改对应的不变量断言、修前失败和修后通过证据、实际报告和界面、项目门禁 |
| docs | README、技能、契约、架构决定、失败记录和岗位交接 |
| rollback | 可回退提交、数据或配置恢复办法、不可逆影响 |

## 验证与交付

1. 先按仓库要求更新文档、归档决定和交接基线。按依赖和模块拆分可独立回滚的 Conventional Commits，核对每次暂存差异。
2. 在最终候选 SHA 上运行项目门禁、构建、静态检查和定向测试。核对退出码、通过数、跳过项及回执。项目要求验签时核实成功且回执匹配该 SHA。候选变化须重验，失败或超时停止合入并报告。
3. 合入与推送分别须用户明确授权。优先 `--ff-only` 合入已验候选，复查工作树、分支与远端引用。报告提交 SHA、类型与摘要、实测结果及回执路径、五项影响和实际推送状态。

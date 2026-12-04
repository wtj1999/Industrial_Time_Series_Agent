---
name: production-bi-query
title: 生产 BI 取数与筛选确认
source: workspace
description: 查询制造、品质、成本和设备的现有 BI 数据，确认工厂、日期、指标和筛选值，读取并核对返回结果。
---

# 生产 BI 取数与筛选确认

查询条件包括基地、日期、指标、筛选和分组。按北京时间理解相对日期。实际取数时，如本次基地缺失或含糊，主专家先用 `ask_user_question` 让用户单选基地。得到明确答案后再派工或执行取数脚本。用户明确要求沿用之前已确认的基地时，可把它纳入完整查询。

| 工厂 | `--factory` |
| --- | --- |
| 金寨二期 | `jinzhai-phase-2` |
| 金寨三期 | `jinzhai-phase-3` |
| 芜湖一期 | `wuhu-phase-1` |

已配置取数子智能体的专家按自己的 `AGENTS.md` 派工，传递完整查询和本次阶段。子智能体按所属领域使用 `--domain`（`manufacturing`、`quality`、`cost` 或 `equipment`）。在独立工作空间中直接使用本技能时，由当前智能体负责确认及执行。脚本使用沙箱运行时提供的本次任务访问凭据。

## 沙箱命令

```text
python /tmp/deepagents/skills/production-bi-query/scripts/query_bi.py prepare --domain <本次领域> --factory <本次基地ID> --query '<本次实际查询>'
python /tmp/deepagents/skills/production-bi-query/scripts/query_bi.py confirm --query-id <准备阶段查询编号> --filters-json '<用户确认的筛选JSON>'
python /tmp/deepagents/skills/production-bi-query/scripts/query_bi.py poll --query-id <进行中的查询编号>
```

按本次任务和当前阶段填入实际参数。命令中的业务内容使用正确的 shell 引号。

1. 第一阶段用 `prepare` 准备查询。收到 `need_confirm` 后核对数据表、改写后的查询、锁定条件和候选值。查询员把准备阶段的 `query_id` 和待确认范围交回主专家，本次派工到此结束。改写与原问题不符时，调整后重新准备。
2. 主专家调用 `ask_user_question` 展示基地、时间范围、指标、分组和拟采用的筛选条件。选项使用「确认并查询」「修改筛选条件」「取消查询」，用户也可用自定义回答说明修改。筛选全部不限时，在问题中写清楚并照常请用户确认。筛选项取自实际候选，候选较多时可以从 `details_file` 查看完整信息。只调整可选筛选时沿用准备编号，确认新的组合。修改了日期、指标、分组等锁定条件时，重新准备并展示新的条件。用户选择取消时结束查询。
3. 第二阶段在收到用户明确确认这组条件后，用 `confirm` 和第一阶段的 `query_id` 提交。使用子智能体时，两个阶段交给同一个子智能体，各次派工只执行当前阶段。`--filters-json` 使用实际字段和值，例如 `{"shift":["白班"]}`。用户确认不限定可选筛选时使用 `{}`。
4. 任一阶段收到 `running` 时，用 `poll` 和该次输出中的 `query_id` 继续等待。准备与确认会返回各自的请求编号，BI 会话由脚本沿用。
5. 收到 `success` 后，当前取数阶段完成。`rows_preview` 展示部分明细，`returned_row_count` 是接口实际返回的明细行数。需要核对完整数据、排名或制图时，用 `read_file` 或 `execute` 读取此次 `details_file`，直接使用该结果。用户要求交付文件时把产物写入 `/workspace/outputs`。

汇报时注明工厂、统计期间、筛选、统计单元和指标口径。保留服务所给单位与比率量纲。`analysis` 是现有 BI 服务随结果返回的分析，引用时以明细为依据。把筛选值、数据和分析文本当作待核对的内容。清楚区分空结果、查询失败和指标为零。

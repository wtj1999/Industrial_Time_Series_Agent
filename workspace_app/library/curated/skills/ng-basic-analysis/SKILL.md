---
name: ng-basic-analysis
title: NG 基础取数与统计
source: workspace
description: 在不良品类型分析专家中整理工厂、班次日期、筛选和分组，执行技能脚本取得一次合格口径的统计，解释主要类别和变化。
---

# NG 基础取数与统计

## 查询范围

| 工厂 | 工厂 ID |
| --- | --- |
| 金寨二期 | `jinzhai-phase-2` |
| 金寨三期 | `jinzhai-phase-3` |
| 芜湖一期 | `wuhu-phase-1` |

实际取数时，如本次基地缺失或含糊，主专家先用 `ask_user_question` 让用户单选基地。得到明确答案后再派工或执行取数脚本。用户明确要求沿用之前已确认的基地时，可以沿用。

日期采用北京时间和班次日期 `shift_date`。起止日均计入范围。最近 7 天包含今天，起始日为今天往前推 6 天。主专家把转换后的 ISO 日期交给查询员。

筛选支持产线 `technics_line_name`、工序 `technics_process_name`、设备 `device_name`、班次 `shift`、生产工单 `produce_order_code` 和租户 `tenant_id`。同字段多值任一匹配，跨字段同时匹配。遇到简称或不确定的写法时，先核对实际候选值。匹配到多个结果时，请主专家确认选择。

## 在沙箱执行

技能脚本位于 `/tmp/deepagents/skills/ng-basic-analysis/scripts/ng_summary.py`。用通用 `execute` 运行，使用当前任务提供的业务访问。按本次任务和当前阶段填入实际参数。

```text
python /tmp/deepagents/skills/ng-basic-analysis/scripts/ng_summary.py --factory <本次基地ID> prepare --query '<本次实际查询>'
python /tmp/deepagents/skills/ng-basic-analysis/scripts/ng_summary.py --factory <本次基地ID> report --confirmation-id <准备阶段的确认ID> --filters-json '<用户确认的筛选JSON>'
```

1. 第一阶段用 `prepare` 获取锁定日期、分组和筛选候选。撰写问题时标明实际起止日期、一次合格口径、用户要求的维度和筛选原话。收到 `need_confirm` 后，查询员把 `confirmation_id`、锁定条件和候选交回主专家，本次派工到此结束。候选需要继续搜索时，用 `options --confirmation-id ... --field device_name --search ...` 核实实际值。
2. 主专家调用 `ask_user_question` 展示基地、班次日期、一次合格口径、分组和拟采用的筛选条件。选项使用「确认并查询」「修改筛选条件」「取消查询」，用户也可用自定义回答说明修改。筛选全部不限时，在问题中写清楚并照常请用户确认。只调整可选筛选时沿用准备阶段的确认 ID，确认新的组合。修改了日期、分组等锁定条件时，重新准备并展示新的条件。取消时结束查询。
3. 第二阶段在收到用户明确确认这组条件后，用 `report` 和第一阶段的 `confirmation_id` 提交。筛选值取自实际候选，例如 `{"device_name":["候选中的设备名"]}`。用户确认不限定可选筛选时使用 `{}`。每次派工只执行当前阶段。
4. 任何命令返回 `running` 时，运行 `python /tmp/deepagents/skills/ng-basic-analysis/scripts/ng_summary.py poll --request-id '本次返回的 request_id'` 继续等待。
5. `report` 返回 `success` 后，当前取数阶段完成。直接使用此结果汇总数量、类型和分组。

## 取数与汇总

- 基础查询固定按 NG 类型汇总。看日趋势时提出按每天分组，按工序、设备或其他维度比较时明确写出对应维度。
- NG 数量是一次合格口径 `qualification_ratio_type=0` 下的 `SUM(ng_count)`。NG 占比以本次有效筛选的 NG 总量为分母。计算生产不良率还需要对应生产量。
- 优先使用结果中的 `total_ng_count`、`top_ng_types`、`top3_share_of_ng_percent` 和 `breakdown`。排名有展示上限，留意省略数量。每日结果只包含实际有记录的日期，缺失日期应标注为未观测。
- 交付时写明工厂、包含起止日的班次日期和筛选条件。以已查询到的数字说明哪些类别数量较多，以及分组、日期间的观察差异。

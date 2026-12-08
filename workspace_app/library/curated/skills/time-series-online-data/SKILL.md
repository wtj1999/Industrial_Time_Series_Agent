---
name: time-series-online-data
title: 工厂时序数据读取
description: 使用平台已有的工厂 OnlineSource 配置直连 MySQL 协议数仓，查找在线时序表和字段，按设备及时间范围导出采样记录。
source: workspace
---

# 获取在线时序数据

在沙箱使用 PyMySQL 运行查询脚本，直接连接 MySQL 协议数仓。缺少 PyMySQL 时用 `install_python_packages` 安装。脚本默认读取技能配套的 `references/CONNECTIONS.md`，其中的连接参数与平台已有的 `ONLINE_SOURCES` 对应。查询时直接运行脚本，使用命令结果中的字段和记录数。

平台现有的数据源编号为 `jinzhai-phase2`、`jinzhai-phase3`、`wuhu-phase1` 和 `xinzhan-phase2`。数据库及端口来自已有配置。表列表沿用在线数据源的口径，显示包含 `insert_time` 的正式表。

```bash
reader=/tmp/deepagents/skills/time-series-online-data/scripts/query.py
python "$reader" sources
python "$reader" tables --source wuhu-phase1
python "$reader" schema --source wuhu-phase1 --table 实际表名
python "$reader" fetch --source wuhu-phase1 --table 实际表名 \
  --start '2026-12-01 00:00:00' --end '2026-12-02 00:00:00' \
  --value 实际指标列 --filter '实际设备列=实际设备编号' \
  --output /workspace/work/time-series/source.csv
```

- 使用 `schema` 中的真实字段。默认时间列为 `insert_time`，其他时间列显式传入 `--time-column`。时间按工厂本地时间解释，查询区间为 `[start, end)`。多个指标重复传入 `--value`，需要一起导出设备或产线标识时使用 `--include`，等值筛选可重复传入 `--filter`。
- `fetch` 默认按时间升序取 5,000 行。使用 `--limit` 指定行数，取时间范围内的末段用 `--latest`。收到 `truncated: true` 时报告截断，按需要缩小范围后再查询。CSV 使用 UTF-8 BOM，空单元格保留为空。
- 将实际导出路径、时间列、筛选、记录数及截断状态交回主专家。业务分析交付放在 `outputs/`，供其他子智能体使用的中间数据放在 `work/`。

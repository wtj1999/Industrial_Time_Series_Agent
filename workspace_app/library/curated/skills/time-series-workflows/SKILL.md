---
name: time-series-workflows
title: 时序分析、异常检测与预测
description: 对 CSV、Excel 和 Parquet 时序数据核验采样质量，计算趋势与周期、检测异常时段，并用时间留出回测验证预测。
source: workspace
---

# 独立时序计算

脚本位于 `/tmp/deepagents/skills/time-series-workflows/scripts/`。统一传入文件路径、真实时间列和指标列。工厂的本地时间默认使用 `Asia/Shanghai`。Unix 时间戳需要明确 `--epoch-unit s`、`ms`、`us` 或 `ns`。多设备数据用 `--filter '设备列=设备编号'` 分别处理。重复时点默认提示核对，只有确定了口径才使用 `--duplicates mean` 或 `--duplicates last`。

```bash
scripts=/tmp/deepagents/skills/time-series-workflows/scripts
python "$scripts/analyze.py" --input inputs/sample.csv --time timestamp --value temperature
python "$scripts/detect.py" --input inputs/sample.csv --time timestamp --value temperature --method hampel --window 21
python "$scripts/forecast.py" --input inputs/sample.csv --time timestamp --value temperature --steps 12
```

## 分析

`analyze.py` 统计有效样本、缺失、重复、时间间隔和大缺口，按实际时间拟合线性趋势并生成滚动趋势图。规则且完整的序列提供自相关与频谱周期候选。均值变化使用相邻窗口对比，输出有待核对的候选时点。可以重复 `--value` 分析多个指标。输出 `statistics.csv`、`analysis.json` 和 `trend.png`。

## 异常检测

`detect.py` 支持 `hampel` 滚动中位数与 MAD、`isolation-forest` 滑窗特征评分和 `threshold` 工程上下限。用 `--window` 指定窗口点数，隔离森林可用 `--contamination` 设置预期异常比例。工程阈值模式传入 `--lower` 或 `--upper`。连续异常按时间断点和缺失分段。输出 `scores.csv`、`intervals.csv`、`detection.json` 和 `anomalies.png`。

## 预测

`forecast.py` 一次处理一条指标序列。默认比较朴素与漂移基线。明确季节周期时，`--period` 按点数加入季节朴素基线。用末段留出样本比较 MAE、RMSE 和 sMAPE。遇到不规则时间时，在确认口径后用 `--resample 5min` 指定均值汇总间隔。用 `--fill-limit` 允许有限步数的向前填补。

用户指定已有外部模型时，通过 `--model` 选择 `sundial`、`toto-2`、`timer-s1`、`chronos-2`、`timesfm-2.5`、`moirai-2.0-R-small` 或 `tirex-1.1-gifteval`。请求直接发给预测服务，使用 `model`、`dataList` 和 `predictionLength`。模型响应的 P50 用作点预测，P10 到 P90 为模型分位数。使用 `--backtest` 对外部模型做一次末段留出回测，再单独运行未来预测。输出 `forecast.csv`、`forecast.json` 和 `forecast.png`。

三类脚本都支持 `--output-dir`。组合任务为每项任务选择单独的 `outputs/` 子目录，并把生成的表、图和摘要路径交回主专家。

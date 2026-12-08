"""Forecast a regular series with local baselines or the existing inference service."""

import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import numpy as np
import pandas as pd

from series_io import add_input_options, plot_rows, read_series, run_cli, save_figure, write_csv, write_report


BASELINES = ('naive', 'drift', 'seasonal-naive')
PREDICTION_ENDPOINTS = {
    'sundial': 19053,
    'toto-2': 19053,
    'timer-s1': 19054,
    'chronos-2': 19054,
    'timesfm-2.5': 19054,
    'moirai-2.0-R-small': 19054,
    'tirex-1.1-gifteval': 19054,
}
QUANTILES = [f'p{level}' for level in range(10, 100, 10)]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def infer(model, train, horizon, endpoint):
    endpoint = endpoint or f'http://10.2.128.43:{PREDICTION_ENDPOINTS[model]}/time/seriesPredict'
    address = urlsplit(endpoint)
    if address.scheme not in ('http', 'https') or not address.hostname or address.username or address.password:
        raise ValueError('预测接口需要有效的 HTTP 或 HTTPS 地址。')
    payload = {'model': model, 'dataList': [train.tolist()], 'predictionLength': horizon}
    request = Request(endpoint, data=json.dumps(payload, allow_nan=False).encode(), method='POST',
                      headers={'Content-Type': 'application/json'})
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=40) as response:
            body = json.load(response)
    except HTTPError as exc:
        raise ValueError(f'预测服务返回 HTTP {exc.code}。') from exc
    except (URLError, OSError, ValueError) as exc:
        raise ValueError('沙箱连接预测服务失败，或响应不是有效的 JSON。') from exc
    if not isinstance(body, dict) or body.get('code') != 'success':
        raise ValueError('预测服务返回了失败状态。')
    try:
        result = np.asarray(body.get('predict_data_result'), dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError('预测响应缺少数值分位数。') from exc
    if result.shape != (1, horizon, len(QUANTILES)) or not np.isfinite(result).all():
        raise ValueError('预测响应不符合 [1, 预测步数, 9] 的有限数值分位数格式。')
    quantiles = result[0]
    if np.any(np.diff(quantiles, axis=1) < 0):
        raise ValueError('预测服务返回的分位数次序异常。')
    return quantiles


def regular_series(series, interval, fill_limit):
    first, last = series.first_valid_index(), series.last_valid_index()
    values = series.loc[first:last]
    trimmed = len(series) - len(values)
    if interval:
        step = pd.Timedelta(interval)
        if pd.isna(step) or step <= pd.Timedelta(0):
            raise ValueError('重采样间隔须是正的固定时长，例如 5min 或 1h。')
        if (values.index[-1] - values.index[0]) / step > 1_000_000:
            raise ValueError('该时间范围与间隔会产生超过一百万个重采样点，请调整范围或间隔。')
        values = values.resample(step).mean()
    if len(values) < 4:
        raise ValueError('预测需要至少 4 个有效时间位置。')
    frequency = pd.infer_freq(values.index)
    if frequency is None:
        raise ValueError('采样不规则。确认汇总间隔后再用 --resample。')
    missing = int(values.isna().sum())
    if missing and fill_limit:
        values = values.ffill(limit=fill_limit)
    if values.isna().any():
        raise ValueError('预测序列还有缺失。请选连续数据，或明确重采样和 --fill-limit 的填补口径。')
    return values, frequency, {'resample': interval, 'trimmed_edge_rows': trimmed, 'filled_values': missing}


def baseline(name, values, steps, period):
    if name == 'drift':
        slope = (values[-1] - values[0]) / (len(values) - 1)
        return values[-1] + slope * np.arange(1, steps + 1)
    if name == 'seasonal-naive':
        return np.resize(values[-period:], steps)
    return np.repeat(values[-1], steps)


def errors(actual, predicted):
    absolute = np.abs(actual - predicted)
    denominator = np.abs(actual) + np.abs(predicted)
    smape = np.divide(200 * absolute, denominator, out=np.zeros_like(absolute), where=denominator > 0)
    return {'mae': float(absolute.mean()), 'rmse': float(np.sqrt(np.mean(absolute ** 2))),
            'smape_percent': float(smape.mean())}


def local_models(args, train, actual, context, length):
    seasonal = args.period is not None and len(train) >= 2 * args.period
    if args.model == 'seasonal-naive' and not seasonal:
        raise ValueError('季节朴素模型需要 --period，且回测训练段至少覆盖两个周期。')
    candidates = (BASELINES if seasonal else BASELINES[:2]) if args.model == 'auto' else (args.model,)
    predictions = {name: baseline(name, train, len(actual), args.period) for name in candidates}
    evaluated = {name: errors(actual, forecast) for name, forecast in predictions.items()}
    model = min(candidates, key=lambda name: evaluated[name]['mae'])
    point = predictions[model] if args.backtest else baseline(model, context, length, args.period)
    return model, point, {'steps': len(actual), 'train_points': len(train), 'models': evaluated}


def forecast(args):
    if args.steps < 1 or args.fill_limit < 0 or args.history < 4 or (args.period is not None and args.period < 2):
        raise ValueError('请核对预测步数、填补步数、历史长度和季节周期。')
    frame, quality = read_series(args)
    if len(frame.columns) != 1:
        raise ValueError('一次选择一个指标预测。')
    name = frame.columns[0]
    series, frequency, preparation = regular_series(frame[name], args.resample, args.fill_limit)
    values = series.to_numpy()
    external = args.model in PREDICTION_ENDPOINTS
    holdout = args.steps if args.backtest else min(max(2, args.steps), len(values) // 3)
    if len(values) - holdout < 2:
        raise ValueError('回测留出后的历史长度不足，请缩小回测步数。')
    train, actual = values[:-holdout], values[-holdout:]
    time = series.index[-holdout:] if args.backtest else pd.date_range(
        start=series.index[-1], periods=args.steps + 1, freq=frequency,
    )[1:]
    distribution = None
    evaluation = None
    context_points = len(train) if args.backtest else len(values)
    if external:
        context = (train if args.backtest else values)[-args.history:]
        context_points = len(context)
        distribution = infer(args.model, context, len(time), args.endpoint)
        point, model = distribution[:, 4], args.model
        if args.backtest:
            evaluation = {'steps': holdout, 'train_points': context_points, 'models': {model: errors(actual, point)}}
    else:
        model, point, evaluation = local_models(args, train, actual, values, len(time))
    if not np.isfinite(point).all():
        raise ValueError('预测值不是有限数值，请核对输入量级。')

    result = pd.DataFrame({'time': time, 'forecast': point})
    if args.backtest:
        result['actual'] = actual
    if distribution is not None:
        for index, label in enumerate(QUANTILES):
            result[label] = distribution[:, index]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    table = args.output_dir / 'forecast.csv'
    plot = args.output_dir / 'forecast.png'
    write_csv(result, table)
    figure, panels = plot_rows(1)
    axes = panels[:, 0]
    axis = axes[0]
    history = (series.iloc[:-holdout] if args.backtest else series).tail(500)
    axis.plot(history.index, history, color='#4675ad', label='History')
    if args.backtest:
        axis.plot(time, actual, color='#45926f', label='Held-out observations')
    axis.plot(time, point, color='#bd632a', label='Forecast')
    if distribution is not None:
        axis.fill_between(time, distribution[:, 0], distribution[:, -1], color='#eabd95', alpha=.4, label='P10–P90')
    axis.set_title(str(name), loc='left')
    axis.legend(loc='best')
    save_figure(figure, axes, series.index.tz, plot)
    report = {'mode': 'backtest' if args.backtest else 'forecast', 'metric': name, 'model': model,
              'data': quality, 'preparation': preparation, 'frequency': frequency, 'context_points': context_points,
              'steps': len(time), 'start': time[0].isoformat(), 'end': time[-1].isoformat(),
              'quantiles': QUANTILES if external else [], 'evaluation': evaluation}
    return {'model': model, 'steps': len(time), 'evaluation': evaluation,
            **write_report(args.output_dir / 'forecast.json', report, [table, plot])}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    add_input_options(parser, 'forecast')
    parser.add_argument('--steps', type=int, default=12)
    parser.add_argument('--model', choices=('auto', *BASELINES, *PREDICTION_ENDPOINTS), default='auto')
    parser.add_argument('--period', type=int)
    parser.add_argument('--resample')
    parser.add_argument('--fill-limit', type=int, default=0)
    parser.add_argument('--history', type=int, default=1024, help='外部模型使用的最多历史点数')
    parser.add_argument('--endpoint', help='已授权的外部预测接口地址')
    parser.add_argument('--backtest', action='store_true')
    run_cli(parser, forecast)

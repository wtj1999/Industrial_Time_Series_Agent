"""Summarize sampling, trends and periodicity in observed time series."""

import argparse

import numpy as np
import pandas as pd
from scipy import signal, stats

from series_io import add_input_options, plot_rows, read_series, run_cli, sampling, save_figure, write_csv, write_report


def time_structure(values, interval):
    if len(values) < 12 or not np.ptp(values):
        return {'autocorrelation': [], 'periods': []}
    centered = signal.detrend(values)
    if np.linalg.norm(centered) <= np.finfo(float).eps * np.linalg.norm(values) * 10:
        return {'autocorrelation': [], 'periods': []}
    frequency, power = signal.periodogram(centered, window='hann', scaling='spectrum')
    eligible = np.flatnonzero((frequency >= 3 / len(values)) & (frequency <= 1 / 3))
    peaks = np.intersect1d(signal.find_peaks(power)[0], eligible)
    strongest = sorted(peaks, key=lambda position: power[position], reverse=True)[:3]
    total = float(power[1:].sum())
    periods = [{'steps': float(1 / frequency[i]), 'seconds': float(interval / frequency[i]),
                'relative_power': float(power[i] / total)} for i in strongest if total > 0]
    covariance = signal.correlate(centered, centered, method='fft')[len(values) - 1:]
    lag = min(24, len(values) // 3)
    acf = [{'lag': i, 'correlation': float(covariance[i] / covariance[0])} for i in range(1, lag + 1)]
    return {'autocorrelation': acf, 'periods': periods}


def mean_shifts(series, window):
    left = series.shift(1).rolling(window)
    right = series.iloc[::-1].rolling(window)
    step = right.mean().iloc[::-1] - left.mean()
    deviation = ((left.var(ddof=0) + right.var(ddof=0).iloc[::-1]) / 2).clip(lower=0).pow(0.5)
    precision = np.finfo(float).eps * max(1, series.abs().max())
    scores = step.abs().div(deviation.clip(lower=precision)).fillna(0).to_numpy()
    peaks, _ = signal.find_peaks(scores, height=3, distance=window)
    return [{'time': series.index[i].isoformat(), 'mean_change': float(step.iloc[i]),
             'score': float(scores[i])} for i in sorted(peaks, key=lambda i: scores[i], reverse=True)[:5]]


def summarize(series):
    valid = series.dropna()
    summary = {'metric': series.name, 'valid': len(valid), 'missing': int(series.isna().sum())}
    if not len(valid):
        return summary
    values = valid.to_numpy()
    summary.update(mean=float(valid.mean()), median=float(valid.median()), min=float(valid.min()), max=float(valid.max()),
                   p05=float(valid.quantile(.05)), p95=float(valid.quantile(.95)),
                   std=float(valid.std(ddof=0)))
    hours = (valid.index - valid.index[0]).total_seconds().to_numpy() / 3600
    if len(valid) >= 2:
        fit = stats.linregress(hours, values)
        summary.update(slope_per_hour=float(fit.slope), r2=float(fit.rvalue ** 2) if np.isfinite(fit.rvalue) else None)
    return summary


def analyze(args):
    if args.window < 3:
        raise ValueError('滚动窗口至少需要 3 个点。')
    frame, quality = read_series(args)
    cadence = sampling(frame.index)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    figure, panels = plot_rows(len(frame.columns))
    axes = panels[:, 0]
    statistics = []
    details = {}
    for axis, name in zip(axes, frame.columns, strict=True):
        series = frame[name]
        statistics.append(summarize(series))
        details[name] = {}
        if cadence['regular']:
            details[name]['mean_shift_candidates'] = mean_shifts(series, args.window)
            if series.notna().all():
                details[name].update(time_structure(series.to_numpy(), cadence['median_interval_seconds']))
        axis.plot(series.index, series, label='Observed', linewidth=1, color='#4675ad')
        rolling = series.rolling(args.window, min_periods=max(2, args.window // 3)).median()
        axis.plot(rolling.index, rolling, label='Rolling median', linewidth=1.3, color='#bd632a')
        axis.set_title(str(name), loc='left')
        axis.legend(loc='best')

    statistics_file = args.output_dir / 'statistics.csv'
    plot = args.output_dir / 'trend.png'
    write_csv(pd.DataFrame(statistics), statistics_file)
    save_figure(figure, axes, frame.index.tz, plot)
    report = {'data': quality, 'sampling': cadence, 'window': args.window,
              'statistics': statistics, 'time_structure': details}
    return {'rows': len(frame), 'sampling': cadence,
            **write_report(args.output_dir / 'analysis.json', report, [statistics_file, plot])}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    add_input_options(parser, 'analysis')
    parser.add_argument('--window', type=int, default=21)
    run_cli(parser, analyze)

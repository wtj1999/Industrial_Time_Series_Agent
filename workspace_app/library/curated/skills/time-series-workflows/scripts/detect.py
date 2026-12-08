"""Score point and window anomalies and identify consecutive anomaly intervals."""

import argparse

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from series_io import add_input_options, plot_rows, read_series, run_cli, sampling, save_figure, time_deltas, write_csv, write_report


def runs(index, mask, gap_seconds):
    positions = np.flatnonzero(mask)
    if len(positions):
        boundaries = np.diff(positions) > 1
        if gap_seconds is not None:
            boundaries |= time_deltas(index[positions]) > gap_seconds
        yield from np.split(positions, np.flatnonzero(boundaries) + 1)


def hampel_scores(series, window, gap_seconds):
    scores = pd.Series(np.nan, index=series.index)
    minimum = max(5, (window + 1) // 2)
    for positions in runs(series.index, series.notna(), gap_seconds):
        segment = series.iloc[positions]
        if len(segment) < minimum:
            continue
        rolling = segment.rolling(window, center=True, min_periods=minimum)
        center = rolling.median()
        mad = rolling.apply(lambda values: np.median(np.abs(values - np.median(values))), raw=True)
        precision = np.finfo(float).eps * max(1, segment.abs().max())
        scores.iloc[positions] = segment.sub(center).abs().div((1.4826 * mad).clip(lower=precision)).to_numpy()
    return scores


def window_features(segment, window):
    rolling = segment.rolling(window)
    return pd.DataFrame({'mean': rolling.mean(), 'std': rolling.std(ddof=0),
                         'range': rolling.max() - rolling.min(), 'change': segment.diff(window - 1)}).dropna()


def forest_scores(series, window, fraction, gap_seconds):
    segments = [series.iloc[positions] for positions in runs(series.index, series.notna(), gap_seconds)
                if len(positions) >= window]
    if not segments:
        return pd.Series(np.nan, index=series.index), None
    features = pd.concat([window_features(segment, window) for segment in segments])
    if len(features) < 8:
        return pd.Series(np.nan, index=series.index), None
    detector = IsolationForest(n_estimators=80, contamination=fraction, random_state=42, n_jobs=1)
    detector.fit(features)
    scores = pd.Series(-detector.score_samples(features), index=features.index).reindex(series.index)
    return scores, float(-detector.offset_)


def score(series, args, gap_seconds):
    if args.method == 'hampel':
        return hampel_scores(series, args.window, gap_seconds), args.sigma
    if args.method == 'isolation-forest':
        return forest_scores(series, args.window, args.contamination, gap_seconds)
    errors = []
    if args.lower is not None:
        errors.append((args.lower - series).clip(lower=0))
    if args.upper is not None:
        errors.append((series - args.upper).clip(lower=0))
    return pd.concat(errors, axis=1).max(axis=1), 0


def intervals(name, scores, flagged, gap_seconds):
    for positions in runs(scores.index, flagged.to_numpy(), gap_seconds):
        selected = scores.iloc[positions]
        start, end = selected.index[0], selected.index[-1]
        yield {'metric': name, 'start': start.isoformat(), 'end': end.isoformat(), 'points': len(selected),
               'duration_seconds': (end - start).total_seconds(), 'peak_at': selected.idxmax().isoformat(),
               'peak_score': float(selected.max())}


def detect(args):
    if args.method == 'threshold':
        bounds = [value for value in (args.lower, args.upper) if value is not None]
        if not bounds or not all(np.isfinite(bounds)) or bounds != sorted(bounds):
            raise ValueError('工程阈值需要有效的 --lower 或 --upper，上限须不低于下限。')
    elif args.window < 5 or not 0 < args.contamination <= .5 or not np.isfinite(args.sigma) or args.sigma <= 0:
        raise ValueError('窗口至少为 5，异常比例须在 (0, 0.5]，Hampel 分数阈值须大于 0。')
    frame, quality = read_series(args)
    cadence = sampling(frame.index)
    nominal = cadence['median_interval_seconds']
    gap_seconds = 1.5 * nominal if nominal is not None else None
    figure, panels = plot_rows(len(frame.columns))
    axes = panels[:, 0]
    details = {}
    scored_rows = []
    events = []
    for axis, name in zip(axes, frame.columns, strict=True):
        values = frame[name]
        scores, threshold = score(values, args, gap_seconds)
        flagged = scores.gt(threshold) if threshold is not None else pd.Series(False, index=frame.index)
        grouped = list(intervals(name, scores, flagged, gap_seconds))
        events.extend(grouped)
        details[name] = {'scored': int(scores.notna().sum()), 'anomalies': int(flagged.sum()),
                         'intervals': len(grouped), 'score_threshold': threshold}
        scored_rows.append(pd.DataFrame({'time': frame.index, 'metric': name, 'value': values.to_numpy(),
                                         'score': scores.to_numpy(), 'anomaly': flagged.to_numpy()}))
        axis.plot(values.index, values, label='Observed', linewidth=1, color='#4675ad')
        axis.scatter(values.index[flagged], values[flagged], label='Anomaly', color='#bd4650', s=16)
        axis.set_title(str(name), loc='left')
        axis.legend(loc='best')

    args.output_dir.mkdir(parents=True, exist_ok=True)
    scores_file = args.output_dir / 'scores.csv'
    intervals_file = args.output_dir / 'intervals.csv'
    plot = args.output_dir / 'anomalies.png'
    write_csv(pd.concat(scored_rows, ignore_index=True), scores_file)
    write_csv(pd.DataFrame(events, columns=['metric', 'start', 'end', 'points', 'duration_seconds', 'peak_at', 'peak_score']),
              intervals_file)
    save_figure(figure, axes, frame.index.tz, plot)
    report = {'method': args.method, 'data': quality, 'sampling': cadence, 'parameters': {
        'window': args.window, 'sigma': args.sigma, 'contamination': args.contamination,
        'lower': args.lower, 'upper': args.upper,
    }, 'metrics': details}
    return {'metrics': details, **write_report(args.output_dir / 'detection.json', report,
                                               [scores_file, intervals_file, plot])}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    add_input_options(parser, 'anomalies')
    parser.add_argument('--method', choices=('hampel', 'isolation-forest', 'threshold'), default='hampel')
    parser.add_argument('--window', type=int, default=21)
    parser.add_argument('--sigma', type=float, default=3.5)
    parser.add_argument('--contamination', type=float, default=.02)
    parser.add_argument('--lower', type=float)
    parser.add_argument('--upper', type=float)
    run_cli(parser, detect)

"""Input normalization and artifact utilities shared by the time-series scripts."""

import json
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd


def add_input_options(parser, output):
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--time', required=True, help='时间列')
    parser.add_argument('--value', required=True, action='append', help='数值指标列')
    parser.add_argument('--filter', action='append', default=[], help='字段=值')
    parser.add_argument('--sheet', help='Excel 工作表名，默认首个工作表')
    parser.add_argument('--timezone', default='Asia/Shanghai')
    parser.add_argument('--epoch-unit', choices=('s', 'ms', 'us', 'ns'))
    parser.add_argument('--duplicates', choices=('error', 'mean', 'last'), default='error')
    parser.add_argument('--output-dir', type=Path, default=Path('outputs/time-series') / output)


def read_table(path, columns, sheet):
    suffix = path.suffix.lower()
    if suffix in ('.csv', '.tsv'):
        separator = '\t' if suffix == '.tsv' else ','
        try:
            return pd.read_csv(path, sep=separator, usecols=columns.__contains__, encoding='utf-8-sig')
        except UnicodeDecodeError:
            return pd.read_csv(path, sep=separator, usecols=columns.__contains__, encoding='gb18030')
    if suffix == '.xlsx':
        return pd.read_excel(path, sheet_name=0 if sheet is None else sheet, usecols=columns.__contains__)
    if suffix == '.parquet':
        return pd.read_parquet(path, columns=sorted(columns))
    raise ValueError('支持 CSV、TSV、XLSX 和 Parquet 时序文件。')


def timestamps(values, timezone, epoch_unit):
    try:
        zone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError('请指定有效的 IANA 时区，例如 Asia/Shanghai。') from exc
    if epoch_unit:
        numeric = pd.to_numeric(values, errors='coerce')
        return pd.to_datetime(numeric, unit=epoch_unit, errors='coerce', utc=True).dt.tz_convert(zone)

    text = values.astype('string').str.strip()
    present = text.dropna()
    if len(present) and present.str.fullmatch(r'[+-]?\d+(?:\.\d+)?').all():
        raise ValueError('数值型时间戳需要使用 --epoch-unit 明确单位。')
    offset = text.str.contains(r'(?:[zZ]|[+-]\d{2}:?\d{2})$', na=False)
    naive = pd.to_datetime(text.mask(offset), format='mixed', errors='coerce')
    localized = naive.dt.tz_localize(zone, ambiguous='NaT', nonexistent='NaT')
    explicit = pd.to_datetime(text.where(offset), format='mixed', errors='coerce', utc=True)
    return explicit.fillna(localized.dt.tz_convert('UTC')).dt.tz_convert(zone)


def read_series(args):
    metrics = list(dict.fromkeys(args.value))
    if args.time in metrics:
        raise ValueError('时间列和指标列需要分别指定。')
    selectors = []
    for text in args.filter:
        name, separator, value = text.partition('=')
        if not separator or not name or not value:
            raise ValueError('筛选条件的格式为 字段=值。')
        selectors.append((name, value))
    required = {args.time, *metrics, *(name for name, _ in selectors)}
    raw = read_table(args.input, required, args.sheet)
    missing_columns = required - set(raw.columns)
    if missing_columns:
        raise ValueError(f'输入文件缺少列 {", ".join(sorted(missing_columns))}。')
    original_rows = len(raw)
    for name, value in selectors:
        raw = raw[raw[name].astype('string').eq(value).fillna(False)]
    time = timestamps(raw[args.time], args.timezone, args.epoch_unit)
    invalid_times = int(time.isna().sum())
    frame = raw.loc[time.notna(), metrics].apply(pd.to_numeric, errors='coerce').replace([np.inf, -np.inf], np.nan)
    frame = frame.astype('float64')
    frame.index = pd.DatetimeIndex(time[time.notna()], name=args.time)
    frame = frame.sort_index(kind='stable')
    duplicates = int(frame.index.duplicated().sum())
    if duplicates:
        if args.duplicates == 'error':
            raise ValueError(f'有 {duplicates} 条重复时点。请先按对象筛选，或明确使用 --duplicates mean 或 last。')
        if args.duplicates == 'mean':
            frame = frame.groupby(level=0).mean()
        else:
            frame = frame[~frame.index.duplicated(keep='last')]
    if len(frame) == 0:
        raise ValueError('筛选和解析后没有有效时间记录。')
    if not frame.notna().any().any():
        raise ValueError('所选指标没有有效数值。')
    return frame, {'input': args.input.as_posix(), 'timezone': args.timezone,
                   'source_rows': original_rows, 'matched_rows': len(raw), 'rows': len(frame),
                   'invalid_timestamps': invalid_times, 'duplicate_timestamps': duplicates,
                   'duplicate_policy': args.duplicates, 'missing_values': frame.isna().sum().to_dict(),
                   'start': frame.index[0].isoformat(), 'end': frame.index[-1].isoformat()}


def time_deltas(index):
    return (index[1:] - index[:-1]).total_seconds().to_numpy()


def sampling(index):
    delta = time_deltas(index)
    if not len(delta):
        return {'median_interval_seconds': None, 'regular': False, 'gaps': 0}
    nominal = float(np.median(delta))
    regular = bool(len(delta) >= 2 and np.all(delta == delta[0]))
    return {'median_interval_seconds': nominal, 'min_interval_seconds': float(delta.min()),
            'max_interval_seconds': float(delta.max()), 'regular': regular,
            'gaps': int(np.count_nonzero(delta > 1.5 * nominal))}


def write_csv(data, path, *, index=False):
    data.to_csv(path, index=index, encoding='utf-8-sig')


def save_figure(figure, axes, zone, path):
    from matplotlib import dates
    from matplotlib import pyplot as plt

    for axis in axes:
        locator = dates.AutoDateLocator(tz=zone)
        axis.xaxis.set_major_locator(locator)
        axis.xaxis.set_major_formatter(dates.ConciseDateFormatter(locator, tz=zone))
        axis.grid(alpha=0.2)
    figure.savefig(path, dpi=150, bbox_inches='tight')
    plt.close(figure)


def plot_rows(count):
    import matplotlib

    matplotlib.use('Agg')
    from matplotlib import pyplot as plt

    return plt.subplots(count, 1, sharex=True, squeeze=False, layout='constrained',
                        figsize=(10, max(3.8, 2.6 * count)))


def write_report(path, report, artifacts):
    files = [file.as_posix() for file in (*artifacts, path)]
    path.write_text(json.dumps({**report, 'files': files}, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                    encoding='utf-8')
    return {'files': files}


def run_cli(parser, work):
    try:
        result = work(parser.parse_args())
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))

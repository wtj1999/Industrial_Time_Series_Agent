"""Read configured factory time series with bounded, read-only SQL."""

import argparse
import ast
import csv
import json
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


SOURCES = {
    'jinzhai-phase2': '金寨二期工厂',
    'jinzhai-phase3': '金寨三期工厂',
    'wuhu-phase1': '芜湖一期工厂',
    'xinzhan-phase2': '新站二期工厂',
}
FIELDS = {'host', 'port', 'user', 'password', 'database'}
NUMERIC = set('tinyint smallint mediumint int integer bigint largeint float double real decimal numeric'.split())
TEMPORAL = {'date', 'datetime', 'timestamp', 'datetimev2', 'datev2'}
EXCLUDED_TABLE = re.compile(
    r'_(bak|backup|test|tmp|temp|old|copy|clone|draft|scratch|demo|sample|example|spare|deprecated|obsolete|'
    r'disabled|archive|archived|trace|debug|check|chk|verify|verification|fix|fixed)([_-]?\d+)?$',
    re.IGNORECASE,
)


def python_sources(content):
    for node in ast.parse(content).body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(target, ast.Name) and target.id == 'ONLINE_SOURCES' for target in targets):
            if not isinstance(node.value, ast.Dict):
                break
            return {
                ast.literal_eval(key): {field.arg: ast.literal_eval(field.value) for field in value.keywords if field.arg in FIELDS}
                for key, value in zip(node.value.keys, node.value.values, strict=True)
            }
    raise ValueError('配置中缺少 ONLINE_SOURCES')


def connection(source, path):
    configured = path or os.getenv('TIME_SERIES_CONNECTIONS')
    if not configured:
        paths = (
            Path(__file__).resolve().parent.parent / 'references' / 'CONNECTIONS.md',
            Path('/workspace/.config/time-series-connections.md'),
            Path('agent_app/config/online_sources.py'),
        )
        configured = next((candidate for candidate in paths if candidate.is_file()), None)
    if not configured:
        raise ValueError('当前执行环境未找到数据源配置，请核对技能包里的 CONNECTIONS.md。')
    path = Path(configured)
    try:
        content = path.read_text(encoding='utf-8-sig')
        if path.suffix.lower() == '.py':
            profiles = python_sources(content)
        else:
            if path.suffix.lower() == '.md':
                match = re.search(r'^```json\s*\n(.*?)^```\s*$', content, re.MULTILINE | re.DOTALL)
                if not match:
                    raise ValueError('未找到 JSON 代码块')
                content = match.group(1)
            profiles = json.loads(content)
        profile = profiles.get(source)
        if not isinstance(profile, dict):
            raise ValueError('来源不存在')
        profile = {'port': 19030, 'database': 'dwd', **profile}
        if not all(isinstance(profile.get(key), str) and profile[key] for key in ('host', 'user', 'database')):
            raise ValueError('连接字段不全')
        if not isinstance(profile.get('password'), str) or type(profile['port']) is not int or not 1 <= profile['port'] <= 65535:
            raise ValueError('连接字段无效')
    except (OSError, AttributeError, SyntaxError, TypeError, ValueError) as exc:
        raise ValueError(f'无法读取 {source} 的数据源配置，请核对文件和字段。') from exc
    return {key: profile[key] for key in FIELDS}


def quote(name):
    return '`' + name.replace('`', '``') + '`'


def tables(cursor, database):
    cursor.execute(
        "SELECT table_name, table_comment FROM information_schema.tables "
        "WHERE table_schema=%s AND table_type='BASE TABLE' ORDER BY table_name", (database,),
    )
    available = cursor.fetchall()
    cursor.execute(
        "SELECT table_name FROM information_schema.columns WHERE table_schema=%s AND column_name='insert_time'",
        (database,),
    )
    temporal = {row[0] for row in cursor.fetchall()}
    return [{'table': name, 'comment': comment or ''} for name, comment in available
            if name in temporal and not EXCLUDED_TABLE.search(name)]


def schema(cursor, database, table):
    cursor.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s AND table_type='BASE TABLE'",
        (database, table),
    )
    if EXCLUDED_TABLE.search(table) or cursor.fetchone() is None:
        raise ValueError('在线数据源中没有此正式数据表。')
    cursor.execute(
        "SELECT column_name, data_type, column_comment FROM information_schema.columns "
        "WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position", (database, table),
    )
    columns = {name: {'name': name, 'type': kind.lower(), 'comment': comment or ''}
               for name, kind, comment in cursor.fetchall()}
    if 'insert_time' not in columns:
        raise ValueError('这个表缺少在线数据源要求的 insert_time 字段。')
    return columns


def filters(expressions, columns):
    clauses = []
    values = []
    for expression in expressions:
        key, separator, value = expression.partition('=')
        if not separator or key not in columns or not value:
            raise ValueError('筛选使用真实字段名=实际值。')
        clauses.append(f'{quote(key)} = %s')
        values.append(value)
    return clauses, values


def export(connection, streaming_cursor, source, args, columns):
    if args.time_column not in columns or columns[args.time_column]['type'] not in TEMPORAL:
        raise ValueError('请选择数据表中的时间字段。')
    if any(name not in columns or columns[name]['type'] not in NUMERIC for name in args.value):
        raise ValueError('指标列须是通过 schema 核对的数值字段。')
    if any(name not in columns for name in args.include):
        raise ValueError('附加字段须出现在 schema 中。')
    start, end = datetime.fromisoformat(args.start), datetime.fromisoformat(args.end)
    if start.tzinfo is not None or end.tzinfo is not None or start >= end:
        raise ValueError('请提供工厂本地时间范围，结束时间须晚于开始时间。')
    if args.limit < 1:
        raise ValueError('记录数必须大于 0。')
    select = list(dict.fromkeys([args.time_column, *args.value, *args.include]))
    clauses, values = filters(args.filter, columns)
    time = quote(args.time_column)
    where = ' AND '.join([f'{time} >= %s', f'{time} < %s', *clauses])
    order = 'DESC' if args.latest else 'ASC'
    table = f'{quote(source["database"])}.{quote(args.table)}'
    sql = f'SELECT {", ".join(map(quote, select))} FROM {table} WHERE {where} ORDER BY {time} {order} LIMIT %s'

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    count = 0
    truncated = False
    try:
        with connection.cursor(streaming_cursor) as cursor:
            cursor.execute(sql, (start, end, *values, args.limit + 1))
            with NamedTemporaryFile(mode='w', dir=args.output.parent, encoding='utf-8-sig', newline='', delete=False) as file:
                temporary = Path(file.name)
                writer = csv.writer(file)
                writer.writerow(select)
                for row in cursor:
                    if count == args.limit:
                        truncated = True
                        break
                    writer.writerow(row)
                    count += 1
        temporary.replace(args.output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    return {'file': args.output.resolve().as_posix(), 'table': args.table, 'columns': select,
            'time_column': args.time_column, 'start': args.start, 'end_exclusive': args.end,
            'filters': args.filter, 'rows': count, 'truncated': truncated, 'order': order}


def query(args):
    if args.command == 'sources':
        return {'sources': [{'id': key, 'name': name, 'database': 'dwd', 'port': 19030} for key, name in SOURCES.items()]}
    source = connection(args.source, args.connections)
    try:
        import pymysql
    except ImportError as exc:
        raise ValueError('沙箱缺少 PyMySQL，请通过 install_python_packages 安装。') from exc
    try:
        with pymysql.connect(**source, charset='utf8mb4', autocommit=True, connect_timeout=5,
                             read_timeout=35, write_timeout=5) as db:
            with db.cursor() as cursor:
                if args.command == 'tables':
                    return {'source': args.source, 'tables': tables(cursor, source['database'])}
                columns = schema(cursor, source['database'], args.table)
            if args.command == 'schema':
                return {'source': args.source, 'table': args.table, 'columns': list(columns.values())}
            return {'source': args.source, **export(db, pymysql.cursors.SSCursor, source, args, columns)}
    except pymysql.MySQLError as exc:
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
        message = {
            1044: '数据库账号缺少库访问权限', 1045: '数据库认证失败', 1142: '数据库账号缺少查询权限',
            2003: '沙箱无法连通该数据源', 2006: '数据库连接已关闭', 2013: '等待数据库查询结果时连接中断',
        }.get(code, '数据源查询失败')
        raise ValueError(f'{args.source} {message}' + (f'（错误码 {code}）' if code else '')) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--connections', type=Path, help='可选的数据源配置路径，默认读取技能配套的 CONNECTIONS.md')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('sources')
    listing = commands.add_parser('tables')
    metadata = commands.add_parser('schema')
    fetch = commands.add_parser('fetch')
    for command in (listing, metadata, fetch):
        command.add_argument('--source', required=True, choices=SOURCES)
    for command in (metadata, fetch):
        command.add_argument('--table', required=True)
    fetch.add_argument('--time-column', default='insert_time')
    fetch.add_argument('--start', required=True)
    fetch.add_argument('--end', required=True)
    fetch.add_argument('--value', required=True, action='append')
    fetch.add_argument('--include', action='append', default=[])
    fetch.add_argument('--filter', action='append', default=[])
    fetch.add_argument('--limit', type=int, default=5000)
    fetch.add_argument('--latest', action='store_true')
    fetch.add_argument('--output', required=True, type=Path)
    try:
        result = query(parser.parse_args())
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()

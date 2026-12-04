"""Query and summarize NG through the workspace session and the existing BI API."""

import argparse
import json
import math
from collections import defaultdict

from script_http_client import SkillHttp

FACTORIES = {
    'jinzhai-phase-2': '金寨二期',
    'jinzhai-phase-3': '金寨三期',
    'wuhu-phase-1': '芜湖一期',
}
FILTERS = (
    'tenant_id', 'technics_line_name', 'shift', 'produce_order_code', 'technics_process_name', 'device_name',
)


def preparation(factory: str, result: dict) -> dict:
    if result.get('status') != 'need_confirm':
        raise ValueError('NG 服务未返回可确认的查询，请检查工厂和日期。')
    confirm = result['confirm']
    fields = [{
        'field': field['cls'], 'label': field.get('label') or field.get('name') or field['cls'],
        'values': field.get('values', [])[:12], 'selected_values': field.get('selected_values', []),
        'has_more': field.get('has_more', False) or len(field.get('values', [])) > 12,
    } for field in confirm.get('need_confirm', [])]
    return {
        'status': 'need_confirm', 'factory': FACTORIES[factory], 'confirmation_id': confirm['confirmation_id'],
        'locked_conditions': confirm['locked_conditions'], 'group_by': confirm.get('group_by', []),
        'fields': fields, 'filter_matches': confirm.get('filter_matches', []),
    }


def summarize(factory: str, filters: dict, result: dict) -> dict:
    if result.get('status') != 'success':
        raise ValueError('NG 查询未返回成功状态。')
    chart = result['chart']
    rows = chart['rows']
    total = math.fsum(row['ng_count'] for row in rows)
    types: dict[str, dict] = {}
    groups: dict[str, dict] = {item['field']: defaultdict(list) for item in chart.get('group_by', [])}
    for row in rows:
        code = row['ng_type']
        counts = types.setdefault(code, {'name': row['ng_name'], 'counts': []})['counts']
        counts.append(row['ng_count'])
        for field, by_value in groups.items():
            by_value[row.get('dimensions', {}).get(field)].append(row['ng_count'])

    def stats(counts: list) -> dict:
        count = math.fsum(counts)
        return {'ng_count': count, 'share_of_ng_percent': round(count / total * 100, 2) if total > 0 else None}

    ranked = sorted(
        ({'ng_type': code, 'ng_name': item['name'], **stats(item['counts'])} for code, item in types.items()),
        key=lambda row: (-row['ng_count'], row['ng_type']),
    )
    breakdown = []
    for item in chart.get('group_by', []):
        values = [{'value': value, **stats(counts)} for value, counts in groups[item['field']].items()]
        if item['field'] == 'shift_date':
            values.sort(key=lambda row: str(row['value']))
        else:
            values.sort(key=lambda row: (-row['ng_count'], str(row['value'])))
        shown = values if item['field'] == 'shift_date' else values[:20]
        breakdown.append({**item, 'values': shown, 'omitted_count': len(values) - len(shown)})
    return {
        'status': 'success', 'factory': FACTORIES[factory], 'period': chart['period'], 'filters': filters,
        'source': result['table'], 'qualification_ratio_type': 0, 'aggregate_row_count': len(rows),
        'total_ng_count': total, 'ng_type_count': len(ranked), 'top_ng_types': ranked[:20],
        'omitted_ng_type_count': max(0, len(ranked) - 20),
        'top3_share_of_ng_percent': round(math.fsum(row['ng_count'] for row in ranked[:3]) / total * 100, 2) if total > 0 else None,
        'breakdown': breakdown,
    }


def render_result(receipt: dict) -> dict:
    if receipt['state'] == 'running':
        return {'status': 'running', 'request_id': receipt['request_id']}
    result = receipt['response']
    request = receipt['request']
    if receipt['operation'] == 'options':
        return result
    if 'resume' in request:
        return summarize(request['factory_id'], request['resume'], result)
    return preparation(request['factory_id'], result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--factory', choices=FACTORIES)
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare')
    prepare.add_argument('--query', required=True, help='写明实际日期范围、口径和分组的 NG 问题')
    report = commands.add_parser('report')
    report.add_argument('--confirmation-id', required=True)
    report.add_argument('--filters-json', default='{}')
    options = commands.add_parser('options')
    options.add_argument('--confirmation-id', required=True)
    options.add_argument('--field', choices=FILTERS, required=True)
    options.add_argument('--search', default='')
    options.add_argument('--offset', type=int, default=0)
    poll = commands.add_parser('poll')
    poll.add_argument('--request-id', required=True)
    args = parser.parse_args()
    if args.command != 'poll' and not args.factory:
        parser.error('请指定 --factory。')

    try:
        http = SkillHttp('ng-basic-analysis')
        args_body = {'factory_id': args.factory, 'thread_id': f'workspace-ng-{http.run_id}'}
        if args.command == 'prepare':
            receipt = http.submit('query', args_body | {'query': args.query})
        elif args.command == 'options':
            receipt = http.submit('options', args_body | {
                'confirmation_id': args.confirmation_id, 'field': args.field, 'search': args.search, 'offset': args.offset,
            })
        elif args.command == 'report':
            filters = json.loads(args.filters_json)
            if not isinstance(filters, dict) or any(key not in FILTERS for key in filters):
                raise ValueError('请使用实际的 NG 筛选字段和值列表。')
            receipt = http.submit('query', args_body | {
                'confirmation_id': args.confirmation_id, 'resume': filters,
            })
        else:
            receipt = http.poll(args.request_id)
        output = render_result(receipt)
    except (KeyError, TypeError, ValueError) as exc:
        print(json.dumps({'status': 'error', 'message': str(exc) if isinstance(exc, ValueError)
                          else 'NG 服务返回的数据不完整。'}, ensure_ascii=False))
        return 1
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

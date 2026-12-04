"""Run the existing production BI query and confirmation flow from a sandbox."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from script_http_client import SkillHttp

DOMAINS = ('manufacturing', 'quality', 'cost', 'equipment')
FACTORIES = {'jinzhai-phase-2': '11200001', 'jinzhai-phase-3': '11300001', 'wuhu-phase-1': '14100001'}
RESULTS = Path('/tmp/deepagents/production-bi')


def confirmation_fields(confirm: dict) -> list[dict]:
    fields = confirm.get('need_confirm', confirm.get('filter_conditions', []))
    if not isinstance(fields, list):
        raise ValueError('生产 BI 服务未返回有效的筛选字段。')
    return fields


def confirmation_selection(confirm: dict, filters: dict) -> dict:
    allowed = {}
    for field in confirmation_fields(confirm):
        if not isinstance(field.get('cls'), str) or not isinstance(field.get('values'), list):
            raise ValueError('生产 BI 服务未返回有效的筛选字段。')
        allowed[field['cls']] = {value for value in field['values'] if isinstance(value, str)}
    for field, values in filters.items():
        if field not in allowed or not isinstance(values, list):
            raise ValueError('筛选字段和值应来自本次查询返回的候选。')
        if any(not isinstance(value, str) or value not in allowed[field] for value in values):
            raise ValueError('筛选字段和值应来自本次查询返回的候选。')
    # Include empty lists so the upstream workflow can distinguish clearing a filter from no confirmation.
    return {field: list(dict.fromkeys(filters.get(field, []))) for field in allowed}


def prepare_query(http: SkillHttp, domain: str, factory: str, query: str) -> dict:
    request_id = uuid4().hex
    return http.submit('query', {
        'domain': domain, 'tenant_id': FACTORIES[factory], 'query': query,
        'thread_id': f'workspace-bi-{http.run_id}-{request_id}',
    }, request_id=request_id)


def confirm_query(http: SkillHttp, query_id: str, filters: dict) -> dict:
    receipt = http.poll(query_id)
    if receipt['state'] != 'finished' or receipt['response']['status'] != 'need_confirm':
        return receipt
    previous = receipt['request']
    selection = confirmation_selection(receipt['response']['confirm'], filters)
    confirmation = {
        'domain': previous['domain'], 'tenant_id': previous['tenant_id'], 'thread_id': previous['thread_id'],
        'query': '', 'analysis_query': previous.get('analysis_query') or previous['query'], 'resume': selection,
    }
    # Retrying the same confirmation reuses the original HTTP request within this run.
    key = json.dumps([query_id, confirmation], sort_keys=True, ensure_ascii=False).encode('utf-8')
    return http.submit('query', confirmation, request_id=sha256(key).hexdigest()[:32])


def save_details(query_id: str, details: dict) -> str | None:
    try:
        RESULTS.mkdir(parents=True, exist_ok=True)
        file = RESULTS / f'{query_id}.json'
        file.write_text(json.dumps(details, ensure_ascii=False), encoding='utf-8')
    except OSError:
        return None
    return file.as_posix()


def preview(receipt: dict) -> dict:
    query_id = receipt.get('request_id')
    if not isinstance(query_id, str) or not re.fullmatch(r'[0-9a-f]{32}', query_id):
        raise ValueError('生产 BI 服务返回的查询编号无效。')
    request = receipt['request']
    context = {'query_id': query_id, 'domain': request['domain'], 'tenant_id': request['tenant_id']}
    if receipt['state'] == 'running':
        return {'status': 'running', **context}
    payload = receipt['response']
    status = payload.get('status')
    context['status'] = status
    if status == 'need_confirm':
        confirm = payload['confirm']
        fields = []
        for field in confirmation_fields(confirm):
            values = field['values']
            fields.append({
                'field': field['cls'], 'label': field.get('cls_name') or field['cls'], 'values': values[:16],
                'value_count': len(values), 'default_checked': field.get('default_checked', []),
                'selected_values': field.get('selected_values', []),
            })
        return {
            **context, 'table': confirm.get('selected_table'), 'rewritten_query': confirm.get('rewritten_query'),
            'locked_conditions': confirm.get('locked_conditions', []), 'fields': fields,
            'filter_matches': confirm.get('filter_matches', []),
            'details_file': save_details(query_id, {**context, 'confirm': confirm}),
        }
    if status != 'success':
        message = payload.get('message') or payload.get('error')
        raise ValueError(message[:400] if isinstance(message, str) else f'生产 BI 查询未成功（{status}）。')
    rows = payload.get('data')
    if rows is None:
        rows = []
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError('生产 BI 服务返回的明细格式有误。')
    summary = {
        **context, 'table': payload.get('table'), 'rewritten_query': payload.get('rewritten_query'),
        'row_count': payload.get('row_count'), 'returned_row_count': len(rows), 'analysis': payload.get('analysis'),
    }
    columns = list(dict.fromkeys(field for row in rows for field in row))
    preview_columns = set(columns[:12])
    return {
        **summary, 'columns': columns[:24],
        'rows_preview': [{field: value[:160] if isinstance(value, str) else value
                          for field, value in row.items() if field in preview_columns} for row in rows[:8]],
        'details_file': save_details(query_id, {**summary, 'data': rows}),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare')
    prepare.add_argument('--domain', choices=DOMAINS, required=True)
    prepare.add_argument('--factory', choices=FACTORIES, required=True)
    prepare.add_argument('--query', required=True)
    confirm = commands.add_parser('confirm')
    confirm.add_argument('--query-id', required=True)
    confirm.add_argument('--filters-json', default='{}')
    poll = commands.add_parser('poll')
    poll.add_argument('--query-id', required=True)
    args = parser.parse_args()

    try:
        http = SkillHttp('production-bi-query')
        if args.command == 'prepare':
            if not args.query.strip():
                raise ValueError('请提供有具体指标和范围的生产 BI 查询。')
            receipt = prepare_query(http, args.domain, args.factory, args.query)
        elif args.command == 'confirm':
            filters = json.loads(args.filters_json)
            if not isinstance(filters, dict):
                raise ValueError('筛选条件应为字段名到候选字符串列表的 JSON 对象。')
            receipt = confirm_query(http, args.query_id, filters)
        else:
            receipt = http.poll(args.query_id)
        output = preview(receipt)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else '生产 BI 服务返回的数据不完整。'
        print(json.dumps({'status': 'error', 'message': message}, ensure_ascii=False))
        return 1
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

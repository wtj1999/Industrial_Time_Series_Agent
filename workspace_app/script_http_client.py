"""Standard-library client injected into the sandbox for Skill HTTP operations."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class SkillHttp:
    def __init__(self, skill: str):
        endpoint = os.getenv('WORKSPACE_SKILL_HTTP_URL')
        self.run_id = os.getenv('WORKSPACE_SKILL_RUN_ID')
        token = os.getenv('WORKSPACE_SKILL_RUN_TOKEN')
        if not endpoint or not self.run_id or not token:
            raise ValueError('本次任务未获得技能连接，请从启用了技能的工作空间执行。')
        self.url = f"{endpoint.rstrip('/')}/{quote(skill, safe='')}"
        self.headers = {'X-Workspace-Skill-Run-Id': self.run_id, 'X-Workspace-Skill-Token': token}
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def submit(self, operation: str, body: dict, *, request_id: str | None = None) -> dict:
        request_id = request_id or uuid4().hex
        return self._send(f'{quote(operation, safe="")}/{quote(request_id, safe="")}', body)

    def poll(self, request_id: str) -> dict:
        return self._send(f'requests/{quote(request_id, safe="")}')

    def _send(self, path: str, body: dict | None = None) -> dict:
        request = Request(
            f'{self.url}/{path}',
            data=None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json', **self.headers},
        )
        try:
            with self.opener.open(request, timeout=52) as response:
                receipt = json.load(response)
        except HTTPError as exc:
            try:
                with exc:
                    detail = json.load(exc).get('detail')
            except (AttributeError, OSError, ValueError):
                detail = None
            raise ValueError(detail[:400] if isinstance(detail, str) else f'技能请求失败（HTTP {exc.code}）。') from exc
        except (URLError, TimeoutError, ValueError) as exc:
            raise ValueError('沙箱暂时无法访问技能连接，请稍后重试。') from exc
        if not isinstance(receipt, dict) or receipt.get('state') not in ('running', 'finished'):
            raise ValueError('技能连接返回了无法识别的请求记录。')
        if receipt['state'] == 'finished' and not 200 <= receipt['status_code'] < 300:
            response = receipt['response']
            detail = response.get('detail') or response.get('error') or response.get('message')
            raise ValueError(detail[:400] if isinstance(detail, str)
                             else f'上游服务返回错误（HTTP {receipt["status_code"]}）。')
        return receipt

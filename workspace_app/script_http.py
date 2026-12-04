"""Run-scoped HTTP JSON connections declared by trusted skill packages."""

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit

import httpx
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, field_validator

REPLY_WAIT_SECONDS = 42
CLIENT_PATH = '/tmp/deepagents/skill-runtime'
CLIENT_SOURCE = Path(__file__).with_name('script_http_client.py')
OperationName = Annotated[str, StringConstraints(pattern=r'^[a-z][a-z0-9_-]*$', max_length=64)]


class ScriptConnectionError(Exception):
    pass


class ScriptOperation(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    base_url: str
    base_url_env: Annotated[str, StringConstraints(pattern=r'^[A-Z_][A-Z0-9_]*$')] | None = None
    path: str
    method: Literal['GET', 'POST'] = 'POST'
    forward_user: bool = False
    timeout_seconds: int = Field(default=60, gt=0)

    @field_validator('path')
    @classmethod
    def validate_path(cls, path: str) -> str:
        decoded = unquote(path)
        if not path.startswith('/') or decoded.startswith('//') or any(c in decoded for c in ('\\', '?', '#')):
            raise ValueError('HTTP operation must declare a relative path')
        if '..' in decoded.split('/') or any(ord(c) < 32 for c in decoded):
            raise ValueError('HTTP operation path is invalid')
        return path


_operations = TypeAdapter(dict[OperationName, ScriptOperation])


def load_script_operations(packages: list[Path]) -> dict[tuple[str, str], ScriptOperation]:
    operations = {}
    for package in packages:
        manifest = package / 'http_operations.json'
        if not manifest.is_file():
            continue
        try:
            declared = _operations.validate_json(manifest.read_bytes())
        except (OSError, ValueError) as exc:
            raise ScriptConnectionError(f'技能包 {package.name} 的 HTTP 连接配置无效。') from exc
        operations.update({(package.name, name): operation for name, operation in declared.items()})
    return operations


async def forward_request(operation: ScriptOperation, authorization: str, payload: dict) -> tuple[int, dict]:
    override = os.getenv(operation.base_url_env) if operation.base_url_env else None
    base_url = (override or operation.base_url).strip().rstrip('/')
    try:
        address = urlsplit(base_url)
        if address.scheme not in ('http', 'https') or not address.hostname or address.username or address.password or address.query or address.fragment:
            raise ValueError
        headers = {'Authorization': authorization} if operation.forward_user else {}
        data = {'params': payload} if operation.method == 'GET' else {'json': payload}
        async with httpx.AsyncClient(timeout=httpx.Timeout(operation.timeout_seconds, connect=4),
                                     trust_env=False, follow_redirects=False) as client:
            response = await client.request(operation.method, base_url + operation.path, headers=headers, **data)
        body = {} if response.status_code == 204 else response.json()
    except httpx.TimeoutException as exc:
        raise HTTPException(504, '技能连接等待上游响应超时。') from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, '技能连接暂时不可用。') from exc
    if response.is_redirect or not isinstance(body, dict):
        raise HTTPException(502, '技能连接返回了无法识别的 JSON 对象。')
    return response.status_code, body


@dataclass(frozen=True)
class ScriptRequest:
    skill: str
    operation: str
    payload: dict
    task: asyncio.Task[tuple[int, dict]]


@dataclass
class ScriptHttpAccess:
    run_id: str
    authorization: str = field(repr=False)
    token: str = field(default_factory=lambda: token_urlsafe(32), repr=False)
    operations: dict[tuple[str, str], ScriptOperation] = field(default_factory=dict)
    requests: dict[str, ScriptRequest] = field(default_factory=dict, repr=False)

    def environment(self) -> dict[str, str]:
        return {
            'WORKSPACE_SKILL_HTTP_URL': os.getenv(
                'WORKSPACE_SKILL_HTTP_URL', 'http://host.docker.internal:8020/api/workspace/skill-http',
            ).rstrip('/'),
            'WORKSPACE_SKILL_RUN_ID': self.run_id,
            'WORKSPACE_SKILL_RUN_TOKEN': self.token,
            'PYTHONPATH': CLIENT_PATH,
        }

    def authorizes(self, token: str) -> bool:
        return token.isascii() and compare_digest(self.token, token)

    async def submit(self, skill: str, name: str, request_id: str, payload: dict) -> JSONResponse:
        operation = self.operations.get((skill, name))
        if operation is None:
            raise HTTPException(403, '本轮未授权该技能连接。')
        existing = self.requests.get(request_id)
        if existing is None:
            task = asyncio.create_task(forward_request(operation, self.authorization, payload))
            self.requests[request_id] = ScriptRequest(skill, name, payload, task)
        elif (existing.skill, existing.operation, existing.payload) != (skill, name, payload):
            raise HTTPException(409, '这个请求编号已用于另一条请求。')
        return await self.poll(skill, request_id)

    async def poll(self, skill: str, request_id: str) -> JSONResponse:
        request = self.requests.get(request_id)
        if request is None or request.skill != skill:
            raise HTTPException(404, '本轮未找到这个技能请求。')
        done, _ = await asyncio.wait((request.task,), timeout=REPLY_WAIT_SECONDS)
        receipt = {'request_id': request_id, 'operation': request.operation, 'request': request.payload}
        if not done:
            return JSONResponse({**receipt, 'state': 'running'}, status_code=202)
        if request.task.cancelled():
            raise HTTPException(409, '技能请求已取消。')
        status, body = request.task.result()
        return JSONResponse({**receipt, 'state': 'finished', 'status_code': status, 'response': body})

    async def close(self):
        tasks = [request.task for request in self.requests.values()]
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.requests.clear()
        self.operations.clear()

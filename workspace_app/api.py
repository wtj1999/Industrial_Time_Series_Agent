"""Authenticated HTTP API for the workspace application."""

import asyncio
import logging
import os
import sqlite3
from codecs import getincrementaldecoder
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

import httpx
from dotenv import dotenv_values, load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, Field, StringConstraints

from .catalog import (
    BUILTIN_SKILLS, EXPERT_TEMPLATES, MAX_SKILL_BYTES, SUBAGENT_LIBRARY, CollaborationSettings,
    ExpertDefinition, ExpertProfileDefinition, ExpertSkillFile, ExpertWorkspace, expert_template, parse_skill,
)
from .questions import QuestionReply
from .runner import WorkspaceRunner
from .sandbox_runtime import IMAGE_FORMATS, MAX_FILES, valid_path
from .script_http import OperationName, ScriptHttpAccess
from .skill_packages import MAX_SKILL_PACKAGE_BYTES, MAX_SKILL_UPLOAD_BYTES, PACKAGE_TOO_LARGE, read_skill_package
from .storage import STORAGE_UNAVAILABLE, WorkspaceError, WorkspaceStore
from .tool_settings import DisabledTools

APP_DIR = Path(__file__).resolve().parent
PREFIX = '/api/workspace/spaces'
EXPERT_PREFIX = '/api/workspace/experts'
PREVIEW_BYTES = 32 * 1024
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv(APP_DIR / '.env')
    platform_model = dotenv_values(APP_DIR.parent / 'agent_app' / '.env')
    for key in ('MODEL_NAME', 'BASE_URL', 'API_KEY'):
        if value := platform_model.get(key):
            os.environ.setdefault(key, value)
    store = app.state.store = WorkspaceStore(Path(os.getenv('WORKSPACE_DB', str(APP_DIR / '.data' / 'workspace.sqlite3'))))
    await asyncio.to_thread(store.initialize)
    base_url = os.getenv('AUTH_SERVICE_URL', 'http://127.0.0.1:8000').rstrip('/')
    app.state.auth_url = base_url if base_url.endswith('/api/auth/me') else base_url + '/api/auth/me'
    try:
        checkpoint_path = store.path.with_suffix('.checkpoints.sqlite3')
        async with AsyncSqliteSaver.from_conn_string(str(checkpoint_path)) as checkpointer:
            await checkpointer.setup()
            runner = app.state.runner = WorkspaceRunner(store, checkpointer=checkpointer)
            async with httpx.AsyncClient(timeout=5, trust_env=False) as account:
                app.state.account = account
                try:
                    yield
                finally:
                    await runner.close()
    finally:
        await asyncio.to_thread(store.close)


app = FastAPI(title='工业工作空间智能体', lifespan=lifespan)


@app.exception_handler(WorkspaceError)
async def workspace_error(_request: Request, exc: WorkspaceError):
    return JSONResponse({'detail': str(exc)}, status_code=exc.status)


@app.exception_handler(sqlite3.OperationalError)
async def storage_error(_request: Request, exc: sqlite3.OperationalError):
    logger.warning('Workspace database request failed (%s)', getattr(exc, 'sqlite_errorname', type(exc).__name__))
    return JSONResponse({'detail': STORAGE_UNAVAILABLE}, status_code=503)


async def require_owner(request: Request, authorization: Annotated[str, Header()] = '') -> str:
    scheme, _, token = authorization.partition(' ')
    if scheme.lower() != 'bearer' or not token.strip() or len(authorization) > 263:
        raise HTTPException(401, '会话已失效，请重新登录')
    try:
        response = await request.app.state.account.get(
            request.app.state.auth_url, headers={'Authorization': authorization},
        )
        if response.status_code == 401:
            raise HTTPException(401, '会话已失效，请重新登录')
        response.raise_for_status()
        identity = response.json()
        if isinstance(identity, dict) and identity.get('success') is True:
            user_id = identity.get('user_id')
            if isinstance(user_id, str) and 0 < len(user_id) <= 96:
                username = identity.get('username')
                request.state.workspace_username = username.strip()[:80] if isinstance(username, str) else ''
                return user_id
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(503, '账户验证服务暂时不可用')


Owner = Annotated[str, Depends(require_owner)]
FilePath = Annotated[str, Query(min_length=1, max_length=512)]


class RunRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=6000)] = ''
    attachments: list[Annotated[str, StringConstraints(min_length=1, max_length=512)]] = Field(
        default_factory=list, max_length=MAX_FILES,
    )


class SkillRequest(BaseModel):
    content: Annotated[str, StringConstraints(min_length=1, max_length=MAX_SKILL_BYTES)]
    enable: bool = False


class ExpertInstallRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    executes: bool | None = None
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)] | None = None
    workspace: ExpertWorkspace | None = None


class ExpertSettingsPatch(BaseModel):
    workspace: ExpertWorkspace | None = None
    tools_disabled: DisabledTools | None = None


def checked_path(path: str) -> str:
    try:
        return valid_path(path)
    except ValueError as exc:
        raise HTTPException(400, '文件路径无效') from exc


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.get(EXPERT_PREFIX)
def expert_profiles(request: Request, owner: Owner):
    return request.app.state.store.list_profiles(owner)


@app.post(EXPERT_PREFIX, status_code=201)
def create_expert_profile(body: ExpertProfileDefinition, request: Request, owner: Owner):
    return request.app.state.store.save_profile(owner, body)


@app.get(EXPERT_PREFIX + '/skills')
def expert_skill_library(_owner: Owner):
    return [skill.summary() for skill in BUILTIN_SKILLS.values()]


@app.get(EXPERT_PREFIX + '/skills/{skill_id}')
def expert_skill_file(skill_id: str, _owner: Owner):
    skill = BUILTIN_SKILLS.get(skill_id)
    if skill is None:
        raise WorkspaceError(404, '技能不存在')
    return ExpertSkillFile.from_skill(skill).model_dump()


@app.get(EXPERT_PREFIX + '/imported-skills')
def imported_expert_skills(request: Request, owner: Owner):
    return request.app.state.store.list_imported_skills(owner)


@app.get(EXPERT_PREFIX + '/imported-skills/{space_id}/{skill_id}')
def imported_expert_skill(space_id: str, skill_id: str, request: Request, owner: Owner):
    skill = request.app.state.store.get_skill(owner, space_id, skill_id)
    if not skill.custom:
        raise WorkspaceError(404, '自定义技能不存在')
    return ExpertSkillFile.from_skill(skill).model_dump()


@app.get(EXPERT_PREFIX + '/subagents')
def expert_subagent_library(_owner: Owner):
    return [
        {'id': agent.id, 'title': agent.title, 'description': agent.manifest[1], 'category': category}
        for category, agent in SUBAGENT_LIBRARY.values()
    ]


@app.get(EXPERT_PREFIX + '/subagents/{agent_id}')
def expert_subagent_file(agent_id: str, _owner: Owner):
    entry = SUBAGENT_LIBRARY.get(agent_id)
    if entry is None:
        raise WorkspaceError(404, '子智能体不存在')
    return entry[1].model_dump()


@app.get(EXPERT_PREFIX + '/templates')
def expert_templates(_owner: Owner):
    return [expert_template(key) for key in EXPERT_TEMPLATES]


@app.get(EXPERT_PREFIX + '/templates/{template_id}')
def read_expert_template(template_id: str, _owner: Owner):
    if template_id not in EXPERT_TEMPLATES:
        raise WorkspaceError(404, '内置专家模板不存在')
    return expert_template(template_id, details=True)


@app.post(EXPERT_PREFIX + '/templates/{template_id}/install', status_code=201)
def install_expert_template(template_id: str, body: ExpertInstallRequest, request: Request, owner: Owner):
    return request.app.state.store.install_profile(owner, 'builtin', template_id, body.model_dump(exclude_none=True))


@app.get(EXPERT_PREFIX + '/market')
def expert_market(request: Request, _owner: Owner, q: Annotated[str, Query(max_length=200)] = '',
                  offset: Annotated[int, Query(ge=0)] = 0):
    return request.app.state.store.list_publications(q, offset)


@app.get(EXPERT_PREFIX + '/market/{template_id}')
def read_market_expert(template_id: str, request: Request, _owner: Owner):
    return request.app.state.store.read_publication(template_id)


@app.post(EXPERT_PREFIX + '/market/{template_id}/install', status_code=201)
def install_market_expert(template_id: str, body: ExpertInstallRequest, request: Request, owner: Owner):
    return request.app.state.store.install_profile(owner, 'market', template_id, body.model_dump(exclude_none=True))


@app.get(EXPERT_PREFIX + '/{expert_id}')
def read_expert_profile(expert_id: str, request: Request, owner: Owner):
    return request.app.state.store.read_profile(owner, expert_id)


@app.put(EXPERT_PREFIX + '/{expert_id}')
def update_expert_profile(expert_id: str, body: ExpertProfileDefinition, request: Request, owner: Owner):
    return request.app.state.store.save_profile(owner, body, expert_id)


@app.patch(EXPERT_PREFIX + '/{expert_id}')
def patch_expert_settings(expert_id: str, body: ExpertSettingsPatch, request: Request, owner: Owner):
    changes = body.model_dump(exclude_unset=True)
    changes = {field: value for field, value in changes.items() if value is not None}
    return request.app.state.store.update_profile(owner, expert_id, changes, merge_workspace=True)


@app.delete(EXPERT_PREFIX + '/{expert_id}', status_code=204)
def archive_expert_profile(expert_id: str, request: Request, owner: Owner):
    request.app.state.store.archive_profile(owner, expert_id)
    return Response(status_code=204)


@app.post(EXPERT_PREFIX + '/{expert_id}/chat')
def expert_chat(expert_id: str, request: Request, owner: Owner, fresh: bool = False):
    return request.app.state.store.open_expert_chat(owner, expert_id, fresh=fresh)


@app.put(EXPERT_PREFIX + '/{expert_id}/publication')
def publish_expert_profile(expert_id: str, request: Request, owner: Owner):
    publisher = request.state.workspace_username or '平台用户'
    return request.app.state.store.publish_profile(owner, expert_id, publisher)


@app.delete(EXPERT_PREFIX + '/{expert_id}/publication')
def unpublish_expert_profile(expert_id: str, request: Request, owner: Owner):
    return request.app.state.store.unpublish_profile(owner, expert_id)


@app.get(PREFIX)
def spaces(request: Request, owner: Owner):
    return request.app.state.store.list_spaces(owner)


@app.post(PREFIX, status_code=201)
def create_space(request: Request, owner: Owner):
    return request.app.state.store.create_space(owner)


@app.get(PREFIX + '/{space_id}')
def space(space_id: str, request: Request, owner: Owner):
    return request.app.state.store.get_space(owner, space_id)


@app.get(PREFIX + '/{space_id}/collaboration')
def collaboration(space_id: str, request: Request, owner: Owner):
    return request.app.state.store.get_collaboration(owner, space_id)


@app.put(PREFIX + '/{space_id}/collaboration')
def set_collaboration(space_id: str, body: CollaborationSettings, request: Request, owner: Owner):
    return request.app.state.store.save_collaboration(owner, space_id, body)


@app.post(PREFIX + '/{space_id}/experts', status_code=201)
def create_expert(space_id: str, body: ExpertDefinition, request: Request, owner: Owner):
    return request.app.state.store.save_expert(owner, space_id, body)


@app.put(PREFIX + '/{space_id}/experts/{expert_id}')
def update_expert(space_id: str, expert_id: str, body: ExpertDefinition, request: Request, owner: Owner):
    return request.app.state.store.save_expert(owner, space_id, body, expert_id)


@app.delete(PREFIX + '/{space_id}/experts/{expert_id}', status_code=204)
def delete_expert(space_id: str, expert_id: str, request: Request, owner: Owner):
    request.app.state.store.remove_expert(owner, space_id, expert_id)
    return Response(status_code=204)


@app.post(PREFIX + '/{space_id}/skills', status_code=201)
def import_skill(space_id: str, body: SkillRequest, request: Request, owner: Owner):
    try:
        skill = parse_skill(body.content, custom=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return request.app.state.store.add_skill(owner, space_id, skill, enable=body.enable)


@app.post(PREFIX + '/{space_id}/skills/package', status_code=201)
async def import_skill_package(space_id: str, request: Request, owner: Owner, enable: bool = False):
    content_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if content_type not in ('application/zip', 'application/json'):
        raise HTTPException(415, '请选择技能文件夹或 ZIP 文件')
    zipped = content_type == 'application/zip'
    limit = MAX_SKILL_PACKAGE_BYTES if zipped else MAX_SKILL_UPLOAD_BYTES
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, PACKAGE_TOO_LARGE)
        data.extend(chunk)
    try:
        content, files = await asyncio.to_thread(read_skill_package, bytes(data), zipped=zipped)
        skill = replace(parse_skill(content, custom=True), files=files)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return await asyncio.to_thread(request.app.state.store.add_skill, owner, space_id, skill, enable=enable)


@app.get(PREFIX + '/{space_id}/skills/{skill_id}')
def skill_detail(space_id: str, skill_id: str, request: Request, owner: Owner):
    return request.app.state.store.get_skill(owner, space_id, skill_id).detail()


@app.get(PREFIX + '/{space_id}/skills/{skill_id}/package')
def download_skill_package(space_id: str, skill_id: str, request: Request, owner: Owner):
    skill = request.app.state.store.get_skill(owner, space_id, skill_id)
    if not skill.has_package:
        raise HTTPException(404, '这个技能没有可下载的技能包')
    return Response(skill.original_archive(), media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="{skill.id}.zip"',
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'no-store',
    })


@app.delete(PREFIX + '/{space_id}/skills/{skill_id}', status_code=204)
def delete_skill(space_id: str, skill_id: str, request: Request, owner: Owner):
    request.app.state.store.remove_skill(owner, space_id, skill_id)
    return Response(status_code=204)


@app.post(PREFIX + '/{space_id}/runs', status_code=202)
async def create_run(space_id: str, body: RunRequest, request: Request, owner: Owner):
    attachments = tuple(dict.fromkeys(checked_path(path) for path in body.attachments))
    if any(Path(path).suffix.lower() not in IMAGE_FORMATS for path in attachments):
        raise HTTPException(422, '对话附件支持 PNG、JPEG、WebP 和 GIF')
    if not (body.query or attachments):
        raise HTTPException(422, '请填写任务或添加图片')
    query = body.query or '请查看附带的图片。'
    return await request.app.state.runner.start(
        owner, space_id, query, request.headers.get('authorization', ''), attachments=attachments,
    )


async def require_skill_script(
    request: Request,
    x_workspace_skill_run_id: Annotated[str, Header(max_length=32)] = '',
    x_workspace_skill_token: Annotated[str, Header(max_length=80)] = '',
) -> ScriptHttpAccess:
    return request.app.state.runner.script_http_access(x_workspace_skill_run_id, x_workspace_skill_token)


SkillScript = Annotated[ScriptHttpAccess, Depends(require_skill_script)]
ScriptRequestId = Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{32}$')]


@app.post('/api/workspace/skill-http/{skill_id}/{operation}/{request_id}')
async def submit_skill_request(
    skill_id: OperationName, operation: OperationName, request_id: ScriptRequestId, body: dict, access: SkillScript,
):
    return await access.submit(skill_id, operation, request_id, body)


@app.get('/api/workspace/skill-http/{skill_id}/requests/{request_id}')
async def poll_skill_request(skill_id: OperationName, request_id: ScriptRequestId, access: SkillScript):
    return await access.poll(skill_id, request_id)


@app.get(PREFIX + '/{space_id}/runs/{run_id}')
def run_status(space_id: str, run_id: str, request: Request, owner: Owner):
    return request.app.state.store.get_run(owner, space_id, run_id)


@app.post(PREFIX + '/{space_id}/runs/{run_id}/stop', status_code=202)
async def stop_run(space_id: str, run_id: str, request: Request, owner: Owner):
    run = await asyncio.to_thread(request.app.state.store.get_run, owner, space_id, run_id)
    if run['status'] == 'running':
        request.app.state.runner.stop(run_id)
    return run


@app.post(PREFIX + '/{space_id}/runs/{run_id}/answer', status_code=202)
async def answer_question(space_id: str, run_id: str, body: QuestionReply, request: Request, owner: Owner):
    await asyncio.to_thread(request.app.state.store.get_run, owner, space_id, run_id)
    request.app.state.runner.answer(run_id, body)
    return {'accepted': True}


@app.put(PREFIX + '/{space_id}/files', status_code=201)
async def upload(space_id: str, filename: FilePath, request: Request, owner: Owner, attachment: bool = False):
    if '/' in filename:
        raise HTTPException(400, '请提供文件名')
    filename = checked_path(filename)
    if attachment and Path(filename).suffix.lower() not in IMAGE_FORMATS:
        raise HTTPException(422, '对话附件支持 PNG、JPEG、WebP 和 GIF')
    path = f'inputs/attachment-{uuid4().hex}/{filename}' if attachment else 'inputs/' + filename
    store = request.app.state.store
    await asyncio.to_thread(store.require_space, owner, space_id)
    data = await request.body()
    return await asyncio.to_thread(store.add_input, owner, space_id, path, data)


@app.get(PREFIX + '/{space_id}/files/preview')
def preview(space_id: str, path: FilePath, request: Request, owner: Owner):
    data = request.app.state.store.read_file(owner, space_id, checked_path(path), limit=PREVIEW_BYTES + 1)
    try:
        if b'\0' in data:
            return {'text': None, 'truncated': False}
        truncated = len(data) > PREVIEW_BYTES
        # A byte boundary can bisect the last UTF-8 character.
        text = getincrementaldecoder('utf-8-sig')().decode(data[:PREVIEW_BYTES], final=not truncated)
        return {'text': text, 'truncated': truncated}
    except UnicodeDecodeError:
        return {'text': None, 'truncated': False}


@app.get(PREFIX + '/{space_id}/files/download')
def download(space_id: str, path: FilePath, request: Request, owner: Owner):
    data = request.app.state.store.read_file(owner, space_id, checked_path(path))
    name = quote(path.rsplit('/', 1)[-1], safe='')
    return Response(data, media_type='application/octet-stream', headers={
        'Content-Disposition': f"attachment; filename*=UTF-8''{name}",
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'no-store',
    })

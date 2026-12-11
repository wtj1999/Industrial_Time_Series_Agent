"""Authenticated HTTP API for the workspace application."""

import asyncio
import logging
import os
import sqlite3
from codecs import getincrementaldecoder
from contextlib import asynccontextmanager, suppress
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

from agent_app.admin.workspace import workspace_router

from .automation_schedule import AutomationCreate, AutomationPatch
from .automations import AutomationDispatcher
from .catalog import (
    BUILTIN_SKILLS, EXPERT_TEMPLATES, SUBAGENT_LIBRARY, ChatResourceRef, CollaborationSettings,
    ExpertDefinition, ExpertProfileDefinition, ExpertSkillFile, ExpertWorkspace, Skill, expert_template, parse_skill,
)
from .knowledge.api import knowledge_router
from .knowledge.models import load_builtin_knowledge
from .knowledge.service import KnowledgeService
from .knowledge.store import KnowledgeStore
from .knowledge.vectors import KnowledgeVectors
from .questions import QuestionReply
from .runner import WorkspaceRunner
from .sandbox_runtime import IMAGE_FORMATS, MAX_FILES, valid_path
from .script_http import OperationName, ScriptHttpAccess
from .skill_packages import (
    MAX_SKILL_PACKAGE_BYTES, MAX_SKILL_UPLOAD_BYTES, PACKAGE_TOO_LARGE, read_skill_package, skill_file_text,
)
from .storage import STORAGE_UNAVAILABLE, WorkspaceError, WorkspaceStore
from .tool_settings import DisabledTools

APP_DIR = Path(__file__).resolve().parent
PREFIX = '/api/workspace/spaces'
EXPERT_PREFIX = '/api/workspace/experts'
SKILL_PREFIX = '/api/workspace/skills'
AUTOMATION_PREFIX = '/api/workspace/automations'
PREVIEW_BYTES = 32 * 1024
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv(APP_DIR / '.env')
    platform_model = dotenv_values(APP_DIR.parent / 'agent_app' / '.env')
    for key in ('MODEL_NAME', 'BASE_URL', 'API_KEY'):
        if value := platform_model.get(key):
            os.environ.setdefault(key, value)
    store = app.state.store = WorkspaceStore(
        Path(os.getenv('WORKSPACE_DB', str(APP_DIR / '.data' / 'workspace.sqlite3'))),
        builtin_knowledge=load_builtin_knowledge(),
    )
    await asyncio.to_thread(store.initialize)
    base_url = os.getenv('AUTH_SERVICE_URL', 'http://127.0.0.1:8000').rstrip('/')
    app.state.auth_url = base_url if base_url.endswith('/api/auth/me') else base_url + '/api/auth/me'
    try:
        checkpoint_path = store.path.with_suffix('.checkpoints.sqlite3')
        async with AsyncSqliteSaver.from_conn_string(str(checkpoint_path)) as checkpointer:
            await checkpointer.setup()
            async with (
                httpx.AsyncClient(timeout=5, trust_env=False) as account,
                httpx.AsyncClient(timeout=40, trust_env=False) as vector_client,
            ):
                app.state.account = account
                knowledge = app.state.knowledge = KnowledgeService(KnowledgeStore(store), KnowledgeVectors(vector_client))
                runner = app.state.runner = WorkspaceRunner(store, checkpointer=checkpointer, knowledge=knowledge)
                dispatcher = AutomationDispatcher(runner)
                schedule_task = asyncio.create_task(dispatcher.serve())
                index_task = asyncio.create_task(knowledge.serve()) if knowledge.vectors.configured else None
                try:
                    yield
                finally:
                    dispatcher.stopping.set()
                    if index_task:
                        index_task.cancel()
                    try:
                        if index_task:
                            with suppress(asyncio.CancelledError):
                                await index_task
                    finally:
                        try:
                            await schedule_task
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
                request.state.workspace_account_username = username
                request.state.workspace_username = username.strip()[:80] if isinstance(username, str) else ''
                return user_id
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(503, '账户验证服务暂时不可用')


Owner = Annotated[str, Depends(require_owner)]
FilePath = Annotated[str, Query(min_length=1, max_length=512)]
app.include_router(workspace_router(require_owner))
app.include_router(knowledge_router(require_owner))


class RunRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=6000)] = ''
    attachments: list[Annotated[str, StringConstraints(min_length=1, max_length=512)]] = Field(
        default_factory=list, max_length=MAX_FILES,
    )
    resources: list[ChatResourceRef] = Field(default_factory=list, max_length=64)


class SkillRequest(BaseModel):
    content: Annotated[str, StringConstraints(min_length=1)]


class SkillFileRequest(BaseModel):
    content: str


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


@app.get(AUTOMATION_PREFIX)
def automations(request: Request, owner: Owner, expert_id: Annotated[str | None, Query(max_length=80)] = None):
    return request.app.state.runner.automations.list_jobs(owner, expert_id)


@app.post(AUTOMATION_PREFIX, status_code=201)
def create_automation(body: AutomationCreate, request: Request, owner: Owner):
    return request.app.state.runner.automations.create(owner, body.expert_id, body)


@app.get(AUTOMATION_PREFIX + '/{job_id}')
def read_automation(job_id: str, request: Request, owner: Owner):
    return request.app.state.runner.automations.get(owner, job_id)


@app.patch(AUTOMATION_PREFIX + '/{job_id}')
def update_automation(job_id: str, body: AutomationPatch, request: Request, owner: Owner):
    return request.app.state.runner.automations.update(owner, job_id, body)


@app.delete(AUTOMATION_PREFIX + '/{job_id}', status_code=204)
def delete_automation(job_id: str, request: Request, owner: Owner):
    request.app.state.runner.automations.delete(owner, job_id)
    return Response(status_code=204)


@app.get(AUTOMATION_PREFIX + '/{job_id}/runs')
def automation_history(job_id: str, request: Request, owner: Owner, offset: Annotated[int, Query(ge=0)] = 0):
    return request.app.state.runner.automations.history(owner, job_id, offset)


@app.post(AUTOMATION_PREFIX + '/{job_id}/run-now', status_code=202)
def run_automation_now(job_id: str, request: Request, owner: Owner):
    return request.app.state.runner.automations.run_now(owner, job_id)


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
    return ExpertSkillFile.from_skill(builtin_skill(skill_id)).model_dump()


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


@app.delete(PREFIX + '/{space_id}', status_code=204)
async def delete_space(space_id: str, request: Request, owner: Owner):
    await request.app.state.runner.delete_space(owner, space_id)
    return Response(status_code=204)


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


def uploaded_skill_text(content: str) -> bytes:
    try:
        data = content.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise HTTPException(400, '技能文件需使用 UTF-8 编码') from exc
    if len(data) > MAX_SKILL_PACKAGE_BYTES:
        raise HTTPException(413, PACKAGE_TOO_LARGE)
    if b'\0' in data:
        raise HTTPException(400, '技能文件不能包含空字节')
    return data


def uploaded_markdown(content: str) -> Skill:
    uploaded_skill_text(content)
    try:
        return parse_skill(content, custom=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


async def uploaded_skill_package(request: Request) -> Skill:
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
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return replace(uploaded_markdown(content), files=files)


def skill_archive(skill: Skill) -> Response:
    if not skill.has_package:
        raise HTTPException(404, '这个技能没有可下载的技能包')
    return Response(skill.original_archive(), media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="{skill.id}.zip"',
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'no-store',
    })


def builtin_skill(skill_id: str) -> Skill:
    skill = BUILTIN_SKILLS.get(skill_id)
    if skill is None:
        raise WorkspaceError(404, '内置技能不存在')
    return skill


@app.get(SKILL_PREFIX)
def account_skills(request: Request, owner: Owner):
    return request.app.state.store.list_account_skills(owner)


@app.post(SKILL_PREFIX, status_code=201)
def import_account_skill(body: SkillRequest, request: Request, owner: Owner):
    return request.app.state.store.save_account_skill(owner, uploaded_markdown(body.content))


@app.post(SKILL_PREFIX + '/package', status_code=201)
async def import_account_skill_package(request: Request, owner: Owner):
    skill = await uploaded_skill_package(request)
    return await asyncio.to_thread(request.app.state.store.save_account_skill, owner, skill)


@app.get(SKILL_PREFIX + '/builtin/{skill_id}')
def builtin_skill_detail(skill_id: str, _owner: Owner):
    return builtin_skill(skill_id).detail()


@app.get(SKILL_PREFIX + '/builtin/{skill_id}/package')
def download_builtin_skill(skill_id: str, _owner: Owner):
    return skill_archive(builtin_skill(skill_id))


@app.post(SKILL_PREFIX + '/builtin/{skill_id}/install', status_code=201)
def install_builtin_skill(skill_id: str, request: Request, owner: Owner):
    return request.app.state.store.install_builtin_skill(owner, skill_id)


@app.get(SKILL_PREFIX + '/market')
def skill_market(request: Request, owner: Owner, q: Annotated[str, Query(max_length=200)] = '',
                 offset: Annotated[int, Query(ge=0)] = 0):
    return request.app.state.store.list_skill_market(owner, q, offset)


@app.get(SKILL_PREFIX + '/market/{publication_id}')
def market_skill_detail(publication_id: str, request: Request, _owner: Owner):
    return request.app.state.store.read_market_skill(publication_id).detail()


@app.get(SKILL_PREFIX + '/market/{publication_id}/package')
def download_market_skill(publication_id: str, request: Request, _owner: Owner):
    return skill_archive(request.app.state.store.read_market_skill(publication_id))


@app.post(SKILL_PREFIX + '/market/{publication_id}/install', status_code=201)
def install_market_skill(publication_id: str, request: Request, owner: Owner):
    return request.app.state.store.install_market_skill(owner, publication_id)


@app.get(SKILL_PREFIX + '/{package_id}')
def account_skill_detail(package_id: str, request: Request, owner: Owner):
    skill = request.app.state.store.read_account_skill(owner, package_id)
    return {**skill.detail(), 'content': skill.content}


@app.put(SKILL_PREFIX + '/{package_id}')
def update_account_skill(package_id: str, body: SkillRequest, request: Request, owner: Owner):
    return request.app.state.store.save_account_skill(owner, uploaded_markdown(body.content), package_id, keep_files=True)


@app.get(SKILL_PREFIX + '/{package_id}/files')
def account_skill_files(package_id: str, request: Request, owner: Owner):
    return request.app.state.store.list_account_skill_files(owner, package_id)


@app.get(SKILL_PREFIX + '/{package_id}/file')
def read_account_skill_file(package_id: str, path: FilePath, request: Request, owner: Owner):
    path = checked_path(path)
    data = request.app.state.store.read_account_skill_file(owner, package_id, path)
    return {'path': path, 'content': skill_file_text(data)}


@app.put(SKILL_PREFIX + '/{package_id}/file')
def update_account_skill_file(package_id: str, path: FilePath, body: SkillFileRequest, request: Request, owner: Owner):
    path = checked_path(path)
    store = request.app.state.store
    if path == 'SKILL.md':
        manifest = uploaded_markdown(body.content)
        skill = store.save_account_skill(owner, manifest, package_id, keep_files=True)
        content = manifest.content
    else:
        skill = store.save_account_skill_asset(owner, package_id, path, uploaded_skill_text(body.content))
        content = body.content
    return {'skill': skill, 'file': {'path': path, 'content': content}}


@app.get(SKILL_PREFIX + '/{package_id}/file/download')
def download_account_skill_file(package_id: str, path: FilePath, request: Request, owner: Owner):
    path = checked_path(path)
    data = request.app.state.store.read_account_skill_file(owner, package_id, path)
    filename = quote(path.rsplit('/', 1)[-1])
    return Response(data, media_type='application/octet-stream', headers={
        'Content-Disposition': f"attachment; filename*=UTF-8''{filename}",
        'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'no-store',
    })


@app.put(SKILL_PREFIX + '/{package_id}/package')
async def replace_account_skill_package(package_id: str, request: Request, owner: Owner):
    skill = await uploaded_skill_package(request)
    return await asyncio.to_thread(request.app.state.store.save_account_skill, owner, skill, package_id)


@app.get(SKILL_PREFIX + '/{package_id}/package')
def download_account_skill(package_id: str, request: Request, owner: Owner):
    return skill_archive(request.app.state.store.read_account_skill(owner, package_id))


@app.put(SKILL_PREFIX + '/{package_id}/publication')
def publish_account_skill(package_id: str, request: Request, owner: Owner):
    return request.app.state.store.publish_account_skill(owner, package_id, request.state.workspace_username or '平台用户')


@app.delete(SKILL_PREFIX + '/{package_id}/publication')
def unpublish_account_skill(package_id: str, request: Request, owner: Owner):
    return request.app.state.store.unpublish_account_skill(owner, package_id)


@app.delete(SKILL_PREFIX + '/{package_id}', status_code=204)
def delete_account_skill(package_id: str, request: Request, owner: Owner):
    request.app.state.store.delete_account_skill(owner, package_id)
    return Response(status_code=204)


@app.get(PREFIX + '/{space_id}/resources')
def chat_resources(space_id: str, request: Request, owner: Owner):
    return request.app.state.store.chat_resources(owner, space_id)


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
        resources=tuple(body.resources),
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

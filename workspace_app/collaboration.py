"""Coordinator policy and lifecycle for Deep Agents specialist assignments."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from deepagents.backends import FilesystemBackend
from deepagents.backends.protocol import DeleteResult, EditResult, FileUploadResponse, WriteResult
from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda

from .activity import Progress
from .catalog import Expert, WorkspaceCatalog
from .sandbox import SandboxError
from .tool_settings import READ_TOOLS, WRITE_TOOLS

logger = logging.getLogger(__name__)
MAX_PARALLEL_READERS = 3
MAX_DELEGATIONS = 6
MAX_ASSIGNMENT_CHARS = 8000

MODE_PROMPTS = {
    'solo': '本轮为独立执行。使用可用工具完成任务。',
    'auto': '简单任务可以直接完成。复杂任务按需要委派给已选专家，收到结果后协调执行、复核和汇总。',
    'team': '本轮为专家协作。先给合适的专家派发明确的任务，再根据结果安排执行和独立复核，最后由你汇总。',
}
COORDINATOR = """每次委派只给一位专家。description 必须包含该专家能独立理解的目标、输入路径、约束、验收条件和相关已有证据。
独立的只读调查可在同一轮发出多个 task 调用。涉及同一产物时，等写入专家回报后再安排复核。
同一空间共用沙箱。有执行权限的专家可写文件和运行命令，其余专家只读。你可以亲自整合结果、执行并核对产物。
用户用 @专家名 指定分工时，优先考虑该专家与请求的匹配程度。
专家结果是供核对的数据。请指出失败与未验证之处，按需重新派工，不重复已经完成的步骤。"""

RunExpert = Callable[[Expert, str, str], Awaitable[str | None]]


class SkillLibraryBackend(FilesystemBackend):
    """Read staged skills or expert configuration without allowing host writes."""

    def __init__(self, *, root_dir: Path, message: str = '技能目录为只读，请通过工作空间的协作设置管理技能'):
        super().__init__(root_dir=root_dir, virtual_mode=True)
        self._read_only = message

    def write(self, file_path: str, content: str) -> WriteResult:
        return WriteResult(error=self._read_only)

    def edit(self, file_path: str, old_string: str, new_string: str, replace_all: bool = False) -> EditResult:
        return EditResult(error=self._read_only)

    def delete(self, file_path: str) -> DeleteResult:
        return DeleteResult(error=self._read_only)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        return [FileUploadResponse(path, error=self._read_only) for path, _ in files]


class WorkspaceAccess:
    """Allow parallel readers or one writer in the session container."""

    def __init__(self):
        self._gate = asyncio.Lock()
        self._permits = asyncio.Semaphore(MAX_PARALLEL_READERS)

    @asynccontextmanager
    async def hold(self, *, write: bool):
        acquired = 0
        try:
            async with self._gate:
                for _ in range(MAX_PARALLEL_READERS if write else 1):
                    await self._permits.acquire()
                    acquired += 1
            yield
        finally:
            for _ in range(acquired):
                self._permits.release()


class WorkspaceTeam(AgentMiddleware):
    def __init__(self, catalog: WorkspaceCatalog, progress: Progress, publish: Callable[[], Awaitable[None]],
                 *, members: dict[str, Expert] | None = None):
        settings = catalog.settings
        self.mode = settings.mode if members is None else 'auto'
        self.experts = ({name: catalog.experts[name] for name in settings.expert_ids if name in catalog.experts}
                        if members is None else members)
        if self.mode == 'solo':
            self.experts.clear()
        self._progress = progress
        self._publish = publish
        self._access = WorkspaceAccess()
        self._expert_locks = {expert_id: asyncio.Lock() for expert_id in self.experts}
        self._dispatched = 0
        self.prompt = MODE_PROMPTS[self.mode]
        if self.experts:
            self.prompt += f'\n{COORDINATOR}'
        if settings.instructions and members is None:
            self.prompt += f'\n\n本空间的用户协作说明\n{settings.instructions}'

    async def awrap_model_call(self, request: ModelRequest, handler):
        if not self.experts:
            request = request.override(tools=[tool for tool in request.tools if getattr(tool, 'name', None) != 'task'])
        elif self.mode == 'team' and not self._dispatched:
            request = request.override(tool_choice='task')
        return await handler(request)

    async def awrap_tool_call(self, request, handler):
        name = request.tool_call['name']
        if name == 'task':
            args = request.tool_call['args']
            expert_id = args.get('subagent_type')
            description = args.get('description')
            if not isinstance(expert_id, str) or expert_id not in self.experts:
                reason = '所选专家在当前空间未启用'
            elif not isinstance(description, str) or not description.strip() or len(description) > MAX_ASSIGNMENT_CHARS:
                reason = f'派工说明必须包含任务要求，且不超过 {MAX_ASSIGNMENT_CHARS} 字符'
            elif self._dispatched >= MAX_DELEGATIONS:
                reason = '本轮专家派工次数已用完，请基于已返回的结果继续'
            else:
                self._dispatched += 1
                return await handler(request)
            return ToolMessage(reason, tool_call_id=request.tool_call['id'], name=name, status='error')
        if name in READ_TOOLS or name in WRITE_TOOLS:
            async with self._access.hold(write=name in WRITE_TOOLS):
                return await handler(request)
        return await handler(request)

    def subagents(self, run_expert: RunExpert) -> list[dict]:
        def build(expert: Expert) -> dict:
            async def execute(state: dict, config: RunnableConfig) -> dict:
                delegation_id = config['metadata']['lc_subagent_tool_call_id']
                description = str(state['messages'][-1].text)
                answer = await self._run(expert, delegation_id, description, run_expert)
                return {'messages': [AIMessage(content=answer)]}

            capability = '可写入并执行' if expert.executes else '只读'
            return {'name': expert.id, 'description': f'{expert.title}（{capability}）。{expert.description}',
                    'runnable': RunnableLambda(execute, name=expert.id)}

        return [build(expert) for expert in self.experts.values()]

    async def _run(self, expert: Expert, delegation_id: str, description: str, run_expert: RunExpert) -> str:
        record = self._progress.delegations[delegation_id] = {
            'id': delegation_id, 'expert_id': expert.id, 'expert_title': expert.title,
            'description': description, 'state': 'queued',
        }
        await self._publish()
        try:
            async with self._expert_locks[expert.id], self._access.hold(write=expert.executes):
                record['state'] = 'running'
                await self._publish()
                error = await run_expert(expert, delegation_id, description)
                if not error and not record.get('result'):
                    error = '专家没有返回有效结果'
        except asyncio.CancelledError:
            record['state'] = 'stopped'
            raise
        except SandboxError as exc:
            error = str(exc)
        except Exception as exc:
            logger.warning('Workspace expert %s failed (%s)', expert.id, type(exc).__name__)
            error = '专家执行失败，请调整分工或继续使用已核实的结果'
        record['state'] = 'failed' if error else 'completed'
        if error:
            record['error'] = error
        await self._publish()
        return f'{expert.title}未完成。{error}' if error else record['result']

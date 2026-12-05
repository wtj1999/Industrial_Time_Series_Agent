"""Expert tools backed by the same scheduled jobs as the workspace page."""

import asyncio
from collections.abc import Callable

from langchain_core.tools import BaseTool, tool
from pydantic import ValidationError

from .automation_schedule import DEFAULT_TIMEZONE, AutomationDefinition, AutomationPatch, Name, Prompt, TaskType, Timezone, Trigger
from .automations import AutomationStore
from .storage import WorkspaceError


def build_automation_tools(store: AutomationStore, owner: str, expert_id: str) -> list[BaseTool]:
    async def call(operation: Callable, *args):
        try:
            return await asyncio.to_thread(operation, *args)
        except WorkspaceError as exc:
            return {'error': str(exc)}

    @tool
    async def cronjob_list() -> list[dict] | dict:
        """列出当前专家拥有的定时任务，包括已停用的任务和最近一次运行状态。"""
        return await call(store.list_jobs, owner, expert_id)

    @tool
    async def cronjob_get(job_id: str) -> dict:
        """通过任务 ID 查看当前专家的一条定时任务。"""
        return await call(store.get, owner, job_id, expert_id)

    @tool
    async def cronjob_create(name: Name, trigger: Trigger, prompt: Prompt, task_type: TaskType = 'agent',
                             timezone: Timezone = DEFAULT_TIMEZONE, enabled: bool = True) -> dict:
        """按用户要求为当前专家创建定时任务。trigger 接受 cron:0 9 * * mon-fri、interval:3600 或 date:2030-01-01T09:00。

        定时提醒用 text，prompt 为原样投递的文案。定期分析或生成文件用 agent，prompt 为每次运行的完整任务说明。
        默认使用北京时间。任务有独立的工作空间，用返回的 space_id 告知用户可访问 /workspace/<space_id> 查看或上传文件。
        """
        try:
            definition = AutomationDefinition(name=name, trigger=trigger, prompt=prompt,
                                              task_type=task_type, timezone=timezone, enabled=enabled)
        except ValidationError:
            return {'error': '请检查任务名称、执行内容和触发规则'}
        return await call(store.create, owner, expert_id, definition)

    @tool
    async def cronjob_update(job_id: str, name: Name | None = None, trigger: Trigger | None = None,
                             prompt: Prompt | None = None, task_type: TaskType | None = None,
                             timezone: Timezone | None = None, enabled: bool | None = None) -> dict:
        """更新当前专家的定时任务。只传要修改的字段，enabled 用于启用或停用计划。"""
        try:
            patch = AutomationPatch(name=name, trigger=trigger, prompt=prompt, task_type=task_type,
                                    timezone=timezone, enabled=enabled)
        except ValidationError:
            return {'error': '请检查需要更新的字段'}
        return await call(store.update, owner, job_id, patch, expert_id)

    @tool
    async def cronjob_delete(job_id: str) -> dict:
        """按用户要求删除当前专家的一条定时任务。"""
        result = await call(store.delete, owner, job_id, expert_id)
        return result if result is not None else {'deleted': job_id}

    @tool
    async def cronjob_run_now(job_id: str) -> dict:
        """立即把当前专家的一条定时任务提交到队列，返回本次执行 ID。"""
        return await call(store.run_now, owner, job_id, expert_id)

    return [cronjob_list, cronjob_get, cronjob_create, cronjob_update, cronjob_delete, cronjob_run_now]

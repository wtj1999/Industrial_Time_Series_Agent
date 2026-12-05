"""Persistent schedules and dispatch into the workspace task runner."""

import asyncio
import logging
import sqlite3
from time import time
from typing import TYPE_CHECKING
from uuid import uuid4

from apscheduler.triggers.date import DateTrigger

from .automation_schedule import (
    ONE_OFF_GRACE, RECURRING_GRACE, AutomationDefinition, AutomationPatch, build_trigger, first_fire, next_fire,
)
from .storage import WorkspaceBusyError, WorkspaceError, WorkspaceStore, timestamp

if TYPE_CHECKING:
    from .runner import WorkspaceRunner

logger = logging.getLogger(__name__)
EXECUTION_PAGE_SIZE = 20

JOB_SELECT = '''SELECT j.*, json_extract(p.definition,'$.title') AS expert_title,
                       (p.archived OR p.retired) AS expert_archived
                FROM automation_jobs j JOIN expert_profiles p ON p.id=j.expert_id AND p.owner=j.owner'''

EXECUTION_SELECT = '''SELECT e.id, e.scheduled_at, e.created_at, e.run_id,
                             CASE WHEN e.status!='dispatched' THEN e.status
                                  WHEN r.status='running' AND json_extract(r.progress,'$.question') IS NOT NULL THEN 'waiting'
                                  ELSE coalesce(r.status,'failed') END AS status,
                             coalesce(e.error,r.error) AS error
                      FROM automation_executions e LEFT JOIN runs r ON r.id=e.run_id'''


class AutomationStore:
    def __init__(self, workspace: WorkspaceStore):
        self.workspace = workspace

    @staticmethod
    def _job(db: sqlite3.Connection, owner: str, job_id: str, expert_id: str | None) -> sqlite3.Row:
        row = db.execute(JOB_SELECT + ' WHERE j.owner=? AND j.id=? AND (? IS NULL OR j.expert_id=?)',
                         (owner, job_id, expert_id, expert_id)).fetchone()
        if row is None:
            raise WorkspaceError(404, '定时任务不存在')
        return row

    @staticmethod
    def _public(db: sqlite3.Connection, row: sqlite3.Row) -> dict:
        latest = db.execute(EXECUTION_SELECT + ' WHERE e.job_id=? ORDER BY e.created_at DESC, e.id DESC LIMIT 1',
                            (row['id'],)).fetchone()
        active = latest
        if latest is not None and latest['status'] not in ('queued', 'running', 'waiting'):
            active = db.execute(EXECUTION_SELECT + " WHERE e.job_id=? AND (e.status='queued' OR r.status='running') LIMIT 1",
                                (row['id'],)).fetchone()
        job = dict(row)
        del job['owner']
        return {**job, 'enabled': bool(job['enabled']), 'expert_archived': bool(job['expert_archived']),
                'latest_execution': dict(latest) if latest else None, 'active_execution': dict(active) if active else None}

    def list_jobs(self, owner: str, expert_id: str | None = None) -> list[dict]:
        with self.workspace.connect() as db:
            rows = db.execute(JOB_SELECT + ' WHERE j.owner=? AND (? IS NULL OR j.expert_id=?) ORDER BY j.created_at DESC',
                              (owner, expert_id, expert_id))
            return [self._public(db, row) for row in rows]

    def get(self, owner: str, job_id: str, expert_id: str | None = None) -> dict:
        with self.workspace.connect() as db:
            return self._public(db, self._job(db, owner, job_id, expert_id))

    @staticmethod
    def _initial_fire(definition: AutomationDefinition) -> int | None:
        try:
            return first_fire(definition, int(time()))
        except (ValueError, OverflowError) as exc:
            raise WorkspaceError(422, str(exc)) from exc

    def create(self, owner: str, expert_id: str, definition: AutomationDefinition) -> dict:
        with self.workspace.connect(write=True) as db:
            profile = self.workspace._owned_profile(db, owner, expert_id)
            if profile['retired']:
                raise WorkspaceError(409, '此专家已归档')
            next_run_at = self._initial_fire(definition)
            space = self.workspace.insert_expert_chat(db, owner, expert_id, definition.name, purpose='automation')
            job_id, now = uuid4().hex, timestamp()
            db.execute('''INSERT INTO automation_jobs
                          (id,owner,expert_id,space_id,name,prompt,trigger,timezone,task_type,enabled,next_run_at,created_at,updated_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (job_id, owner, expert_id, space['id'], definition.name, definition.prompt, definition.trigger,
                        definition.timezone, definition.task_type, definition.enabled, next_run_at, now, now))
            return self._public(db, self._job(db, owner, job_id, expert_id))

    def update(self, owner: str, job_id: str, patch: AutomationPatch, expert_id: str | None = None) -> dict:
        with self.workspace.connect(write=True) as db:
            row = self._job(db, owner, job_id, expert_id)
            previous = AutomationDefinition.model_validate(dict(row))
            definition = AutomationDefinition.model_validate(previous.model_dump() | patch.model_dump(exclude_none=True))
            if definition.enabled and row['expert_archived']:
                raise WorkspaceError(409, '此专家已归档')
            timing_changed = (definition.trigger, definition.timezone) != (previous.trigger, previous.timezone)
            next_run_at = row['next_run_at']
            if timing_changed or definition.enabled != previous.enabled:
                next_run_at = self._initial_fire(definition)
            work_changed = (definition.prompt, definition.task_type) != (previous.prompt, previous.task_type)
            if timing_changed or work_changed or (previous.enabled and not definition.enabled):
                db.execute('''UPDATE automation_executions SET status='canceled', error='计划已更新'
                              WHERE job_id=? AND status='queued' ''', (job_id,))
            now = timestamp()
            db.execute('''UPDATE automation_jobs SET name=?,prompt=?,trigger=?,timezone=?,task_type=?,enabled=?,
                          next_run_at=?,updated_at=? WHERE id=?''',
                       (definition.name, definition.prompt, definition.trigger, definition.timezone, definition.task_type,
                        definition.enabled, next_run_at, now, job_id))
            if definition.name != previous.name:
                db.execute('UPDATE spaces SET title=? WHERE id=?', (definition.name, row['space_id']))
            return self._public(db, self._job(db, owner, job_id, expert_id))

    def delete(self, owner: str, job_id: str, expert_id: str | None = None):
        with self.workspace.connect(write=True) as db:
            self._job(db, owner, job_id, expert_id)
            db.execute('DELETE FROM automation_jobs WHERE id=?', (job_id,))

    def history(self, owner: str, job_id: str, offset: int) -> dict:
        with self.workspace.connect() as db:
            self._job(db, owner, job_id, None)
            rows = db.execute(EXECUTION_SELECT + ''' WHERE e.job_id=? ORDER BY e.created_at DESC, e.id DESC
                                                     LIMIT ? OFFSET ?''', (job_id, EXECUTION_PAGE_SIZE + 1, offset)).fetchall()
            return {'items': [dict(row) for row in rows[:EXECUTION_PAGE_SIZE]], 'has_more': len(rows) > EXECUTION_PAGE_SIZE}

    @staticmethod
    def _pending(db: sqlite3.Connection, job_id: str) -> bool:
        return db.execute('''SELECT 1 FROM automation_executions e LEFT JOIN runs r ON r.id=e.run_id
                             WHERE e.job_id=? AND (e.status='queued' OR r.status='running') LIMIT 1''',
                          (job_id,)).fetchone() is not None

    @staticmethod
    def _enqueue(db: sqlite3.Connection, job_id: str, scheduled_at: int | None, *,
                 status: str = 'queued', error: str | None = None) -> str:
        execution_id = uuid4().hex
        db.execute('''INSERT INTO automation_executions (id,job_id,scheduled_at,created_at,status,error)
                      VALUES (?,?,?,?,?,?) ON CONFLICT(job_id,scheduled_at) DO NOTHING''',
                   (execution_id, job_id, scheduled_at, timestamp(), status, error))
        return execution_id

    def run_now(self, owner: str, job_id: str, expert_id: str | None = None) -> dict:
        with self.workspace.connect(write=True) as db:
            row = self._job(db, owner, job_id, expert_id)
            if row['expert_archived']:
                raise WorkspaceError(409, '此专家已归档')
            if self._pending(db, job_id):
                raise WorkspaceError(409, '这条计划已有任务排队或执行中')
            execution_id = self._enqueue(db, job_id, None)
            return {'id': execution_id, 'status': 'queued', 'space_id': row['space_id']}

    def collect(self) -> list[dict]:
        now = int(time())
        with self.workspace.connect(write=True) as db:
            for row in db.execute(JOB_SELECT + ' WHERE j.enabled=1 AND j.next_run_at<=? ORDER BY j.next_run_at', (now,)).fetchall():
                self._collect_job(db, row, now)
            return [dict(row) for row in db.execute('''SELECT e.id,j.owner,j.space_id,j.task_type,j.prompt
                        FROM automation_executions e JOIN automation_jobs j ON j.id=e.job_id
                        WHERE e.status='queued' ORDER BY e.created_at, e.id''')]

    def _collect_job(self, db: sqlite3.Connection, row: sqlite3.Row, now: int):
        job_id, scheduled_at = row['id'], row['next_run_at']
        following, error = None, None
        if row['expert_archived']:
            error = '专家已归档'
        else:
            try:
                trigger = build_trigger(row['trigger'], row['timezone'], interval_start=scheduled_at)
                one_off = isinstance(trigger, DateTrigger)
                if not one_off:
                    following = next_fire(trigger, now + 1)
                if now - scheduled_at > (ONE_OFF_GRACE if one_off else RECURRING_GRACE):
                    error = '错过计划触发时间'
                elif self._pending(db, job_id):
                    error = '这条计划的上一项任务仍在排队或执行中'
            except (ValueError, OverflowError):
                error = '计划时间无效，请编辑后重新启用'
        db.execute('UPDATE automation_jobs SET enabled=?,next_run_at=? WHERE id=?',
                   (following is not None, following, job_id))
        self._enqueue(db, job_id, scheduled_at, status='skipped' if error else 'queued', error=error)

    def deliver_text(self, execution_id: str):
        with self.workspace.connect(write=True) as db:
            row = db.execute('''SELECT j.space_id,j.name,j.prompt FROM automation_executions e
                                JOIN automation_jobs j ON j.id=e.job_id JOIN expert_profiles p ON p.id=j.expert_id
                                WHERE e.id=? AND e.status='queued' AND j.task_type='text'
                                AND p.owner=j.owner AND p.archived=0 AND p.retired=0''', (execution_id,)).fetchone()
            if row is None:
                self._fail(db, execution_id, '定时提醒已取消或专家已归档')
                return
            run_id, now = uuid4().hex, timestamp()
            db.execute('''INSERT INTO runs (id,space_id,query,status,answer,created_at)
                          VALUES (?,?,?,'completed',?,?)''',
                       (run_id, row['space_id'], f"定时提醒 · {row['name']}", row['prompt'], now))
            db.execute('UPDATE spaces SET updated_at=? WHERE id=?', (now, row['space_id']))
            db.execute("UPDATE automation_executions SET status='dispatched',run_id=? WHERE id=?", (run_id, execution_id))

    @staticmethod
    def _fail(db: sqlite3.Connection, execution_id: str, error: str):
        db.execute("UPDATE automation_executions SET status='failed',error=? WHERE id=? AND status='queued'",
                   (error, execution_id))

    def fail(self, execution_id: str, error: str):
        with self.workspace.connect(write=True) as db:
            self._fail(db, execution_id, error)


class AutomationDispatcher:
    def __init__(self, runner: 'WorkspaceRunner'):
        self.runner = runner
        self.store = runner.automations
        self.stopping = asyncio.Event()

    async def serve(self):
        while not self.stopping.is_set():
            try:
                await self.dispatch()
            except Exception as exc:
                logger.warning('Workspace automation dispatch failed (%s)', type(exc).__name__)
            try:
                await asyncio.wait_for(self.stopping.wait(), timeout=1)
            except TimeoutError:
                pass

    async def dispatch(self):
        for row in await asyncio.to_thread(self.store.collect):
            if self.stopping.is_set():
                return
            if row['task_type'] == 'text':
                await asyncio.to_thread(self.store.deliver_text, row['id'])
                continue
            try:
                await self.runner.start(row['owner'], row['space_id'], row['prompt'], automation_execution_id=row['id'])
            except WorkspaceBusyError:
                continue
            except WorkspaceError as exc:
                await asyncio.to_thread(self.store.fail, row['id'], str(exc))

"""Owner-scoped conversations and committed workspace files."""

import json
import sqlite3
from base64 import b64decode, b64encode
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from threading import Lock
from uuid import uuid4

from .catalog import (
    BUILTIN_SKILLS, EXPERT_TEMPLATES, GENERAL_ASSISTANT_ID, MAX_CUSTOM_EXPERTS, MAX_EXPERT_PROFILES,
    ChatResourceRef, CollaborationSettings, Expert, ExpertDefinition, ExpertProfileDefinition, ExpertSkillFile, ExpertSkillReference,
    ExpertWorkspace, Skill, WorkspaceCatalog,
)
from .knowledge.schema import initialize_knowledge
from .model_output import UNPARSED_TOOL_CALL, has_unparsed_tool_call
from .sandbox_runtime import MAX_FILES
from .skill_packages import HTTP_OPERATIONS_FILE, MAX_SKILL_PACKAGE_BYTES, PACKAGE_TOO_LARGE, skill_file_text
from .tool_settings import describe_tools

STORAGE_UNAVAILABLE = '工作空间存储暂时无法读写，请稍后重试'
MARKET_PAGE_SIZE = 24
BUILTIN_SKILL_SOURCE = 'builtin:'
PROFILE_SELECT = '''SELECT p.*, m.id AS publication_id FROM expert_profiles p
                    LEFT JOIN published_experts m ON m.expert_id=p.id'''
ACCOUNT_SKILL_METADATA = '''SELECT s.id,s.name,s.title,s.description,s.source_id,s.updated_at,
                                   p.id AS publication_id FROM account_skills s
                            LEFT JOIN published_skills p ON p.library_id=s.id'''


class WorkspaceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class WorkspaceBusyError(WorkspaceError):
    """A valid task can be retried when an execution slot is available."""


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def public_run(row: sqlite3.Row) -> dict:
    run = {**dict(row), 'progress': json.loads(row['progress']), 'attachments': json.loads(row['attachments']),
           'resources': json.loads(row['resources'])}
    if run['status'] == 'completed' and has_unparsed_tool_call(run['answer']):
        run.update(status='partial', answer='', error=f'{UNPARSED_TOOL_CALL} 可在文件列表查看已保存的产物。')
    if run['status'] != 'running':
        run['progress'].pop('question', None)
        for delegation in run['progress'].get('delegations') or []:
            if delegation['state'] in ('queued', 'running'):
                delegation['state'] = 'stopped' if run['status'] == 'stopped' else 'failed'
    return run


class WorkspaceStore:
    def __init__(self, path: Path, *, builtin_knowledge: dict[str, str] | None = None):
        self.path = path
        self.builtin_knowledge = dict(builtin_knowledge or {})
        self._lock = Lock()
        self._db: sqlite3.Connection | None = None

    @contextmanager
    def connect(self, *, write: bool = False):
        with self._lock:
            if self._db is None:
                raise RuntimeError('Workspace storage is not initialized')
            with self._db as db:
                if write:
                    db.execute('BEGIN IMMEDIATE')
                yield db

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Keep the WAL and shared-memory files open between requests. SQLite
        # can race with their cleanup on Windows when workers reopen a connection.
        with self._lock:
            if self._db is not None:
                return
            db = sqlite3.connect(self.path, check_same_thread=False)
            try:
                self._initialize_connection(db)
            except BaseException:
                db.close()
                raise
            self._db = db

    @staticmethod
    def _initialize_connection(db: sqlite3.Connection):
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('PRAGMA journal_mode = WAL').fetchone()
        with db:
            db.executescript('''
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS spaces (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS owner_spaces ON spaces(owner, updated_at DESC);
                CREATE TABLE IF NOT EXISTS files (
                    space_id TEXT NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                    path TEXT NOT NULL, content BLOB NOT NULL, PRIMARY KEY(space_id, path)
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, space_id TEXT NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                    query TEXT NOT NULL, status TEXT NOT NULL,
                    answer TEXT NOT NULL DEFAULT '', error TEXT, progress TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL, attachments TEXT NOT NULL DEFAULT '[]', resources TEXT NOT NULL DEFAULT '[]'
                );
                CREATE INDEX IF NOT EXISTS recent_runs ON runs(space_id, created_at DESC);
                CREATE UNIQUE INDEX IF NOT EXISTS space_active_run ON runs(space_id) WHERE status = 'running';
                CREATE TABLE IF NOT EXISTS space_collaboration (
                    space_id TEXT PRIMARY KEY REFERENCES spaces(id) ON DELETE CASCADE,
                    settings TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS space_skills (
                    space_id TEXT NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                    id TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, content TEXT NOT NULL,
                    files TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY(space_id, id)
                );
                CREATE TABLE IF NOT EXISTS space_experts (
                    space_id TEXT NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                    id TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, prompt TEXT NOT NULL,
                    executes INTEGER NOT NULL CHECK(executes IN (0,1)),
                    PRIMARY KEY(space_id, id)
                );
                CREATE TABLE IF NOT EXISTS expert_profiles (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, definition TEXT NOT NULL,
                    template_kind TEXT CHECK(template_kind IN ('builtin','market')), template_id TEXT,
                    archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS owner_experts ON expert_profiles(owner, archived, created_at DESC);
                CREATE UNIQUE INDEX IF NOT EXISTS installed_expert_template
                    ON expert_profiles(owner, template_kind, template_id) WHERE archived=0 AND template_id IS NOT NULL;
                CREATE TABLE IF NOT EXISTS expert_chats (
                    space_id TEXT PRIMARY KEY REFERENCES spaces(id) ON DELETE CASCADE,
                    expert_id TEXT NOT NULL REFERENCES expert_profiles(id),
                    purpose TEXT NOT NULL DEFAULT 'chat'
                );
                CREATE INDEX IF NOT EXISTS expert_chat_spaces ON expert_chats(expert_id);
                CREATE TABLE IF NOT EXISTS published_experts (
                    id TEXT PRIMARY KEY, expert_id TEXT NOT NULL UNIQUE REFERENCES expert_profiles(id),
                    title TEXT NOT NULL, description TEXT NOT NULL, definition TEXT NOT NULL,
                    publisher TEXT NOT NULL, updated_at TEXT NOT NULL, published_at TEXT
                );
                CREATE INDEX IF NOT EXISTS recent_publications ON published_experts(updated_at DESC, id);
                CREATE TABLE IF NOT EXISTS account_skills (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL,
                    title TEXT NOT NULL, description TEXT NOT NULL, content TEXT NOT NULL,
                    files TEXT NOT NULL, digest TEXT NOT NULL, source_id TEXT, updated_at TEXT NOT NULL,
                    UNIQUE(owner, source_id)
                );
                CREATE INDEX IF NOT EXISTS owned_skill_packages ON account_skills(owner, digest);
                CREATE TABLE IF NOT EXISTS published_skills (
                    id TEXT PRIMARY KEY, library_id TEXT NOT NULL UNIQUE REFERENCES account_skills(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, content TEXT NOT NULL,
                    files TEXT NOT NULL, publisher TEXT NOT NULL, updated_at TEXT NOT NULL, published_at TEXT
                );
                CREATE INDEX IF NOT EXISTS recent_skill_publications ON published_skills(updated_at DESC, id);
                CREATE TABLE IF NOT EXISTS workspace_migrations (name TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS automation_jobs (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                    expert_id TEXT NOT NULL REFERENCES expert_profiles(id),
                    space_id TEXT NOT NULL UNIQUE REFERENCES spaces(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, prompt TEXT NOT NULL, trigger TEXT NOT NULL, timezone TEXT NOT NULL,
                    task_type TEXT NOT NULL CHECK(task_type IN ('text','agent')),
                    enabled INTEGER NOT NULL, next_run_at INTEGER,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS owner_automation_jobs ON automation_jobs(owner, expert_id);
                CREATE INDEX IF NOT EXISTS due_automation_jobs ON automation_jobs(next_run_at) WHERE enabled=1;
                CREATE TABLE IF NOT EXISTS automation_executions (
                    id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES automation_jobs(id) ON DELETE CASCADE,
                    scheduled_at INTEGER, created_at TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('queued','dispatched','skipped','canceled','failed')),
                    run_id TEXT UNIQUE REFERENCES runs(id) ON DELETE SET NULL, error TEXT,
                    UNIQUE(job_id, scheduled_at)
                );
                CREATE INDEX IF NOT EXISTS recent_automation_executions ON automation_executions(job_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS queued_automation_executions ON automation_executions(created_at) WHERE status='queued';
            ''')
            run_columns = {column['name'] for column in db.execute('PRAGMA table_info(runs)')}
            if 'attachments' not in run_columns:
                db.execute("ALTER TABLE runs ADD COLUMN attachments TEXT NOT NULL DEFAULT '[]'")
            if 'resources' not in run_columns:
                db.execute("ALTER TABLE runs ADD COLUMN resources TEXT NOT NULL DEFAULT '[]'")
            if not any(column['name'] == 'files' for column in db.execute('PRAGMA table_info(space_skills)')):
                db.execute("ALTER TABLE space_skills ADD COLUMN files TEXT NOT NULL DEFAULT '{}'")
            if not any(column['name'] == 'purpose' for column in db.execute('PRAGMA table_info(expert_chats)')):
                db.execute("ALTER TABLE expert_chats ADD COLUMN purpose TEXT NOT NULL DEFAULT 'chat'")
            if not any(column['name'] == 'published_at' for column in db.execute('PRAGMA table_info(published_experts)')):
                db.execute('ALTER TABLE published_experts ADD COLUMN published_at TEXT')
            if not any(column['name'] == 'published_at' for column in db.execute('PRAGMA table_info(published_skills)')):
                db.execute('ALTER TABLE published_skills ADD COLUMN published_at TEXT')
            WorkspaceStore._retire_legacy_imports(db)
            WorkspaceStore._merge_builtin_bi_profiles(db)
            WorkspaceStore._migrate_account_skill_library(db)
            db.execute("UPDATE runs SET status='failed', error='工作空间服务重启，任务已结束' WHERE status='running'")
        initialize_knowledge(db)

    @staticmethod
    def _retire_legacy_imports(db: sqlite3.Connection):
        if any(column['name'] == 'retired' for column in db.execute('PRAGMA table_info(expert_profiles)')):
            return
        db.execute('ALTER TABLE expert_profiles ADD COLUMN retired INTEGER NOT NULL DEFAULT 0 CHECK(retired IN (0,1))')
        db.execute('''WITH RECURSIVE imports(id) AS (
                          SELECT id FROM expert_profiles WHERE template_kind='builtin'
                          UNION
                          SELECT p.id FROM expert_profiles p
                          JOIN published_experts e ON e.id=p.template_id
                          JOIN imports i ON i.id=e.expert_id
                          WHERE p.template_kind='market'
                      )
                      UPDATE expert_profiles SET retired=1 WHERE id IN (SELECT id FROM imports)''')
        owners = db.execute('''SELECT DISTINCT owner FROM expert_profiles
                               WHERE retired=1 AND archived=0''').fetchall()
        db.execute('UPDATE expert_profiles SET archived=1 WHERE retired=1')
        for owner in owners:
            WorkspaceStore._ensure_default_expert(db, owner['owner'])

    @staticmethod
    def _merge_builtin_bi_profiles(db: sqlite3.Connection):
        template_id = 'bi-analysis'
        legacy = db.execute('''SELECT id, owner, definition FROM expert_profiles
                               WHERE template_kind='builtin' AND archived=0 AND retired=0
                                 AND template_id IN ('manufacturing-bi-analysis', 'quality-bi-analysis',
                                                     'cost-bi-analysis', 'equipment-bi-analysis')
                               ORDER BY owner''').fetchall()
        for owner, rows in groupby(legacy, key=lambda row: row['owner']):
            profiles = list(rows)
            installed = db.execute('''SELECT id FROM expert_profiles WHERE owner=? AND template_kind='builtin'
                                      AND template_id=? AND archived=0''', (owner, template_id)).fetchone()
            if installed is None:
                previous = [ExpertProfileDefinition.model_validate_json(row['definition']) for row in profiles]
                definition = EXPERT_TEMPLATES[template_id].model_copy(update={
                    'executes': all(profile.executes for profile in previous),
                    'tools_disabled': sorted({tool for profile in previous for tool in profile.tools_disabled}),
                })
                expert_id = f'profile-{uuid4().hex}'
                db.execute('''INSERT INTO expert_profiles(id,owner,definition,template_kind,template_id,created_at)
                              VALUES (?, ?, ?, 'builtin', ?, ?)''',
                           (expert_id, owner, definition.model_dump_json(), template_id, timestamp()))
            else:
                expert_id = installed['id']

            legacy_ids = {row['id'] for row in profiles}
            for legacy_id in legacy_ids:
                db.execute('''UPDATE expert_chats SET expert_id=? WHERE expert_id=?
                              AND space_id IN (SELECT id FROM spaces WHERE owner=?)''', (expert_id, legacy_id, owner))
                db.execute('UPDATE expert_profiles SET archived=1, retired=1 WHERE id=?', (legacy_id,))

            collaborators = db.execute('''SELECT c.space_id, c.settings FROM space_collaboration c
                                          JOIN spaces s ON s.id=c.space_id WHERE s.owner=?''', (owner,)).fetchall()
            for row in collaborators:
                settings = CollaborationSettings.model_validate_json(row['settings'])
                if legacy_ids.intersection(settings.expert_ids):
                    ids = [expert_id if item in legacy_ids else item for item in settings.expert_ids]
                    updated = settings.model_copy(update={'expert_ids': list(dict.fromkeys(ids))})
                    WorkspaceStore._write_collaboration(db, row['space_id'], updated)

    @classmethod
    def _migrate_account_skill_library(cls, db: sqlite3.Connection):
        migration = 'account-skill-library'
        if db.execute('SELECT 1 FROM workspace_migrations WHERE name=?', (migration,)).fetchone():
            return
        for row in db.execute('''SELECT s.owner,k.id AS name,k.title,k.description,k.content,k.files
                                 FROM space_skills k JOIN spaces s ON s.id=k.space_id'''):
            cls._insert_account_skill(db, row['owner'], cls._stored_skill(row))

        rows = db.execute('SELECT id,owner,definition,template_kind,template_id FROM expert_profiles').fetchall()
        for row in rows:
            definition = ExpertProfileDefinition.model_validate_json(row['definition'])
            changes = {}
            workspace = definition.workspace
            if row['template_kind'] == 'builtin' and row['template_id'] == GENERAL_ASSISTANT_ID:
                if definition.title == '小通 · 通用助手':
                    changes['title'] = EXPERT_TEMPLATES[GENERAL_ASSISTANT_ID].title
                    db.execute('''UPDATE spaces SET title=? WHERE title=? AND id IN
                                  (SELECT space_id FROM expert_chats WHERE expert_id=?)''',
                               (changes['title'], definition.title, row['id']))
                changes['prompt'] = definition.prompt.replace('小通', '小时')
                changes['welcome_message'] = definition.welcome_message.replace('小通', '小时')
                if workspace and workspace.skills:
                    skills = [ExpertSkillFile(id=file.id, content=file.content.replace('小通', '小时'))
                              if isinstance(file, ExpertSkillFile) and file.id == 'gtime-assistant'
                              and not file.custom and not file.files and '小通' in file.content else file
                              for file in workspace.skills]
                    workspace = workspace.model_copy(update={'skills': skills})
            if workspace:
                changes['workspace'] = cls._link_expert_skills(db, row['owner'], workspace)
            updated = definition.model_copy(update=changes)
            if updated != definition:
                db.execute('UPDATE expert_profiles SET definition=? WHERE id=?', (updated.model_dump_json(), row['id']))
        db.execute('''UPDATE space_collaboration SET settings=json_remove(settings,'$.skill_ids')
                      WHERE json_type(settings,'$.skill_ids') IS NOT NULL''')
        db.execute('INSERT INTO workspace_migrations(name) VALUES (?)', (migration,))

    def close(self):
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    @staticmethod
    def owned_space(db: sqlite3.Connection, owner: str, space_id: str) -> dict:
        row = db.execute(
            'SELECT id,title,created_at,updated_at FROM spaces WHERE id=? AND owner=?', (space_id, owner),
        ).fetchone()
        if row is None:
            raise WorkspaceError(404, '工作空间不存在')
        return dict(row)

    @staticmethod
    def file_list(db: sqlite3.Connection, space_id: str) -> list[dict]:
        return [dict(row) for row in db.execute(
            'SELECT path,length(content) AS size FROM files WHERE space_id=? ORDER BY path', (space_id,),
        )]

    def list_spaces(self, owner: str) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                '''SELECT s.id,s.title,s.created_at,s.updated_at FROM spaces s WHERE s.owner=?
                   AND (NOT EXISTS (SELECT 1 FROM expert_chats c WHERE c.space_id=s.id AND c.purpose='automation')
                        OR EXISTS (SELECT 1 FROM runs WHERE space_id=s.id)
                        OR EXISTS (SELECT 1 FROM files WHERE space_id=s.id))
                   ORDER BY s.updated_at DESC''', (owner,),
            )]

    def create_space(self, owner: str) -> dict:
        with self.connect(write=True) as db:
            expert = self._ensure_default_expert(db, owner)
            title = ExpertProfileDefinition.model_validate_json(expert['definition']).title
            return self.insert_expert_chat(db, owner, expert['id'], title)

    @staticmethod
    def _insert_space(db: sqlite3.Connection, owner: str, title: str) -> dict:
        space_id, now = uuid4().hex, timestamp()
        db.execute('INSERT INTO spaces(id,owner,title,created_at,updated_at) VALUES (?, ?, ?, ?, ?)',
                   (space_id, owner, title, now, now))
        return {'id': space_id, 'title': title, 'created_at': now, 'updated_at': now}

    def get_space(self, owner: str, space_id: str) -> dict:
        with self.connect() as db:
            space = self.owned_space(db, owner, space_id)
            if expert := self._chat_expert(db, space_id):
                definition = ExpertProfileDefinition.model_validate_json(expert['definition'])
                if expert['purpose'] == 'automation':
                    space['automation'] = True
                space['expert'] = {'id': expert['id'], 'archived': bool(expert['archived']), 'retired': bool(expert['retired']),
                                   **definition.model_dump(exclude={'prompt', 'workspace'})}
            runs = db.execute('SELECT * FROM runs WHERE space_id=? ORDER BY created_at DESC LIMIT 30', (space_id,))
            return {**space, 'runs': [public_run(row) for row in reversed(runs.fetchall())], 'files': self.file_list(db, space_id)}

    def require_space(self, owner: str, space_id: str):
        with self.connect() as db:
            self.owned_space(db, owner, space_id)

    def delete_space(self, owner: str, space_id: str):
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            if db.execute("SELECT 1 FROM runs WHERE space_id=? AND status='running'", (space_id,)).fetchone():
                raise WorkspaceError(409, '任务正在执行，请停止任务或等待完成后再删除')
            job = db.execute('SELECT id,expert_id,name FROM automation_jobs WHERE space_id=?', (space_id,)).fetchone()
            if job is not None:
                if db.execute("SELECT 1 FROM automation_executions WHERE job_id=? AND status='queued'", (job['id'],)).fetchone():
                    raise WorkspaceError(409, '定时任务正在排队，请等待执行完成后再删除')
                replacement = self.insert_expert_chat(db, owner, job['expert_id'], job['name'], purpose='automation')
                db.execute('UPDATE automation_jobs SET space_id=? WHERE id=?', (replacement['id'], job['id']))
                db.execute('''DELETE FROM automation_executions WHERE job_id=?
                              AND run_id IN (SELECT id FROM runs WHERE space_id=?)''', (job['id'], space_id))
            db.execute('DELETE FROM spaces WHERE id=? AND owner=?', (space_id, owner))

    @staticmethod
    def _owned_profile(db: sqlite3.Connection, owner: str, expert_id: str) -> sqlite3.Row:
        row = db.execute(PROFILE_SELECT + ' WHERE p.id=? AND p.owner=? AND p.archived=0', (expert_id, owner)).fetchone()
        if row is None:
            raise WorkspaceError(404, '专家不存在')
        return row

    @staticmethod
    def _ensure_default_expert(db: sqlite3.Connection, owner: str) -> sqlite3.Row:
        query = PROFILE_SELECT + ''' WHERE p.owner=? AND p.template_kind='builtin'
                                     AND p.template_id=? AND p.archived=0 AND p.retired=0'''
        args = (owner, GENERAL_ASSISTANT_ID)
        profile = db.execute(query, args).fetchone()
        if profile is None:
            definition = EXPERT_TEMPLATES[GENERAL_ASSISTANT_ID]
            db.execute('''INSERT INTO expert_profiles(id,owner,definition,template_kind,template_id,created_at)
                          VALUES (?, ?, ?, 'builtin', ?, ?)''',
                       (f'profile-{uuid4().hex}', owner, definition.model_dump_json(), GENERAL_ASSISTANT_ID, timestamp()))
            profile = db.execute(query, args).fetchone()
        return profile

    @staticmethod
    def _profile_data(row: sqlite3.Row, *, details: bool = False) -> dict:
        definition = ExpertProfileDefinition.model_validate_json(row['definition'])
        result = {
            'id': row['id'], 'template_kind': row['template_kind'], 'template_id': row['template_id'],
            'publication_id': row['publication_id'],
            **definition.model_dump(exclude=set() if details else {'workspace'}),
        }
        if details:
            result['tools'] = describe_tools(
                executes=definition.executes, has_subagents=bool(definition.workspace and definition.workspace.subagents),
                has_knowledge=bool(definition.workspace and definition.workspace.knowledge_base_ids), disabled=definition.tools_disabled,
            )
        return result

    def list_profiles(self, owner: str) -> list[dict]:
        with self.connect(write=True) as db:
            default = self._ensure_default_expert(db, owner)
            rows = db.execute(PROFILE_SELECT + ' WHERE p.owner=? AND p.archived=0 ORDER BY (p.id=?) DESC, p.created_at DESC',
                              (owner, default['id']))
            return [self._profile_data(row) for row in rows]

    def read_profile(self, owner: str, expert_id: str) -> dict:
        with self.connect() as db:
            profile = self._profile_data(self._owned_profile(db, owner, expert_id), details=True)
            for file in (profile.get('workspace') or {}).get('skills') or []:
                if 'package_id' in file:
                    row = self._owned_skill(db, owner, file['package_id'])
                    paths = db.execute('SELECT key FROM json_each(?) ORDER BY key', (row['files'],))
                    origin = BUILTIN_SKILLS.get(self._builtin_skill_id(row) or '')
                    file.update(title=row['title'], content=row['content'], file_paths=[path['key'] for path in paths],
                                reference_reason=origin.reference_reason if origin else '')
            return profile

    def _selectable_knowledge(self, db: sqlite3.Connection, owner: str, ids: set[str]) -> dict[str, tuple[str, str]]:
        bases = {base_id: (self.builtin_knowledge[base_id], '') for base_id in ids.intersection(self.builtin_knowledge)}
        personal = ids.difference(bases)
        if personal:
            rows = db.execute('''SELECT b.id,b.title,b.description FROM knowledge_bases b
                                 JOIN json_each(?) j ON j.value=b.id WHERE b.owner=?''',
                              (json.dumps(sorted(personal)), owner))
            bases.update((row['id'], (row['title'], row['description'])) for row in rows)
        return bases

    def _require_selectable_knowledge(self, db: sqlite3.Connection, owner: str, ids: set[str]):
        if ids and len(self._selectable_knowledge(db, owner, ids)) != len(ids):
            raise WorkspaceError(422, '部分知识库不存在或当前账号没有访问权限')

    def _insert_profile(self, db: sqlite3.Connection, owner: str, definition: ExpertProfileDefinition,
                        kind: str | None = None, template_id: str | None = None) -> dict:
        count = db.execute('SELECT count(*) FROM expert_profiles WHERE owner=? AND archived=0', (owner,)).fetchone()[0]
        if count >= MAX_EXPERT_PROFILES:
            raise WorkspaceError(409, f'每个账号最多创建 {MAX_EXPERT_PROFILES} 位专家')
        if definition.workspace:
            self._require_selectable_knowledge(db, owner, set(definition.workspace.knowledge_base_ids))
            definition = definition.model_copy(update={'workspace': self._link_expert_skills(db, owner, definition.workspace)})
        expert_id = f'profile-{uuid4().hex}'
        db.execute('''INSERT INTO expert_profiles(id,owner,definition,template_kind,template_id,created_at)
                      VALUES (?, ?, ?, ?, ?, ?)''',
                   (expert_id, owner, definition.model_dump_json(), kind, template_id, timestamp()))
        return self._profile_data(self._owned_profile(db, owner, expert_id))

    def save_profile(self, owner: str, definition: ExpertProfileDefinition, expert_id: str | None = None) -> dict:
        if expert_id is not None:
            return self.update_profile(owner, expert_id, definition.model_dump(exclude_unset=True))
        with self.connect(write=True) as db:
            return self._insert_profile(db, owner, definition)

    def update_profile(self, owner: str, expert_id: str, changes: dict, *, merge_workspace: bool = False) -> dict:
        with self.connect(write=True) as db:
            existing = self._owned_profile(db, owner, expert_id)
            previous = ExpertProfileDefinition.model_validate_json(existing['definition'])
            values = previous.model_dump()
            prior_ids = previous.workspace.knowledge_base_ids if previous.workspace else []
            if merge_workspace and 'workspace' in changes:
                changes = changes | {'workspace': (values['workspace'] or {}) | changes['workspace']}
            elif isinstance(changes.get('workspace'), dict) and 'knowledge_base_ids' not in changes['workspace']:
                changes = changes | {'workspace': {**changes['workspace'], 'knowledge_base_ids': prior_ids}}
            updated = ExpertProfileDefinition.model_validate(values | changes)
            if updated.workspace and 'workspace' in changes:
                self._require_selectable_knowledge(db, owner, set(updated.workspace.knowledge_base_ids) - set(prior_ids))
                updated = updated.model_copy(update={'workspace': self._link_expert_skills(db, owner, updated.workspace)})
            db.execute('UPDATE expert_profiles SET definition=? WHERE id=?', (updated.model_dump_json(), expert_id))
            return self._profile_data(self._owned_profile(db, owner, expert_id))

    def archive_profile(self, owner: str, expert_id: str):
        with self.connect(write=True) as db:
            profile = self._owned_profile(db, owner, expert_id)
            if profile['template_kind'] == 'builtin' and profile['template_id'] == GENERAL_ASSISTANT_ID:
                raise WorkspaceError(409, '默认通用助手用于新建空间，可在专家页编辑')
            db.execute('DELETE FROM published_experts WHERE expert_id=?', (expert_id,))
            db.execute('UPDATE expert_profiles SET archived=1 WHERE id=?', (expert_id,))
            db.execute('UPDATE automation_jobs SET enabled=0, next_run_at=NULL, updated_at=? WHERE expert_id=?',
                       (timestamp(), expert_id))
            db.execute('''UPDATE automation_executions SET status='canceled', error='专家已归档'
                          WHERE status='queued' AND job_id IN (SELECT id FROM automation_jobs WHERE expert_id=?)''',
                       (expert_id,))

    @staticmethod
    def _chat_expert(db: sqlite3.Connection, space_id: str) -> sqlite3.Row | None:
        return db.execute('''SELECT p.id,p.owner,p.definition,p.archived,p.retired,c.purpose FROM expert_chats c
                             JOIN spaces s ON s.id=c.space_id
                             JOIN expert_profiles p ON p.id=c.expert_id AND p.owner=s.owner
                             WHERE c.space_id=?''', (space_id,)).fetchone()

    def _chat_resources(self, db: sqlite3.Connection, owner: str, expert: sqlite3.Row | None) -> list[dict]:
        if expert is None or expert['retired']:
            return []
        workspace = ExpertProfileDefinition.model_validate_json(expert['definition']).workspace
        if workspace is None:
            return []

        skills = workspace.skills or []
        package_ids = [file.package_id for file in skills if isinstance(file, ExpertSkillReference)]
        packages = {}
        if package_ids:
            rows = db.execute('''SELECT s.id,s.name,s.title,s.description,s.source_id FROM account_skills s
                                 JOIN json_each(?) j ON j.value=s.id WHERE s.owner=?''', (json.dumps(package_ids), owner))
            packages = {row['id']: row for row in rows}
        resources = []
        for file in skills:
            if isinstance(file, ExpertSkillReference):
                package = packages.get(file.package_id)
                if package is None or package['name'] != file.id:
                    continue
                origin = BUILTIN_SKILLS.get(self._builtin_skill_id(package) or '')
                if origin and origin.reference_reason:
                    continue
                title, description = package['title'], package['description']
            else:
                if file.reference_reason:
                    continue
                title, description = file.title, file.skill.description
            resources.append({'kind': 'skill', 'id': file.id, 'title': title, 'description': description})

        kb_ids = workspace.knowledge_base_ids
        knowledge = self._selectable_knowledge(db, owner, set(kb_ids))
        for base_id in kb_ids:
            if base_id in knowledge:
                title, description = knowledge[base_id]
                resources.append({'kind': 'knowledge', 'id': base_id, 'title': title, 'description': description})
        for file in workspace.subagents:
            title, description, _ = file.manifest
            resources.append({'kind': 'subagent', 'id': file.id, 'title': title, 'description': description})
        return resources

    def chat_resources(self, owner: str, space_id: str) -> list[dict]:
        with self.connect() as db:
            self.owned_space(db, owner, space_id)
            return self._chat_resources(db, owner, self._chat_expert(db, space_id))

    def open_expert_chat(self, owner: str, expert_id: str, *, fresh: bool = False) -> dict:
        with self.connect(write=True) as db:
            profile = self._owned_profile(db, owner, expert_id)
            if not fresh:
                latest = db.execute('''SELECT s.id,s.title,s.created_at,s.updated_at FROM expert_chats c
                                       JOIN spaces s ON s.id=c.space_id
                                       WHERE c.expert_id=? AND s.owner=? AND c.purpose='chat'
                                       ORDER BY s.updated_at DESC LIMIT 1''',
                                    (expert_id, owner)).fetchone()
                if latest is not None:
                    return dict(latest)
            title = ExpertProfileDefinition.model_validate_json(profile['definition']).title
            return self.insert_expert_chat(db, owner, expert_id, title)

    def insert_expert_chat(self, db: sqlite3.Connection, owner: str, expert_id: str, title: str,
                           *, purpose: str = 'chat') -> dict:
        space = self._insert_space(db, owner, title)
        db.execute('INSERT INTO expert_chats(space_id,expert_id,purpose) VALUES (?, ?, ?)', (space['id'], expert_id, purpose))
        return space

    @staticmethod
    def _publication(db: sqlite3.Connection, publication_id: str) -> sqlite3.Row:
        row = db.execute('''SELECT * FROM published_experts WHERE id=?
                            AND expert_id IN (SELECT id FROM expert_profiles WHERE retired=0)''', (publication_id,)).fetchone()
        if row is None:
            raise WorkspaceError(404, '专家模板已下架或不存在')
        return row

    @staticmethod
    def _publication_data(row: sqlite3.Row, *, details: bool = False) -> dict:
        definition = ExpertProfileDefinition.model_validate_json(row['definition'])
        return {
            'id': row['id'], 'publisher': row['publisher'], 'updated_at': row['updated_at'],
            **definition.model_dump(exclude=set() if details else {'prompt', 'welcome_message', 'quick_prompts', 'workspace'}),
        }

    def list_publications(self, query: str, offset: int) -> dict:
        with self.connect() as db:
            rows = db.execute('''SELECT * FROM published_experts
                                 WHERE instr(lower(title || ' ' || description || ' ' || publisher), ?) > 0
                                 AND expert_id IN (SELECT id FROM expert_profiles WHERE retired=0)
                                 ORDER BY updated_at DESC, id LIMIT ? OFFSET ?''',
                              (query.strip().lower(), MARKET_PAGE_SIZE + 1, offset)).fetchall()
            return {'items': [self._publication_data(row) for row in rows[:MARKET_PAGE_SIZE]],
                    'has_more': len(rows) > MARKET_PAGE_SIZE}

    def read_publication(self, publication_id: str) -> dict:
        with self.connect() as db:
            return self._publication_data(self._publication(db, publication_id), details=True)

    def publish_profile(self, owner: str, expert_id: str, publisher: str) -> dict:
        with self.connect(write=True) as db:
            profile = self._owned_profile(db, owner, expert_id)
            definition = ExpertProfileDefinition.model_validate_json(profile['definition'])
            if definition.workspace:
                workspace = self._resolve_expert_skills(db, owner, definition.workspace)
                definition = definition.model_copy(update={'workspace': workspace.model_copy(update={'knowledge_base_ids': []})})
            publication_id = profile['publication_id'] or uuid4().hex
            now = timestamp()
            db.execute('''INSERT INTO published_experts(id,expert_id,title,description,definition,publisher,updated_at,published_at)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                          ON CONFLICT(expert_id) DO UPDATE SET title=excluded.title, description=excluded.description,
                            definition=excluded.definition, publisher=excluded.publisher, updated_at=excluded.updated_at''',
                       (publication_id, expert_id, definition.title, definition.description,
                         definition.model_dump_json(), publisher, now, now))
            return self._profile_data(self._owned_profile(db, owner, expert_id))

    def unpublish_profile(self, owner: str, expert_id: str) -> dict:
        with self.connect(write=True) as db:
            self._owned_profile(db, owner, expert_id)
            db.execute('DELETE FROM published_experts WHERE expert_id=?', (expert_id,))
            return self._profile_data(self._owned_profile(db, owner, expert_id))

    def install_profile(self, owner: str, kind: str, template_id: str, overrides: dict) -> dict:
        with self.connect(write=True) as db:
            installed = db.execute(PROFILE_SELECT + ''' WHERE p.owner=? AND p.template_kind=?
                                   AND p.template_id=? AND p.archived=0''', (owner, kind, template_id)).fetchone()
            if installed is not None:
                return self._profile_data(installed)
            if kind == 'builtin':
                definition = EXPERT_TEMPLATES.get(template_id)
                if definition is None:
                    raise WorkspaceError(404, '内置专家模板不存在')
            else:
                row = self._publication(db, template_id)
                definition = ExpertProfileDefinition.model_validate_json(row['definition'])
            overrides = {'executes': kind == 'builtin' and definition.executes, **overrides}
            copy = ExpertProfileDefinition.model_validate(definition.model_dump() | overrides)
            return self._insert_profile(db, owner, copy, kind, template_id)

    @staticmethod
    def _catalog(db: sqlite3.Connection, space_id: str) -> WorkspaceCatalog:
        record = db.execute('SELECT settings FROM space_collaboration WHERE space_id=?', (space_id,)).fetchone()
        settings = CollaborationSettings.model_validate_json(record['settings']) if record else CollaborationSettings()
        rows = db.execute('SELECT id,title,description,prompt,executes FROM space_experts WHERE space_id=? ORDER BY title,id', (space_id,))
        custom_experts = {
            row['id']: Expert(row['id'], row['title'], row['description'], row['prompt'], bool(row['executes']), custom=True)
            for row in rows
        }
        profiles = db.execute('''SELECT id,definition FROM expert_profiles
                                 WHERE owner=(SELECT owner FROM spaces WHERE id=?) AND archived=0
                                 ORDER BY created_at DESC''', (space_id,))
        experts = custom_experts
        for profile in profiles:
            definition = ExpertProfileDefinition.model_validate_json(profile['definition'])
            experts[profile['id']] = definition.as_expert(profile['id'])
        selected = [expert_id for expert_id in settings.expert_ids if expert_id in experts]
        mode = 'auto' if settings.mode == 'team' and not selected else settings.mode
        settings = settings.model_copy(update={'mode': mode, 'expert_ids': selected})
        return WorkspaceCatalog(settings, experts)

    def load_catalog(self, space_id: str) -> WorkspaceCatalog:
        with self.connect() as db:
            return self._catalog(db, space_id)

    def load_run_configuration(self, space_id: str) -> tuple[WorkspaceCatalog, Expert | None]:
        with self.connect() as db:
            catalog = self._catalog(db, space_id)
            if row := self._chat_expert(db, space_id):
                definition = ExpertProfileDefinition.model_validate_json(row['definition'])
                if definition.workspace:
                    definition = definition.model_copy(update={
                        'workspace': self._resolve_expert_skills(db, row['owner'], definition.workspace),
                    })
                return catalog, definition.as_expert(row['id'])
            if catalog.settings.mode != 'solo' and catalog.settings.expert_ids:
                owner = db.execute('SELECT owner FROM spaces WHERE id=?', (space_id,)).fetchone()['owner']
                for expert_id in catalog.settings.expert_ids:
                    expert = catalog.experts[expert_id]
                    if expert.workspace:
                        catalog.experts[expert_id] = replace(
                            expert, workspace=self._resolve_expert_skills(db, owner, expert.workspace),
                        )
            return catalog, None

    def get_collaboration(self, owner: str, space_id: str) -> dict:
        with self.connect() as db:
            self.owned_space(db, owner, space_id)
            return self._catalog(db, space_id).public()

    @staticmethod
    def _require_configuration_idle(db: sqlite3.Connection, space_id: str):
        if db.execute("SELECT 1 FROM runs WHERE space_id=? AND status='running'", (space_id,)).fetchone():
            raise WorkspaceError(409, '任务执行期间无法更改协作设置')

    @staticmethod
    def _write_collaboration(db: sqlite3.Connection, space_id: str, settings: CollaborationSettings):
        db.execute('''INSERT INTO space_collaboration(space_id, settings) VALUES (?, ?)
                      ON CONFLICT(space_id) DO UPDATE SET settings=excluded.settings''',
                   (space_id, settings.model_dump_json()))

    def save_collaboration(self, owner: str, space_id: str, settings: CollaborationSettings) -> dict:
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            self._require_configuration_idle(db, space_id)
            catalog = self._catalog(db, space_id)
            if not set(settings.expert_ids) <= catalog.experts.keys():
                raise WorkspaceError(400, '所选专家不存在')
            if settings.mode == 'team' and not settings.expert_ids:
                raise WorkspaceError(400, '专家协作模式至少需要选择一位专家')
            settings = settings.model_copy(update={'expert_ids': list(dict.fromkeys(settings.expert_ids))})
            self._write_collaboration(db, space_id, settings)
            return WorkspaceCatalog(settings, catalog.experts).public()

    def save_expert(self, owner: str, space_id: str, definition: ExpertDefinition, expert_id: str | None = None) -> dict:
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            self._require_configuration_idle(db, space_id)
            values = definition.title, definition.description, definition.prompt, definition.executes
            if expert_id:
                row = db.execute('''UPDATE space_experts SET title=?, description=?, prompt=?, executes=?
                                    WHERE space_id=? AND id=?''', (*values, space_id, expert_id))
                if not row.rowcount:
                    raise WorkspaceError(404, '自定义专家不存在')
            else:
                count = db.execute('SELECT count(*) FROM space_experts WHERE space_id=?', (space_id,)).fetchone()[0]
                if count >= MAX_CUSTOM_EXPERTS:
                    raise WorkspaceError(409, f'每个空间最多创建 {MAX_CUSTOM_EXPERTS} 位自定义专家')
                expert_id = f'expert-{uuid4().hex[:12]}'
                db.execute('INSERT INTO space_experts VALUES (?, ?, ?, ?, ?, ?)', (space_id, expert_id, *values))
            return Expert(expert_id, *values, custom=True).summary()

    def remove_expert(self, owner: str, space_id: str, expert_id: str):
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            self._require_configuration_idle(db, space_id)
            catalog = self._catalog(db, space_id)
            if not db.execute('DELETE FROM space_experts WHERE space_id=? AND id=?', (space_id, expert_id)).rowcount:
                raise WorkspaceError(404, '自定义专家不存在')
            if expert_id in catalog.settings.expert_ids:
                settings = catalog.settings
                selected = [expert for expert in settings.expert_ids if expert != expert_id]
                if not selected and settings.mode == 'team':
                    raise WorkspaceError(409, '请先选择另一位专家，或将执行方式改为自动或独立执行')
                self._write_collaboration(db, space_id, settings.model_copy(update={'expert_ids': selected}))

    @staticmethod
    def _builtin_skill_id(row: sqlite3.Row) -> str | None:
        source = (row['source_id'] or '') if 'source_id' in row.keys() else ''
        return source.removeprefix(BUILTIN_SKILL_SOURCE) if source.startswith(BUILTIN_SKILL_SOURCE) else None

    @classmethod
    def _stored_skill(cls, row: sqlite3.Row) -> Skill:
        origin = BUILTIN_SKILLS.get(cls._builtin_skill_id(row) or '')
        operations = origin.original_dir / HTTP_OPERATIONS_FILE if origin and origin.original_dir is not None else None
        return Skill(row['name'], row['title'], row['description'], row['content'], custom=True, files=json.loads(row['files']),
                     reference_reason=origin.reference_reason if origin else '', platform_operations=operations)

    @staticmethod
    def _owned_skill(db: sqlite3.Connection, owner: str, package_id: str) -> sqlite3.Row:
        row = db.execute('SELECT * FROM account_skills WHERE owner=? AND id=?', (owner, package_id)).fetchone()
        if row is None:
            raise WorkspaceError(404, '技能包不存在')
        return row

    @staticmethod
    def _encoded_skill(skill: Skill) -> tuple[str, str]:
        files = json.dumps(skill.files, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        digest = sha256(f'{skill.content}\0{files}'.encode('utf-8')).hexdigest()
        return files, digest

    @classmethod
    def _insert_account_skill(cls, db: sqlite3.Connection, owner: str, skill: Skill, *, source_id: str | None = None) -> str:
        files, digest = cls._encoded_skill(skill)
        if source_id is None:
            existing = db.execute('''SELECT id FROM account_skills WHERE owner=? AND digest=?
                                     ORDER BY source_id IS NOT NULL, id LIMIT 1''', (owner, digest)).fetchone()
            if existing:
                return existing['id']
        package_id = uuid4().hex
        db.execute('''INSERT INTO account_skills(id,owner,name,title,description,content,files,digest,source_id,updated_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?)''', (package_id, owner, skill.id, skill.title, skill.description,
                                                       skill.content, files, digest, source_id, timestamp()))
        return package_id

    @classmethod
    def _link_expert_skills(cls, db: sqlite3.Connection, owner: str, workspace: ExpertWorkspace) -> ExpertWorkspace:
        if not workspace.skills:
            return workspace
        skills = []
        for file in workspace.skills:
            if isinstance(file, ExpertSkillReference):
                row = cls._owned_skill(db, owner, file.package_id)
                if row['name'] != file.id:
                    raise WorkspaceError(400, '技能名称与所选技能包不一致')
            elif file.custom or file.files or file.id not in BUILTIN_SKILLS:
                package_id = cls._insert_account_skill(db, owner, file.skill)
                file = ExpertSkillReference(id=file.id, package_id=package_id)
            skills.append(file)
        return workspace.model_copy(update={'skills': skills})

    @classmethod
    def _resolve_expert_skills(cls, db: sqlite3.Connection, owner: str, workspace: ExpertWorkspace) -> ExpertWorkspace:
        if not workspace.skills:
            return workspace
        return workspace.model_copy(update={'skills': [
            ExpertSkillFile.from_skill(cls._stored_skill(cls._owned_skill(db, owner, file.package_id)))
            if isinstance(file, ExpertSkillReference) else file for file in workspace.skills
        ]})

    @staticmethod
    def _skill_metadata(row: sqlite3.Row) -> dict:
        return Skill(row['name'], row['title'], row['description'], '', custom=True).summary()

    @classmethod
    def _library_item(cls, row: sqlite3.Row) -> dict:
        builtin_id = cls._builtin_skill_id(row)
        origin = BUILTIN_SKILLS.get(builtin_id or '')
        summary = cls._skill_metadata(row)
        if origin and origin.reference_reason:
            summary['availability'] = 'reference'
        return {**summary, 'package_id': row['id'], 'publication_id': row['publication_id'],
                'builtin_id': builtin_id, 'source_id': None if builtin_id else row['source_id'], 'updated_at': row['updated_at']}

    def list_account_skills(self, owner: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.owner=? ORDER BY s.updated_at DESC,s.id', (owner,))
            return [self._library_item(row) for row in rows]

    def read_account_skill(self, owner: str, package_id: str) -> Skill:
        with self.connect() as db:
            return self._stored_skill(self._owned_skill(db, owner, package_id))

    def list_account_skill_files(self, owner: str, package_id: str) -> list[str]:
        with self.connect() as db:
            row = self._owned_skill(db, owner, package_id)
            return ['SKILL.md', *sorted(json.loads(row['files']))]

    @staticmethod
    def _skill_asset(files: dict[str, str], path: str) -> bytes:
        if path not in files:
            raise WorkspaceError(404, '技能包中没有此文件')
        return b64decode(files[path])

    def read_account_skill_file(self, owner: str, package_id: str, path: str) -> bytes:
        with self.connect() as db:
            row = self._owned_skill(db, owner, package_id)
            if path == 'SKILL.md':
                return row['content'].encode('utf-8')
            return self._skill_asset(json.loads(row['files']), path)

    @staticmethod
    def _check_skill_package_size(skill: Skill):
        size = len(skill.content.encode('utf-8')) + sum(len(b64decode(data)) for data in skill.files.values())
        if size > MAX_SKILL_PACKAGE_BYTES:
            raise WorkspaceError(413, PACKAGE_TOO_LARGE)

    @classmethod
    def _update_account_skill(cls, db: sqlite3.Connection, package_id: str, skill: Skill):
        cls._check_skill_package_size(skill)
        files, digest = cls._encoded_skill(skill)
        db.execute('''UPDATE account_skills SET title=?,description=?,content=?,files=?,digest=?,updated_at=?
                      WHERE id=?''', (skill.title, skill.description, skill.content, files, digest, timestamp(), package_id))

    @staticmethod
    def _require_available_skill_name(db: sqlite3.Connection, owner: str, name: str):
        if db.execute('SELECT 1 FROM account_skills WHERE owner=? AND name=? LIMIT 1', (owner, name)).fetchone():
            raise WorkspaceError(409, f'「我的技能」中已有 name 为 {name} 的技能，请打开原卡片编辑。')

    def save_account_skill(self, owner: str, skill: Skill, package_id: str | None = None, *, keep_files: bool = False) -> dict:
        with self.connect(write=True) as db:
            if package_id is None:
                self._require_available_skill_name(db, owner, skill.id)
                self._check_skill_package_size(skill)
                package_id = self._insert_account_skill(db, owner, skill)
            else:
                previous = self._owned_skill(db, owner, package_id)
                if previous['name'] != skill.id:
                    raise WorkspaceError(400, '更新时请保留 SKILL.md 的 name')
                if keep_files:
                    skill = replace(skill, files=json.loads(previous['files']))
                self._update_account_skill(db, package_id, skill)
            return self._library_item(db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.id=?', (package_id,)).fetchone())

    def install_builtin_skill(self, owner: str, skill_id: str) -> dict:
        original = BUILTIN_SKILLS.get(skill_id)
        if original is None:
            raise WorkspaceError(404, '内置技能不存在')
        source_id = BUILTIN_SKILL_SOURCE + skill_id
        with self.connect(write=True) as db:
            existing = db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.owner=? AND s.source_id=?', (owner, source_id)).fetchone()
            if existing:
                return self._library_item(existing)
            self._require_available_skill_name(db, owner, skill_id)
            try:
                copy = original.editable_copy()
            except OSError as exc:
                raise WorkspaceError(503, '内置技能包暂时无法读取') from exc
            except ValueError as exc:
                raise WorkspaceError(400, str(exc)) from exc
            self._check_skill_package_size(copy)
            package_id = self._insert_account_skill(db, owner, copy, source_id=source_id)
            return self._library_item(db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.id=?', (package_id,)).fetchone())

    def save_account_skill_asset(self, owner: str, package_id: str, path: str, data: bytes) -> dict:
        with self.connect(write=True) as db:
            skill = self._stored_skill(self._owned_skill(db, owner, package_id))
            if skill_file_text(self._skill_asset(skill.files, path)) is None:
                raise WorkspaceError(415, '此文件需使用 UTF-8 文本编码才能在线编辑')
            skill.files[path] = b64encode(data).decode('ascii')
            self._update_account_skill(db, package_id, skill)
            return self._library_item(db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.id=?', (package_id,)).fetchone())

    def delete_account_skill(self, owner: str, package_id: str):
        with self.connect(write=True) as db:
            self._owned_skill(db, owner, package_id)
            attached = db.execute('''SELECT p.id,p.definition FROM expert_profiles p WHERE p.owner=? AND EXISTS (
                        SELECT 1 FROM json_each(p.definition,'$.workspace.skills') file
                        WHERE json_extract(file.value,'$.package_id')=?)''', (owner, package_id)).fetchall()
            for row in attached:
                definition = ExpertProfileDefinition.model_validate_json(row['definition'])
                skills = [file for file in definition.workspace.skills
                          if not isinstance(file, ExpertSkillReference) or file.package_id != package_id]
                workspace = definition.workspace.model_copy(update={'skills': skills})
                updated = definition.model_copy(update={'workspace': workspace})
                db.execute('UPDATE expert_profiles SET definition=? WHERE id=?', (updated.model_dump_json(), row['id']))
            db.execute('DELETE FROM account_skills WHERE id=?', (package_id,))

    @staticmethod
    def _published_skill(db: sqlite3.Connection, publication_id: str) -> sqlite3.Row:
        row = db.execute('SELECT * FROM published_skills WHERE id=?', (publication_id,)).fetchone()
        if row is None:
            raise WorkspaceError(404, '技能已下架或不存在')
        return row

    def list_skill_market(self, owner: str, query: str, offset: int) -> dict:
        with self.connect() as db:
            rows = db.execute('''SELECT p.id,p.name,p.title,p.description,p.publisher,p.updated_at,
                                        EXISTS(SELECT 1 FROM account_skills s WHERE s.owner=?
                                               AND (s.source_id=p.id OR s.id=p.library_id)) AS installed
                                  FROM published_skills p
                                  WHERE instr(lower(p.title || ' ' || p.name || ' ' || p.description || ' ' || p.publisher), ?) > 0
                                  ORDER BY p.updated_at DESC,p.id LIMIT ? OFFSET ?''',
                              (owner, query.strip().lower(), MARKET_PAGE_SIZE + 1, offset)).fetchall()
            items = [{**self._skill_metadata(row), 'publication_id': row['id'], 'publisher': row['publisher'],
                      'installed': bool(row['installed'])} for row in rows[:MARKET_PAGE_SIZE]]
            return {'items': items, 'has_more': len(rows) > MARKET_PAGE_SIZE}

    def read_market_skill(self, publication_id: str) -> Skill:
        with self.connect() as db:
            return self._stored_skill(self._published_skill(db, publication_id))

    def publish_account_skill(self, owner: str, package_id: str, publisher: str) -> dict:
        with self.connect(write=True) as db:
            skill = self._owned_skill(db, owner, package_id)
            now = timestamp()
            db.execute('''INSERT INTO published_skills(id,library_id,name,title,description,content,files,publisher,updated_at,published_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(library_id) DO UPDATE SET
                          title=excluded.title,description=excluded.description,content=excluded.content,files=excluded.files,
                          publisher=excluded.publisher,updated_at=excluded.updated_at''',
                       (uuid4().hex, package_id, skill['name'], skill['title'], skill['description'], skill['content'],
                        skill['files'], publisher, now, now))
            return self._library_item(db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.id=?', (package_id,)).fetchone())

    def unpublish_account_skill(self, owner: str, package_id: str) -> dict:
        with self.connect(write=True) as db:
            self._owned_skill(db, owner, package_id)
            db.execute('DELETE FROM published_skills WHERE library_id=?', (package_id,))
            return self._library_item(db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.id=?', (package_id,)).fetchone())

    def install_market_skill(self, owner: str, publication_id: str) -> dict:
        with self.connect(write=True) as db:
            published = self._published_skill(db, publication_id)
            existing = db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.owner=? AND (s.id=? OR s.source_id=?)',
                                  (owner, published['library_id'], publication_id)).fetchone()
            if existing:
                return self._library_item(existing)
            package_id = self._insert_account_skill(db, owner, self._stored_skill(published), source_id=publication_id)
            return self._library_item(db.execute(ACCOUNT_SKILL_METADATA + ' WHERE s.id=?', (package_id,)).fetchone())

    def add_input(self, owner: str, space_id: str, path: str, data: bytes) -> dict:
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            active = db.execute("SELECT progress FROM runs WHERE space_id=? AND status='running'", (space_id,)).fetchone()
            if active and not json.loads(active['progress']).get('question'):
                raise WorkspaceError(409, '请等待任务提问或结束后上传文件')
            files = self.file_list(db, space_id)
            if any(entry['path'] == path or entry['path'].startswith(path + '/') or path.startswith(entry['path'] + '/') for entry in files):
                raise WorkspaceError(409, '文件名已存在，请改名后上传')
            if len(files) >= MAX_FILES:
                raise WorkspaceError(413, '已达到工作区文件数量上限')
            db.execute('INSERT INTO files VALUES (?, ?, ?)', (space_id, path, data))
            return {'path': path, 'size': len(data)}

    def read_file(self, owner: str, space_id: str, path: str, *, limit: int | None = None) -> bytes:
        with self.connect() as db:
            self.owned_space(db, owner, space_id)
            row = db.execute(
                '''SELECT CASE WHEN ? IS NULL THEN content ELSE substr(content, 1, ?) END
                   FROM files WHERE space_id=? AND path=?''',
                (limit, limit, space_id, path),
            ).fetchone()
            if row is None:
                raise WorkspaceError(404, '文件不存在')
            return row[0]

    def start_run(self, owner: str, space_id: str, query: str, attachments: tuple[str, ...] = (),
                  *, automation_execution_id: str | None = None, resources: tuple[ChatResourceRef, ...] = ()) -> dict:
        run_id, now = uuid4().hex, timestamp()
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            expert = self._chat_expert(db, space_id)
            if expert is not None and expert['retired']:
                raise WorkspaceError(409, '此专家已归档。可在「我的专家」打开通用助手的新对话。')
            if automation_execution_id:
                scheduled = db.execute('''SELECT j.prompt FROM automation_executions e
                                          JOIN automation_jobs j ON j.id=e.job_id
                                          JOIN expert_profiles p ON p.id=j.expert_id AND p.owner=j.owner
                                          WHERE e.id=? AND j.owner=? AND j.space_id=? AND e.status='queued'
                                          AND j.task_type='agent' AND p.archived=0 AND p.retired=0''',
                                       (automation_execution_id, owner, space_id)).fetchone()
                if scheduled is None:
                    raise WorkspaceError(409, '这次自动化运行已处理或取消')
                query = scheduled['prompt']
            active = db.execute("SELECT space_id FROM runs WHERE status='running'").fetchall()
            if any(row['space_id'] == space_id for row in active):
                raise WorkspaceBusyError(409, '这个空间已有任务在执行')
            if len(active) >= 2:
                raise WorkspaceBusyError(429, '执行资源暂时已满，请稍后重试')
            if attachments:
                paths = {row['path'] for row in db.execute('SELECT path FROM files WHERE space_id=?', (space_id,))}
                if not paths.issuperset(attachments):
                    raise WorkspaceError(404, '当前空间中的图片附件不存在')
            selected = []
            if resources:
                available = {(item['kind'], item['id']): item['title'] for item in self._chat_resources(db, owner, expert)}
                requested = dict.fromkeys((item.kind, item.id) for item in resources)
                if not available.keys() >= requested.keys():
                    raise WorkspaceError(422, '部分资源已失效，请在对话里移除后重新选择')
                selected = [{'kind': kind, 'id': resource_id, 'title': available[kind, resource_id]}
                            for kind, resource_id in requested]
            if not db.execute('''SELECT 1 FROM runs WHERE space_id=? UNION ALL
                                 SELECT 1 FROM expert_chats WHERE space_id=? AND purpose='automation' LIMIT 1''',
                              (space_id, space_id)).fetchone():
                title = ' '.join(query.split())[:48]
                db.execute('UPDATE spaces SET title=? WHERE id=?', (title, space_id))
            db.execute('''INSERT INTO runs(id,space_id,query,status,created_at,attachments,resources)
                          VALUES (?,?,?,'running',?,?,?)''',
                       (run_id, space_id, query, now, json.dumps(attachments, ensure_ascii=False),
                        json.dumps(selected, ensure_ascii=False)))
            if automation_execution_id:
                db.execute("UPDATE automation_executions SET status='dispatched', run_id=? WHERE id=?",
                           (run_id, automation_execution_id))
            db.execute('UPDATE spaces SET updated_at=? WHERE id=?', (now, space_id))
            return self._run(db, space_id, run_id)

    @staticmethod
    def _run(db: sqlite3.Connection, space_id: str, run_id: str) -> dict:
        row = db.execute('SELECT * FROM runs WHERE space_id=? AND id=?', (space_id, run_id)).fetchone()
        if row is None:
            raise WorkspaceError(404, '任务不存在')
        return public_run(row)

    def get_run(self, owner: str, space_id: str, run_id: str) -> dict:
        with self.connect() as db:
            self.owned_space(db, owner, space_id)
            return self._run(db, space_id, run_id)

    def load_inputs(self, space_id: str, *, include_history: bool = True) -> tuple[list[dict], dict[str, bytes]]:
        with self.connect() as db:
            files = dict(db.execute('SELECT path,content FROM files WHERE space_id=?', (space_id,)))
            if not include_history:
                return [], files
            history = db.execute(
                "SELECT query,answer,error,status,attachments,progress FROM runs WHERE space_id=? AND status!='running' ORDER BY created_at DESC LIMIT 6",
                (space_id,),
            ).fetchall()
            turns = []
            for row in reversed(history):
                answer = row['answer']
                if has_unparsed_tool_call(answer):
                    answer = UNPARSED_TOOL_CALL
                elif row['status'] == 'partial' and row['error']:
                    answer = f"{row['error']}\n\n{answer}"
                elif row['status'] in ('stopped', 'failed'):
                    status = '这轮任务已停止。' if row['status'] == 'stopped' else '这轮任务未完成。'
                    steps = json.loads(row['progress']).get('steps', [])[-8:]
                    done = [f"{step.get('tool', '')} {step.get('target', '')}".strip()
                            for step in steps if step.get('state') == 'completed']
                    history_note = f"已返回的工具包括 {'、'.join(done)}。" if done else ''
                    answer = '\n'.join(part for part in (status, row['error'], history_note, answer) if part)
                turn = {'query': row['query'], 'answer': answer}
                if attachments := json.loads(row['attachments']):
                    turn['attachments'] = attachments
                turns.append(turn)
            return turns, files

    def progress(self, run_id: str, progress: dict):
        with self.connect(write=True) as db:
            db.execute("UPDATE runs SET progress=? WHERE id=? AND status='running'", (json.dumps(progress, ensure_ascii=False), run_id))

    @staticmethod
    def _replace_files(db: sqlite3.Connection, space_id: str, files: dict[str, bytes]):
        db.execute('DELETE FROM files WHERE space_id=?', (space_id,))
        db.executemany('INSERT INTO files VALUES (?, ?, ?)', ((space_id, path, data) for path, data in files.items()))

    def pause_run(self, space_id: str, run_id: str, progress: dict, files: dict[str, bytes] | None):
        with self.connect(write=True) as db:
            result = db.execute("UPDATE runs SET progress=? WHERE id=? AND space_id=? AND status='running'",
                                (json.dumps(progress, ensure_ascii=False), run_id, space_id))
            if result.rowcount and files is not None:
                self._replace_files(db, space_id, files)

    def resume_inputs(self, space_id: str, run_id: str, progress: dict) -> dict[str, bytes]:
        with self.connect(write=True) as db:
            # Close the upload window before reading the files to stage on resume.
            db.execute("UPDATE runs SET progress=? WHERE id=? AND space_id=? AND status='running'",
                       (json.dumps(progress, ensure_ascii=False), run_id, space_id))
            return dict(db.execute('SELECT path,content FROM files WHERE space_id=?', (space_id,)))

    def finish(self, space_id: str, run_id: str, status: str, answer: str, error: str | None, progress: dict, files: dict[str, bytes] | None):
        with self.connect(write=True) as db:
            result = db.execute(
                "UPDATE runs SET status=?,answer=?,error=?,progress=? WHERE id=? AND space_id=? AND status='running'",
                (status, answer, error, json.dumps(progress, ensure_ascii=False), run_id, space_id),
            )
            if result.rowcount and files is not None:
                self._replace_files(db, space_id, files)

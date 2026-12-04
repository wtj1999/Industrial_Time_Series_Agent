"""Owner-scoped conversations and committed workspace files."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from threading import Lock
from uuid import uuid4

from .catalog import (
    BUILTIN_SKILLS, EXPERT_TEMPLATES, GENERAL_ASSISTANT_ID, MAX_CUSTOM_EXPERTS, MAX_CUSTOM_SKILLS, MAX_EXPERT_PROFILES,
    CollaborationSettings, Expert, ExpertDefinition, ExpertProfileDefinition, Skill, WorkspaceCatalog,
)
from .model_output import UNPARSED_TOOL_CALL, has_unparsed_tool_call
from .sandbox_runtime import MAX_FILES
from .tool_settings import describe_tools

STORAGE_UNAVAILABLE = '工作空间存储暂时无法读写，请稍后重试'
MARKET_PAGE_SIZE = 24
PROFILE_SELECT = '''SELECT p.*, m.id AS publication_id FROM expert_profiles p
                    LEFT JOIN published_experts m ON m.expert_id=p.id'''


class WorkspaceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def public_run(row: sqlite3.Row) -> dict:
    run = {**dict(row), 'progress': json.loads(row['progress']), 'attachments': json.loads(row['attachments'])}
    if run['status'] == 'completed' and has_unparsed_tool_call(run['answer']):
        run.update(status='partial', answer='', error=f'{UNPARSED_TOOL_CALL} 可在文件列表查看已保存的产物。')
    if run['status'] != 'running':
        run['progress'].pop('question', None)
        for delegation in run['progress'].get('delegations') or []:
            if delegation['state'] in ('queued', 'running'):
                delegation['state'] = 'stopped' if run['status'] == 'stopped' else 'failed'
    return run


class WorkspaceStore:
    def __init__(self, path: Path):
        self.path = path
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
                    created_at TEXT NOT NULL, attachments TEXT NOT NULL DEFAULT '[]'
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
                    expert_id TEXT NOT NULL REFERENCES expert_profiles(id)
                );
                CREATE INDEX IF NOT EXISTS expert_chat_spaces ON expert_chats(expert_id);
                CREATE TABLE IF NOT EXISTS published_experts (
                    id TEXT PRIMARY KEY, expert_id TEXT NOT NULL UNIQUE REFERENCES expert_profiles(id),
                    title TEXT NOT NULL, description TEXT NOT NULL, definition TEXT NOT NULL,
                    publisher TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS recent_publications ON published_experts(updated_at DESC, id);
            ''')
            if not any(column['name'] == 'attachments' for column in db.execute('PRAGMA table_info(runs)')):
                db.execute("ALTER TABLE runs ADD COLUMN attachments TEXT NOT NULL DEFAULT '[]'")
            if not any(column['name'] == 'files' for column in db.execute('PRAGMA table_info(space_skills)')):
                db.execute("ALTER TABLE space_skills ADD COLUMN files TEXT NOT NULL DEFAULT '{}'")
            WorkspaceStore._retire_legacy_imports(db)
            WorkspaceStore._merge_builtin_bi_profiles(db)
            db.execute("UPDATE runs SET status='failed', error='工作空间服务重启，任务已结束' WHERE status='running'")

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
        # Keep the old profile and its conversations readable, and start the
        # replacement assistant with an empty history and curated settings.
        assistant = EXPERT_TEMPLATES[GENERAL_ASSISTANT_ID].model_dump_json()
        now = timestamp()
        db.executemany(
            """INSERT INTO expert_profiles(id,owner,definition,template_kind,template_id,created_at)
               VALUES (?, ?, ?, 'builtin', ?, ?)""",
            ((f'profile-{uuid4().hex}', owner['owner'], assistant, GENERAL_ASSISTANT_ID, now) for owner in owners),
        )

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
                'SELECT id,title,created_at,updated_at FROM spaces WHERE owner=? ORDER BY updated_at DESC', (owner,),
            )]

    def create_space(self, owner: str) -> dict:
        with self.connect(write=True) as db:
            return self._insert_space(db, owner, '新工作空间')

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
                space['expert'] = {'id': expert['id'], 'archived': bool(expert['archived']), 'retired': bool(expert['retired']),
                                   **definition.model_dump(exclude={'prompt', 'workspace'})}
            runs = db.execute('SELECT * FROM runs WHERE space_id=? ORDER BY created_at DESC LIMIT 30', (space_id,))
            return {**space, 'runs': [public_run(row) for row in reversed(runs.fetchall())], 'files': self.file_list(db, space_id)}

    def require_space(self, owner: str, space_id: str):
        with self.connect() as db:
            self.owned_space(db, owner, space_id)

    @staticmethod
    def _owned_profile(db: sqlite3.Connection, owner: str, expert_id: str) -> sqlite3.Row:
        row = db.execute(PROFILE_SELECT + ' WHERE p.id=? AND p.owner=? AND p.archived=0', (expert_id, owner)).fetchone()
        if row is None:
            raise WorkspaceError(404, '专家不存在')
        return row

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
                disabled=definition.tools_disabled,
            )
        return result

    def list_profiles(self, owner: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(PROFILE_SELECT + ' WHERE p.owner=? AND p.archived=0 ORDER BY p.created_at DESC', (owner,))
            return [self._profile_data(row) for row in rows]

    def read_profile(self, owner: str, expert_id: str) -> dict:
        with self.connect() as db:
            return self._profile_data(self._owned_profile(db, owner, expert_id), details=True)

    def _insert_profile(self, db: sqlite3.Connection, owner: str, definition: ExpertProfileDefinition,
                        kind: str | None = None, template_id: str | None = None) -> dict:
        count = db.execute('SELECT count(*) FROM expert_profiles WHERE owner=? AND archived=0', (owner,)).fetchone()[0]
        if count >= MAX_EXPERT_PROFILES:
            raise WorkspaceError(409, f'每个账号最多创建 {MAX_EXPERT_PROFILES} 位专家')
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
            if merge_workspace and 'workspace' in changes:
                changes = changes | {'workspace': (values['workspace'] or {}) | changes['workspace']}
            updated = ExpertProfileDefinition.model_validate(values | changes)
            db.execute('UPDATE expert_profiles SET definition=? WHERE id=?', (updated.model_dump_json(), expert_id))
            return self._profile_data(self._owned_profile(db, owner, expert_id))

    def archive_profile(self, owner: str, expert_id: str):
        with self.connect(write=True) as db:
            self._owned_profile(db, owner, expert_id)
            db.execute('DELETE FROM published_experts WHERE expert_id=?', (expert_id,))
            db.execute('UPDATE expert_profiles SET archived=1 WHERE id=?', (expert_id,))

    @staticmethod
    def _chat_expert(db: sqlite3.Connection, space_id: str) -> sqlite3.Row | None:
        return db.execute('''SELECT p.id,p.definition,p.archived,p.retired FROM expert_chats c
                             JOIN spaces s ON s.id=c.space_id
                             JOIN expert_profiles p ON p.id=c.expert_id AND p.owner=s.owner
                             WHERE c.space_id=?''', (space_id,)).fetchone()

    def open_expert_chat(self, owner: str, expert_id: str, *, fresh: bool = False) -> dict:
        with self.connect(write=True) as db:
            profile = self._owned_profile(db, owner, expert_id)
            if not fresh:
                latest = db.execute('''SELECT s.id,s.title,s.created_at,s.updated_at FROM expert_chats c
                                       JOIN spaces s ON s.id=c.space_id
                                       WHERE c.expert_id=? AND s.owner=? ORDER BY s.updated_at DESC LIMIT 1''',
                                    (expert_id, owner)).fetchone()
                if latest is not None:
                    return dict(latest)
            title = ExpertProfileDefinition.model_validate_json(profile['definition']).title
            space = self._insert_space(db, owner, title)
            db.execute('INSERT INTO expert_chats(space_id,expert_id) VALUES (?, ?)', (space['id'], expert_id))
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
            publication_id = profile['publication_id'] or uuid4().hex
            db.execute('''INSERT INTO published_experts(id,expert_id,title,description,definition,publisher,updated_at)
                          VALUES (?, ?, ?, ?, ?, ?, ?)
                          ON CONFLICT(expert_id) DO UPDATE SET title=excluded.title, description=excluded.description,
                            definition=excluded.definition, publisher=excluded.publisher, updated_at=excluded.updated_at''',
                       (publication_id, expert_id, definition.title, definition.description,
                        profile['definition'], publisher, timestamp()))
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
        rows = db.execute('SELECT id,title,description,content,files FROM space_skills WHERE space_id=? ORDER BY id', (space_id,))
        custom_skills = {
            row['id']: Skill(row['id'], row['title'], row['description'], row['content'], custom=True,
                             files=json.loads(row['files']))
            for row in rows
        }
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
        skills = {**BUILTIN_SKILLS, **custom_skills}
        skill_ids = [skill_id for skill_id in settings.skill_ids if skill_id in skills and not skills[skill_id].reference_reason]
        mode = 'auto' if settings.mode == 'team' and not selected else settings.mode
        settings = settings.model_copy(update={'mode': mode, 'expert_ids': selected, 'skill_ids': skill_ids})
        return WorkspaceCatalog(settings, experts, skills)

    def load_catalog(self, space_id: str) -> WorkspaceCatalog:
        with self.connect() as db:
            return self._catalog(db, space_id)

    def load_run_configuration(self, space_id: str) -> tuple[WorkspaceCatalog, Expert | None]:
        with self.connect() as db:
            catalog = self._catalog(db, space_id)
            if row := self._chat_expert(db, space_id):
                definition = ExpertProfileDefinition.model_validate_json(row['definition'])
                return catalog, definition.as_expert(row['id'])
            return catalog, None

    def get_collaboration(self, owner: str, space_id: str) -> dict:
        with self.connect() as db:
            self.owned_space(db, owner, space_id)
            return self._catalog(db, space_id).public()

    def get_skill(self, owner: str, space_id: str, skill_id: str) -> Skill:
        with self.connect() as db:
            self.owned_space(db, owner, space_id)
            skill = self._catalog(db, space_id).skills.get(skill_id)
            if skill is None:
                raise WorkspaceError(404, '技能不存在')
            return skill

    def list_imported_skills(self, owner: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute('''SELECT sk.id,sk.title,sk.description,s.id AS space_id,s.title AS space_title
                                 FROM space_skills sk JOIN spaces s ON s.id=sk.space_id
                                 WHERE s.owner=? ORDER BY s.updated_at DESC,sk.id''', (owner,))
            return [
                {**Skill(row['id'], row['title'], row['description'], '', custom=True).summary(),
                 'space_id': row['space_id'], 'space_title': row['space_title']}
                for row in rows
            ]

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
            if not set(settings.expert_ids) <= catalog.experts.keys() or not set(settings.skill_ids) <= catalog.skills.keys():
                raise WorkspaceError(400, '所选专家或技能不存在')
            if any(catalog.skills[skill_id].reference_reason for skill_id in settings.skill_ids):
                raise WorkspaceError(400, '仅参考技能无法在当前沙箱启用')
            if settings.mode == 'team' and not settings.expert_ids:
                raise WorkspaceError(400, '专家协作模式至少需要选择一位专家')
            settings = settings.model_copy(update={
                'expert_ids': list(dict.fromkeys(settings.expert_ids)),
                'skill_ids': list(dict.fromkeys(settings.skill_ids)),
            })
            self._write_collaboration(db, space_id, settings)
            return WorkspaceCatalog(settings, catalog.experts, catalog.skills).public()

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

    def add_skill(self, owner: str, space_id: str, skill: Skill, *, enable: bool = False) -> dict:
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            self._require_configuration_idle(db, space_id)
            catalog = self._catalog(db, space_id)
            if skill.id in catalog.skills:
                raise WorkspaceError(409, '已有同名技能，请修改 SKILL.md 的 name 后导入')
            count = db.execute('SELECT count(*) FROM space_skills WHERE space_id=?', (space_id,)).fetchone()[0]
            if count >= MAX_CUSTOM_SKILLS:
                raise WorkspaceError(409, f'每个空间最多导入 {MAX_CUSTOM_SKILLS} 个技能')
            db.execute('''INSERT INTO space_skills(space_id,id,title,description,content,files) VALUES (?, ?, ?, ?, ?, ?)''',
                       (space_id, skill.id, skill.title, skill.description, skill.content,
                        json.dumps(skill.files, ensure_ascii=False)))
            if enable:
                settings = catalog.settings.model_copy(update={'skill_ids': [*catalog.settings.skill_ids, skill.id]})
                self._write_collaboration(db, space_id, settings)
            return skill.summary()

    def remove_skill(self, owner: str, space_id: str, skill_id: str):
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            self._require_configuration_idle(db, space_id)
            catalog = self._catalog(db, space_id)
            if not db.execute('DELETE FROM space_skills WHERE space_id=? AND id=?', (space_id, skill_id)).rowcount:
                raise WorkspaceError(404, '自定义技能不存在')
            if skill_id in catalog.settings.skill_ids:
                settings = catalog.settings.model_copy(update={'skill_ids': [
                    selected for selected in catalog.settings.skill_ids if selected != skill_id
                ]})
                self._write_collaboration(db, space_id, settings)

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

    def start_run(self, owner: str, space_id: str, query: str, attachments: tuple[str, ...] = ()) -> dict:
        run_id, now = uuid4().hex, timestamp()
        with self.connect(write=True) as db:
            self.owned_space(db, owner, space_id)
            if db.execute('''SELECT 1 FROM expert_chats c JOIN expert_profiles p ON c.expert_id=p.id
                             WHERE c.space_id=? AND p.retired=1''', (space_id,)).fetchone():
                raise WorkspaceError(409, '此专家已归档。可在「我的专家」打开通用助手的新对话。')
            active = db.execute("SELECT space_id FROM runs WHERE status='running'").fetchall()
            if any(row['space_id'] == space_id for row in active):
                raise WorkspaceError(409, '这个空间已有任务在执行')
            if len(active) >= 2:
                raise WorkspaceError(429, '执行资源暂时已满，请稍后重试')
            if attachments:
                paths = {row['path'] for row in db.execute('SELECT path FROM files WHERE space_id=?', (space_id,))}
                if not paths.issuperset(attachments):
                    raise WorkspaceError(404, '当前空间中的图片附件不存在')
            if not db.execute('SELECT 1 FROM runs WHERE space_id=? LIMIT 1', (space_id,)).fetchone():
                title = ' '.join(query.split())[:48]
                db.execute('UPDATE spaces SET title=? WHERE id=?', (title, space_id))
            db.execute("INSERT INTO runs(id,space_id,query,status,created_at,attachments) VALUES (?,?,?,'running',?,?)",
                       (run_id, space_id, query, now, json.dumps(attachments, ensure_ascii=False)))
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

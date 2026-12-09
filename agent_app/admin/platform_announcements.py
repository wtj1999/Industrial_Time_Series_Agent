"""Persist platform announcements and import the legacy feed once."""

import json
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StrictBool, StringConstraints, field_validator

SEED_PATH = Path(__file__).resolve().parents[2] / 'frontend' / 'public' / 'announcements.json'
MIGRATION = 'platform_announcements_seeded'
PUBLIC_FEED_LIMIT = 500
ID_PATTERN = r'^[a-zA-Z0-9][a-zA-Z0-9._-]*$'
TIME_PATTERN = r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]([01]\d|2[0-3]):[0-5]\d)$'
AnnouncementId = Annotated[str, StringConstraints(max_length=120, pattern=ID_PATTERN)]


class SeedError(Exception):
    """The existing announcements could not be imported."""


def check_text(limit: int):
    def validate(value: str) -> str:
        # Match the length used by the browser's feed parser and form fields.
        if not value.replace('\ufeff', '').strip() or len(value.encode('utf-16-le')) > limit * 2:
            raise ValueError(f'请输入 1 至 {limit} 字的内容')
        return value

    return validate


class AnnouncementFields(BaseModel):
    title: Annotated[str, AfterValidator(check_text(120))]
    category: Literal['agent', 'feature', 'notice']
    published_at: Annotated[str, StringConstraints(pattern=TIME_PATTERN)] = Field(alias='publishedAt')
    summary: Annotated[str, AfterValidator(check_text(600))]
    details: list[Annotated[str, AfterValidator(check_text(1000))]] = Field(max_length=12)
    target: Literal['/agents', '/datasets', '/models', '/chat', '/workspace'] | None = None
    published: StrictBool = True

    @field_validator('published_at')
    @classmethod
    def check_published_at(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value


class LegacyAnnouncement(AnnouncementFields):
    id: AnnouncementId


class AnnouncementEdit(AnnouncementFields):
    revision: int = Field(ge=0)


def initialized(db: sqlite3.Connection) -> bool:
    return db.execute('SELECT 1 FROM meta WHERE key=?', (MIGRATION,)).fetchone() is not None


def _load_seed() -> list[LegacyAnnouncement]:
    try:
        source = Path(os.getenv('ANNOUNCEMENTS_SEED_PATH') or SEED_PATH)
        raw = json.loads(source.read_text(encoding='utf-8-sig'))
        if not isinstance(raw, dict) or raw.get('schemaVersion') != 1 or not isinstance(raw.get('items'), list):
            raise ValueError('Invalid feed')
        items = [LegacyAnnouncement.model_validate(item) for item in raw['items']]
        if len(items) > PUBLIC_FEED_LIMIT or len({item.id for item in items}) != len(items):
            raise ValueError('Too many announcements or duplicate IDs')
        return items
    except (OSError, ValueError) as exc:
        raise SeedError from exc


def _payload(fields: AnnouncementFields) -> tuple[str, int, bool]:
    content = fields.model_dump_json(by_alias=True, exclude_none=True, exclude={'id', 'revision'})
    return content, int(datetime.fromisoformat(fields.published_at).timestamp()), fields.published


def initialize(db: sqlite3.Connection) -> None:
    if initialized(db):
        return
    items = _load_seed()
    db.execute('''CREATE TABLE IF NOT EXISTS platform_announcements (
        id TEXT PRIMARY KEY, content TEXT NOT NULL, publish_time INTEGER NOT NULL,
        published INTEGER NOT NULL CHECK(published IN (0,1)), revision INTEGER NOT NULL DEFAULT 1
    )''')
    db.execute('''CREATE INDEX IF NOT EXISTS platform_announcements_public_date
                  ON platform_announcements(publish_time DESC) WHERE published=1''')
    db.executemany('INSERT INTO platform_announcements(id,content,publish_time,published) VALUES (?,?,?,?)',
                   [(item.id, *_payload(item)) for item in items])
    db.execute('INSERT INTO meta(key,value) VALUES (?,?)', (MIGRATION, '1'))


def _public_item(row: sqlite3.Row) -> dict:
    return {'id': row['id'], **json.loads(row['content'])}


def list_for_admin(db: sqlite3.Connection) -> dict:
    rows = db.execute('SELECT id,content,revision FROM platform_announcements ORDER BY publish_time DESC,rowid').fetchall()
    return {'items': [{**_public_item(row), 'revision': row['revision']} for row in rows]}


def read_feed(db: sqlite3.Connection) -> dict:
    rows = db.execute('''SELECT id,content FROM platform_announcements WHERE published=1 AND publish_time<=?
                         ORDER BY publish_time DESC,rowid LIMIT ?''', (time.time(), PUBLIC_FEED_LIMIT)).fetchall()
    return {'schemaVersion': 1, 'items': [_public_item(row) for row in rows]}


def save(db: sqlite3.Connection, item_id: str, edit: AnnouncementEdit) -> dict | None:
    previous = db.execute('SELECT content,revision FROM platform_announcements WHERE id=?', (item_id,)).fetchone()
    content, publish_time, published = _payload(edit)
    revision = previous['revision'] if previous else 0
    if previous and previous['content'] == content:
        return {'id': item_id, **json.loads(content), 'revision': revision}
    if edit.revision != revision:
        return None
    revision += 1
    if previous:
        db.execute('''UPDATE platform_announcements SET content=?,publish_time=?,published=?,revision=? WHERE id=?''',
                   (content, publish_time, published, revision, item_id))
    else:
        db.execute('INSERT INTO platform_announcements(id,content,publish_time,published) VALUES (?,?,?,?)',
                   (item_id, content, publish_time, published))
    return {'id': item_id, **json.loads(content), 'revision': revision}

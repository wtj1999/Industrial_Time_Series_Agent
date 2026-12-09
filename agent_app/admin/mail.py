"""Durable, per-recipient announcement delivery through the account SMTP service."""

import asyncio
import json
import logging
import smtplib
import sqlite3
import time
from contextlib import asynccontextmanager
from hashlib import sha256
from threading import Event
from typing import Annotated, Literal

from pydantic import UUID4, BaseModel, Field, StringConstraints, field_validator, model_validator

from ..auth import mailer, service
from .database import connect

logger = logging.getLogger(__name__)
PAGE_SIZE = 12
CLAIM_TIMEOUT = 15 * 60
AUDIENCE_FILTER = "(?='all' OR user_id IN (SELECT value FROM json_each(?)))"
HAS_EMAIL = "nullif(email, '') IS NOT NULL"


class Audience(BaseModel):
    scope: Literal['all', 'selected']
    user_ids: list[Annotated[str, StringConstraints(min_length=1, max_length=96)]] = Field(default_factory=list)

    @model_validator(mode='after')
    def check_selection(self):
        if (self.scope == 'selected') != bool(self.user_ids):
            raise ValueError('请选择发送范围及相应收件人')
        self.user_ids = sorted(set(self.user_ids))
        return self

    def parameters(self) -> tuple[str, str]:
        return self.scope, json.dumps(self.user_ids)


class Announcement(Audience):
    request_id: UUID4
    recipients: int = Field(ge=1)
    skipped: int = Field(ge=0)
    category: Literal['maintenance', 'release', 'digest', 'other']
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]

    @field_validator('subject')
    @classmethod
    def single_line_subject(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError('邮件主题须为单行文本')
        return value


def initialize() -> None:
    # Initialize the shared account schema and import legacy accounts through the usual path.
    with service.transaction() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS admin_mail_campaigns (
            id TEXT PRIMARY KEY, sender_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
            scope TEXT NOT NULL, category TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL,
            skipped INTEGER NOT NULL, created_at REAL NOT NULL
        )''')
        db.execute('''CREATE TABLE IF NOT EXISTS admin_mail_deliveries (
            campaign_id TEXT NOT NULL REFERENCES admin_mail_campaigns(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL, status TEXT NOT NULL,
            started_at REAL, error TEXT, PRIMARY KEY(campaign_id, user_id)
        )''')
        db.execute('''CREATE INDEX IF NOT EXISTS admin_mail_delivery_status
                      ON admin_mail_deliveries(status, campaign_id, started_at)''')
        db.execute('''CREATE INDEX IF NOT EXISTS admin_mail_campaign_date
                      ON admin_mail_campaigns(created_at DESC, id DESC)''')


def audience_counts(db: sqlite3.Connection, audience: Audience) -> dict:
    row = db.execute(f"SELECT count(*) AS total, count(nullif(email, '')) AS eligible FROM users WHERE {AUDIENCE_FILTER}",
                     audience.parameters()).fetchone()
    total = len(audience.user_ids) if audience.scope == 'selected' else row['total']
    return {'recipients': row['eligible'], 'skipped': total - row['eligible']}


def enqueue(db: sqlite3.Connection, announcement: Announcement, sender_id: str) -> str:
    campaign_id = str(announcement.request_id)
    fingerprint = sha256(announcement.model_dump_json(exclude={'request_id'}).encode()).hexdigest()
    existing = db.execute('SELECT sender_id, fingerprint FROM admin_mail_campaigns WHERE id=?', (campaign_id,)).fetchone()
    if existing:
        if existing['sender_id'] != sender_id or existing['fingerprint'] != fingerprint:
            raise service.AuthError('此次发送已提交，请返回邮件记录查看。', 409)
        return campaign_id

    mailer.smtp_config()
    if audience_counts(db, announcement) != {'recipients': announcement.recipients, 'skipped': announcement.skipped}:
        raise service.AuthError('收件人数已变化，请重新预览后确认发送。', 409)
    db.execute('''INSERT INTO admin_mail_campaigns(id,sender_id,fingerprint,scope,category,subject,body,skipped,created_at)
                  VALUES (?,?,?,?,?,?,?,?,?)''', (campaign_id, sender_id, fingerprint, announcement.scope,
                    announcement.category, announcement.subject, announcement.body, announcement.skipped, time.time()))
    db.execute(f'''INSERT INTO admin_mail_deliveries(campaign_id,user_id,status)
                   SELECT ?,user_id,'queued' FROM users WHERE {AUDIENCE_FILTER} AND {HAS_EMAIL}''',
               (campaign_id, *announcement.parameters()))
    return campaign_id


def list_campaigns(db: sqlite3.Connection, offset: int) -> dict:
    rows = db.execute('''
        WITH page AS (SELECT id,subject,scope,category,created_at,skipped FROM admin_mail_campaigns
                      ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?)
        SELECT c.id,c.subject,c.scope,c.category,c.created_at,
               coalesce(sum(d.status IN ('queued','sending')),0) AS pending,
               sum(d.status IS 'accepted') AS accepted, sum(d.status IS 'failed') AS failed,
               sum(d.status IS 'uncertain') AS uncertain, c.skipped+sum(d.status IS 'skipped') AS skipped,
               max(d.error) AS delivery_message
        FROM page c LEFT JOIN admin_mail_deliveries d ON d.campaign_id=c.id
        GROUP BY c.id ORDER BY c.created_at DESC,c.id DESC
    ''', (PAGE_SIZE + 1, offset)).fetchall()
    return {'items': [dict(row) for row in rows[:PAGE_SIZE]], 'has_more': len(rows) > PAGE_SIZE}


def next_campaign() -> sqlite3.Row | None:
    cutoff = time.time() - CLAIM_TIMEOUT
    with connect() as db:
        expired = db.execute("SELECT 1 FROM admin_mail_deliveries WHERE status='sending' AND started_at<=? LIMIT 1",
                             (cutoff,)).fetchone()
        campaign = db.execute('''SELECT c.id,c.subject,c.body FROM admin_mail_campaigns c
            JOIN (SELECT DISTINCT campaign_id FROM admin_mail_deliveries WHERE status='queued') d ON d.campaign_id=c.id
            ORDER BY c.created_at,c.id LIMIT 1''').fetchone()
    if expired:
        with connect(write=True) as db:
            db.execute('''UPDATE admin_mail_deliveries SET status='uncertain',error='发送中断，需核实投递结果'
                          WHERE status='sending' AND started_at<=?''', (cutoff,))
    return campaign


def claim(campaign_id: str) -> sqlite3.Row | None:
    with connect(write=True) as db:
        row = db.execute('''SELECT d.user_id,u.email FROM admin_mail_deliveries d
            LEFT JOIN users u ON u.user_id=d.user_id WHERE d.campaign_id=? AND d.status='queued'
            ORDER BY d.user_id LIMIT 1''', (campaign_id,)).fetchone()
        if row:
            db.execute("UPDATE admin_mail_deliveries SET status='sending',started_at=? WHERE campaign_id=? AND user_id=?",
                       (time.time(), campaign_id, row['user_id']))
        return row


def deliver(client: smtplib.SMTP, config: dict, campaign: sqlite3.Row, email: str) -> tuple[str, str | None]:
    try:
        message = mailer.make_message(config, email, campaign['subject'], campaign['body'])
        client.send_message(message, from_addr=config['sender'], to_addrs=[email])
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPResponseException, smtplib.SMTPNotSupportedError) as exc:
        return 'failed', str(mailer.delivery_error(exc))
    except (OSError, smtplib.SMTPException):
        # The link can fail after the receiving server has already accepted DATA.
        return 'uncertain', 'SMTP 连接中断，需核实投递结果'
    except ValueError:
        return 'failed', '邮件格式或发信配置无效'
    return 'accepted', None


def dispatch_batch(stopping: Event) -> bool:
    campaign = next_campaign()
    if campaign is None or stopping.is_set():
        return False
    campaign_id = campaign['id']
    try:
        config = mailer.smtp_config()
        with mailer.smtp_connection(config) as client:
            for _ in range(50):
                if stopping.is_set() or (recipient := claim(campaign_id)) is None:
                    break
                email = recipient['email']
                status, error = deliver(client, config, campaign, email) if email else ('skipped', None)
                with connect(write=True) as db:
                    db.execute('''UPDATE admin_mail_deliveries SET status=?,error=?
                                  WHERE campaign_id=? AND user_id=? AND status='sending' ''',
                               (status, error, campaign_id, recipient['user_id']))
                if status == 'uncertain':
                    break
    except mailer.MailDeliveryError as exc:
        with connect(write=True) as db:
            db.execute("UPDATE admin_mail_deliveries SET status='failed',error=? WHERE campaign_id=? AND status='queued'",
                       (str(exc), campaign_id))
    return True


async def dispatch(stopping: Event, initialized: bool) -> None:
    while not stopping.is_set():
        try:
            if not initialized:
                await asyncio.to_thread(initialize)
                initialized = True
            if await asyncio.to_thread(dispatch_batch, stopping):
                continue
        except Exception as exc:
            logger.warning('Admin mail dispatcher error (%s)', type(exc).__name__)
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(_app):
    try:
        await asyncio.to_thread(initialize)
        initialized = True
    except (sqlite3.Error, OSError, ValueError, KeyError) as exc:
        logger.warning('Admin mail queue initialization failed (%s)', type(exc).__name__)
        initialized = False
    stopping = Event()
    worker = asyncio.create_task(dispatch(stopping, initialized))
    try:
        yield
    finally:
        stopping.set()
        await worker

"""Admin-only account metrics, recipient lookup and announcement endpoints."""

import sqlite3
from contextlib import contextmanager
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ..auth import mailer, service
from . import ADMIN_USERNAME, mail, platform_announcements
from .database import connect
from .metrics import account_overview

NO_STORE = {'Cache-Control': 'no-store'}


def require_admin(request: Request, response: Response) -> str:
    user = getattr(request.state, 'auth_user', None)
    if not user:
        raise HTTPException(401, '会话已失效，请重新登录', headers=NO_STORE)
    if user.get('username') != ADMIN_USERNAME:
        raise HTTPException(403, '仅管理员可访问', headers=NO_STORE)
    response.headers.update(NO_STORE)
    return user['user_id']


router = APIRouter(prefix='/api/admin', tags=['admin'], dependencies=[Depends(require_admin)])
announcement_feed_router = APIRouter(tags=['announcements'])


@contextmanager
def database(*, write: bool = False):
    try:
        with connect(write=write) as db:
            yield db
    except sqlite3.Error as exc:
        raise HTTPException(503, '管理员数据暂时无法读取或保存，请稍后重试', headers=NO_STORE) from exc


@contextmanager
def announcement_database(*, write: bool = False):
    try:
        if not write:
            with database() as db:
                if platform_announcements.initialized(db):
                    yield db
                    return
        with database(write=True) as db:
            platform_announcements.initialize(db)
            yield db
    except platform_announcements.SeedError as exc:
        raise HTTPException(503, '平台公告初始化失败，请检查已有公告文件后重试', headers=NO_STORE) from exc


@announcement_feed_router.get('/api/announcements')
def announcement_feed(response: Response):
    response.headers.update(NO_STORE)
    with announcement_database() as db:
        return platform_announcements.read_feed(db)


@router.get('/announcements')
def announcements():
    with announcement_database() as db:
        return platform_announcements.list_for_admin(db)


@router.put('/announcements/{item_id}')
def save_announcement(item_id: platform_announcements.AnnouncementId, edit: platform_announcements.AnnouncementEdit):
    with announcement_database(write=True) as db:
        saved = platform_announcements.save(db, item_id, edit)
        if saved is None:
            raise HTTPException(409, '公告已在其他页面更新，请刷新列表后重新编辑', headers=NO_STORE)
        return saved


@router.get('/overview')
def overview(days: int = Query(7, ge=1, le=30)):
    with database() as db:
        return account_overview(db, days)


@router.get('/users')
def users(q: str = Query('', max_length=254), offset: int = Query(0, ge=0)):
    term = q.strip().lower()
    with database() as db:
        rows = db.execute('''SELECT user_id,username,email FROM users
            WHERE instr(username_key,?)>0 OR instr(coalesce(email,''),?)>0
            ORDER BY username_key,user_id LIMIT ? OFFSET ?''', (term, term, mail.PAGE_SIZE + 1, offset)).fetchall()
    return {
        'items': [{'user_id': row['user_id'], 'username': row['username'],
                   'email_hint': f"{row['email'][0]}***@{row['email'].rsplit('@', 1)[-1]}" if row['email'] else None}
                  for row in rows[:mail.PAGE_SIZE]],
        'has_more': len(rows) > mail.PAGE_SIZE,
    }


@router.get('/mail/campaigns')
def campaigns(offset: int = Query(0, ge=0)):
    issue = None
    try:
        mailer.smtp_config()
    except mailer.MailDeliveryError as exc:
        issue = str(exc)
    with database() as db:
        return {**mail.list_campaigns(db, offset), 'smtp_issue': issue}


@router.post('/mail/preview')
def preview(audience: mail.Audience):
    with database() as db:
        return {**mail.audience_counts(db, audience), 'request_id': uuid4()}


@router.post('/mail/campaigns', status_code=202)
def create_campaign(announcement: mail.Announcement, sender_id: str = Depends(require_admin)):
    try:
        with database(write=True) as db:
            return {'id': mail.enqueue(db, announcement, sender_id)}
    except mailer.MailDeliveryError as exc:
        raise HTTPException(503, str(exc), headers=NO_STORE) from exc
    except service.AuthError as exc:
        raise HTTPException(exc.status, str(exc), headers=NO_STORE) from exc

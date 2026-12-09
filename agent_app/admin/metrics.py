"""Aggregate account and workspace activity for the operations dashboard."""

from datetime import datetime, timedelta, timezone
from sqlite3 import Connection

REPORT_TIMEZONE = timezone(timedelta(hours=8))


def report_dates(days: int) -> list[str]:
    today = datetime.now(REPORT_TIMEZONE).date()
    return [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]


def account_overview(db: Connection, days: int) -> dict:
    dates = report_dates(days)
    totals = db.execute('''SELECT count(*) AS users,
                                  count(nullif(email, '')) AS users_with_email FROM users''').fetchone()
    # Legacy JSON accounts have ISO timestamps. SQLite registrations use Unix seconds as text.
    registrations = dict(db.execute('''
        SELECT CASE WHEN created_at GLOB '[0-9][0-9][0-9][0-9]-*'
                    THEN date(created_at, '+8 hours')
                    ELSE date(CAST(created_at AS REAL), 'unixepoch', '+8 hours') END AS day,
               count(*) FROM users GROUP BY day HAVING day BETWEEN ? AND ?
    ''', (dates[0], dates[-1])).fetchall())
    return {'totals': dict(totals), 'trend': [{'date': day, 'users': registrations.get(day, 0)} for day in dates]}


def workspace_overview(db: Connection, days: int) -> dict:
    dates = report_dates(days)
    window = dates[0], dates[-1]
    totals = db.execute('''
        SELECT (SELECT count(*) FROM published_experts p JOIN expert_profiles e ON e.id=p.expert_id AND e.retired=0) AS experts,
               (SELECT count(*) FROM published_skills) AS skills
    ''').fetchone()
    experts = dict(db.execute('''
        SELECT date(p.published_at, '+8 hours') AS day, count(*)
        FROM published_experts p JOIN expert_profiles e ON e.id=p.expert_id AND e.retired=0
        GROUP BY day HAVING day BETWEEN ? AND ?
    ''', window).fetchall())
    skills = dict(db.execute('''
        SELECT date(published_at, '+8 hours') AS day, count(*) FROM published_skills
        GROUP BY day HAVING day BETWEEN ? AND ?
    ''', window).fetchall())
    activity = db.execute('''
        SELECT count(DISTINCT s.owner) AS active_users, count(*) AS runs
        FROM runs r JOIN spaces s ON s.id=r.space_id
        WHERE date(r.created_at, '+8 hours') BETWEEN ? AND ?
    ''', window).fetchone()
    market_listings = '''
        SELECT 'expert' AS kind, p.id AS id, p.title, p.description, p.publisher,
               p.updated_at AS updated_at, p.published_at
        FROM published_experts p JOIN expert_profiles e ON e.id=p.expert_id AND e.retired=0
        UNION ALL
        SELECT 'skill', id, title, description, publisher, updated_at, published_at FROM published_skills
    '''
    recent = db.execute(f'''
        SELECT kind,id,title,publisher,updated_at,published_at FROM ({market_listings})
        WHERE date(updated_at, '+8 hours') BETWEEN ? AND ?
        ORDER BY updated_at DESC, id LIMIT 6
    ''', window).fetchall()
    new_listings = db.execute(f'''
        SELECT kind,id,title,description,publisher,published_at FROM ({market_listings})
        WHERE date(published_at, '+8 hours') BETWEEN ? AND ?
        ORDER BY published_at DESC, id LIMIT 6
    ''', window).fetchall()
    popular = db.execute('''
        SELECT 'expert' AS kind, p.id AS id, p.title, p.publisher, count(DISTINCT i.owner) AS installs
        FROM published_experts p JOIN expert_profiles o ON o.id=p.expert_id AND o.retired=0
        JOIN expert_profiles i ON i.template_id=p.id AND i.template_kind='market'
            AND i.archived=0 AND i.retired=0 AND i.owner<>o.owner
        GROUP BY p.id
        UNION ALL
        SELECT 'skill', p.id, p.title, p.publisher, count(DISTINCT i.owner)
        FROM published_skills p JOIN account_skills o ON o.id=p.library_id
        JOIN account_skills i ON i.source_id=p.id AND i.owner<>o.owner
        GROUP BY p.id
        ORDER BY installs DESC, id LIMIT 6
    ''').fetchall()
    return {
        'totals': dict(totals), 'activity': dict(activity),
        'trend': [{'date': day, 'experts': experts.get(day, 0), 'skills': skills.get(day, 0)} for day in dates],
        'recent': [dict(row) for row in recent], 'popular': [dict(row) for row in popular],
        'new_listings': [dict(row) for row in new_listings],
    }

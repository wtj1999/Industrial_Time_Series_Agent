"""Calendar rules for workspace automations."""

import re
from datetime import UTC, datetime
from math import ceil
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from pydantic import BaseModel, StringConstraints

DEFAULT_TIMEZONE = 'Asia/Shanghai'
RECURRING_GRACE = 60
ONE_OFF_GRACE = 24 * 60 * 60

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
Trigger = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Timezone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
TaskType = Literal['text', 'agent']


class AutomationDefinition(BaseModel):
    name: Name
    prompt: Prompt
    trigger: Trigger
    timezone: Timezone = DEFAULT_TIMEZONE
    task_type: TaskType = 'agent'
    enabled: bool = True


class AutomationCreate(AutomationDefinition):
    expert_id: Annotated[str, StringConstraints(min_length=1, max_length=80)]


class AutomationPatch(BaseModel):
    name: Name | None = None
    prompt: Prompt | None = None
    trigger: Trigger | None = None
    timezone: Timezone | None = None
    task_type: TaskType | None = None
    enabled: bool | None = None


# Numeric weekday conversion adapted from Octop's trigger.py. See OCTOP.LICENSE.
NUMERIC_WEEKDAY = re.compile(r'(?P<first>\*|\d+)(?:-(?P<last>\d+))?(?:/(?P<step>\d+))?')
WEEKDAYS = ('sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')


def unix_weekdays(expression: str) -> str:
    names = []
    for part in expression.split(','):
        match = NUMERIC_WEEKDAY.fullmatch(part)
        if match is None or part == '*':
            names.append(part)
            continue
        first_text, last_text, step_text = match.groups()
        first = 0 if first_text == '*' else int(first_text)
        last = int(last_text) if last_text is not None else (7 if step_text else first)
        step = int(step_text) if step_text else 1
        if not 0 <= first <= last <= 7 or step <= 0:
            raise ValueError('星期数字需在 0 到 7 之间，起止和步长必须有效')
        names.extend(WEEKDAYS[day] for day in range(first, last + 1, step))
    return ','.join(dict.fromkeys(names))


def build_trigger(spec: str, timezone: str, *, interval_start: int) -> BaseTrigger:
    try:
        zone = ZoneInfo(timezone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError('请填写有效的时区，例如 Asia/Shanghai') from exc
    kind, _, value = spec.partition(':')
    try:
        if kind == 'cron':
            fields = value.split()
            if len(fields) != 5:
                raise ValueError('Cron 表达式需要五个字段')
            fields[4] = unix_weekdays(fields[4])
            return CronTrigger.from_crontab(' '.join(fields), timezone=zone)
        if kind == 'interval':
            seconds = int(value)
            if seconds <= 0:
                raise ValueError('间隔必须是大于零的整数秒')
            return IntervalTrigger(seconds=seconds, start_date=datetime.fromtimestamp(interval_start, UTC), timezone=UTC)
        if kind == 'date':
            return DateTrigger(run_date=datetime.fromisoformat(value.strip()), timezone=zone)
    except (ValueError, OverflowError) as exc:
        raise ValueError(f'无效的执行计划。{exc}') from exc
    raise ValueError('请使用 cron:、interval: 或 date: 开头的执行计划')


def next_fire(trigger: BaseTrigger, now: int) -> int | None:
    fire = trigger.get_next_fire_time(None, datetime.fromtimestamp(now, UTC))
    return ceil(fire.timestamp()) if fire is not None else None


def first_fire(definition: AutomationDefinition, now: int) -> int | None:
    trigger = build_trigger(definition.trigger, definition.timezone, interval_start=now)
    if not definition.enabled:
        return None
    start = now + 1 if isinstance(trigger, IntervalTrigger) else now
    fire = next_fire(trigger, start)
    if fire is None or fire < now:
        raise ValueError('执行计划没有未来的触发时间')
    return fire

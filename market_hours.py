# market_hours.py: weekly session rules.
# Research/alerts only; never places orders.
# forex_session: FX and gold, closed from Friday 17:00 New York time until Sunday 17:00 New York time.
# index_session: NASDAQ and DOW cash hours, Monday to Friday 09:30 to 16:00 New York time.
# Using New York local time (zoneinfo) keeps the rules right across US DST changes.
# Every message shows the exact New York time and its Tehran equivalent.
from __future__ import annotations

import datetime as dt
import os
from zoneinfo import ZoneInfo

NY = ZoneInfo('America/New_York')
TEHRAN = ZoneInfo('Asia/Tehran')
# stop this many minutes before Friday 17:00 New York so no run starts into the weekly close
PRE_CLOSE_MIN = int(os.environ.get('TA_PRE_CLOSE_MIN', '5'))
_FA_DAYS = ['دوشنبه', 'سه‌شنبه', 'چهارشنبه', 'پنجشنبه', 'جمعه', 'شنبه', 'یکشنبه']  # Mon=0 ... Sun=6


def _fmt(ts: dt.datetime) -> str:
    return ts.strftime('%Y-%m-%d %H:%M')


def _clock_line(now_utc: dt.datetime) -> str:
    ny = now_utc.astimezone(NY)
    tehran = now_utc.astimezone(TEHRAN)
    return f'اکنون: تهران {_fmt(tehran)} | نیویورک {_fmt(ny)}'


def _when(ts: dt.datetime) -> str:
    """New York time with the same moment in Tehran time."""
    ny = ts.astimezone(NY)
    th = ts.astimezone(TEHRAN)
    return f'{_FA_DAYS[ny.weekday()]} {ny:%H:%M} نیویورک = {_FA_DAYS[th.weekday()]} {th:%H:%M} تهران'


def _sunday_open(now: dt.datetime) -> dt.datetime:
    """Next Sunday 17:00 New York (weekly market open)."""
    ny = now.astimezone(NY)
    cand = (ny + dt.timedelta(days=(6 - ny.weekday()) % 7)).replace(hour=17, minute=0, second=0, microsecond=0)
    return cand if cand > ny else cand + dt.timedelta(days=7)


def _friday_close(now: dt.datetime) -> dt.datetime:
    """Next Friday 17:00 New York (weekly market close)."""
    ny = now.astimezone(NY)
    cand = (ny + dt.timedelta(days=(4 - ny.weekday()) % 7)).replace(hour=17, minute=0, second=0, microsecond=0)
    cand = cand if cand > ny else cand + dt.timedelta(days=7)
    return cand - dt.timedelta(minutes=PRE_CLOSE_MIN)


def forex_session(now=None):
    """Returns (is_open, message) for the weekly FX/gold session.

    Holidays are not listed here. The live feed's `state` field stays the final check.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    ny = now.astimezone(NY)
    weekday = ny.weekday()  # Mon=0 ... Fri=4, Sat=5, Sun=6
    minutes = ny.hour * 60 + ny.minute
    opens = 'بازگشایی: ' + _when(_sunday_open(now)) + '.'
    closes = 'بسته شدن بعدی: ' + _when(_friday_close(now)) + '.'

    if weekday == 5 or (weekday == 4 and minutes >= 17 * 60 - PRE_CLOSE_MIN) or (weekday == 6 and minutes < 17 * 60):
        return False, (
            'بازار فارکس و طلا بسته است.\n'
            + _clock_line(now) + '\n' + opens
        )
    return True, 'بازار فارکس و طلا باز است.\n' + _clock_line(now) + '\n' + closes


def index_session(now=None):
    """Returns (is_open, message) for NASDAQ and DOW cash hours.

    Exchange holidays are not listed here. The live feed's `state` field stays the final check.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    ny = now.astimezone(NY)
    if ny.weekday() >= 5:
        return False, 'بازار شاخص‌ها آخر هفته بسته است.\n' + _clock_line(now)
    minutes = ny.hour * 60 + ny.minute
    if 9 * 60 + 30 <= minutes < 16 * 60:
        return True, 'بازار شاخص‌ها در ساعت نقدی باز است.\n' + _clock_line(now)
    return False, (
        'بازار شاخص‌ها خارج از ساعت نقدی 09:30 تا 16:00 نیویورک است.\n'
        + _clock_line(now)
    )

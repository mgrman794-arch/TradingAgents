#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entry point for both plans: run_two, plus plan model routing and engine names on ntfy.

NORMAL: Claude Haiku 5.5 only.
VIP: Claude Sonnet 5.6 (deep) + Claude Haiku 5.5 (quick).
"""
import os
import sys
import traceback

# a slow gateway run must not be killed at 600 s (it was, with no signal)
os.environ.setdefault('TA_ENGINE_TIMEOUT_SEC', '1500')
os.environ.setdefault('TA_MAX_TOTAL_RUN_SEC', '3600')
# stop at the first successful engine: never run a second full analysis
os.environ['TA_RUN_ALL'] = '0'

SONNET = 'claude-sonnet-5-6'
HAIKU = 'claude-haiku-5-5'
NAMES = {SONNET: 'Claude Sonnet 5.6', HAIKU: 'Claude Haiku 5.5'}
VIP = (os.getenv('TA_PLAN') or '').strip().upper() == 'VIP'

if VIP:  # set before run_signal reads them
    os.environ.update(TA_CLAUDE_MODEL=SONNET, TA_CLAUDE_QUICK_MODEL=HAIKU)
else:  # NORMAL: Haiku 5.5 for both tiers
    os.environ.update(TA_CLAUDE_MODEL=HAIKU, TA_CLAUDE_QUICK_MODEL=HAIKU)

import run_signal as rs
import run_two


def name(model):
    return next((label for key, label in NAMES.items() if model.startswith(key)), model)


make_card = run_two.make_card
cost_report = run_two.cost_report


def card_with_engines(*args, **kwargs):
    """Name only the models that were really called in this run."""
    card = make_card(*args, **kwargs)
    used = list(dict.fromkeys(name(row[0]) for row in run_two.usage))
    if not used or not card.endswith(run_two.SIGN):
        return card
    return card[:-len(run_two.SIGN)] + '🧠 موتورها: ' + ' + '.join(used) + '\n' + run_two.SIGN


run_two.make_card = card_with_engines
run_two.cost_report = lambda: cost_report().replace('\nℹ️ فقط تماس‌های Claude حساب شده است.', '')

rows = {row[0]: row for row in rs.PROVIDERS}
rs.PROVIDERS = (rows['anthropic'],)  # one engine for both plans: never two full analyses
rs.__file__ = __file__  # ALL mode starts child processes from this file


def main():
    try:
        try:
            rs.main()
        finally:
            try:
                run_two.flush()
            finally:
                run_two.send_cost_report()
    except SystemExit:
        raise
    except Exception as exc:
        traceback.print_exc()
        run_two.send('🚨 خطای TradingAgents',
                     run_two.rtl(f'تحلیل کامل نشد: {type(exc).__name__}: {rs.clip(exc, 600)}\n'
                                 'این اعلان سیگنال نیست؛ لاگ Actions را بررسی کنید.'),
                     'urgent', 'warning')
        raise SystemExit(1)


if __name__ == '__main__':
    main()

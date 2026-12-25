#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entry point for both plans: run_two, plus plan model routing and engine names on ntfy.

NORMAL: OpenAI gpt-5-nano only.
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
NANO = 'gpt-5-nano'
NAMES = {SONNET: 'Claude Sonnet 5.6', HAIKU: 'Claude Haiku 5.5', NANO: 'GPT-5 nano'}
VIP = (os.getenv('TA_PLAN') or '').strip().upper() == 'VIP'

if VIP:  # set before run_signal reads them
    os.environ.update(TA_CLAUDE_MODEL=SONNET, TA_CLAUDE_QUICK_MODEL=HAIKU)
else:  # NORMAL: gpt-5-nano for both tiers
    os.environ.update(TA_OPENAI_MODEL=NANO, TA_OPENAI_QUICK_MODEL=NANO)

# the 1xAi OpenAI key needs the gateway base URL
if (os.getenv('OPENAI_API_KEY') or '').startswith('1xai-') and not (os.getenv('ONE_XAI_BASE_URL') or '').strip():
    os.environ['ONE_XAI_BASE_URL'] = os.environ['OPENAI_BASE_URL'] = 'https://1xai.ir/v1'

import run_signal as rs
import run_two


def name(model):
    return next((label for key, label in NAMES.items() if model.startswith(key)), model)


def track_openai():
    """Record OpenAI calls in the same list as the Claude calls (cost report and engine names)."""
    try:
        import tradingagents.llm_clients.openai_client as mod
    except ImportError:
        return
    for attr in dir(mod):
        cls = getattr(mod, attr)  # the OpenAI-compatible client class (name may vary by version)
        if isinstance(cls, type) and hasattr(cls, 'invoke') and hasattr(cls, 'model_name'):
            break
    else:
        return
    if getattr(cls, '_tracks_usage', False):
        return
    original = cls.invoke

    def invoke(self, *args, **kwargs):
        message = original(self, *args, **kwargs)
        meta = getattr(message, 'usage_metadata', None) or {}
        run_two.usage.append((str(self.model_name), meta.get('input_tokens', 0),
                              meta.get('output_tokens', 0), 0, 0))
        return message

    cls.invoke = invoke
    cls._tracks_usage = True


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
run_two.PRICES_TOMAN.setdefault(NANO, (15_893, 127_140))  # 0.05 / 0.40 USD per M, 30% markup

rows = {row[0]: row for row in rs.PROVIDERS}
if VIP:
    rs.PROVIDERS = (rows['anthropic'],)
else:
    rs.PROVIDERS = (rows['openai'],)
track_openai()  # NORMAL only: the OpenAI client is imported when the graph is built

probe = rs.probe_request


def probe_request(provider, key, model):
    url, headers, body = probe(provider, key, model)
    if provider == 'openai':
        body['max_completion_tokens'] = 2000  # reasoning models need room to answer
    return url, headers, body


rs.probe_request = probe_request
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

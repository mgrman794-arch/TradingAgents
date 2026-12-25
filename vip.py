#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entry point for both plans: run_two, plus the VIP model mix and engine names on ntfy.

VIP = same protocol as NORMAL; deep tier GPT-6.2 Sol, quick tier Claude Sonnet 5.6.
"""
import os
import sys
import traceback

# A Claude run (4 analysts, 5 timeframes) can take more than the old 600 s; it was being killed
# mid-way, after the tokens were already paid for, so no signal came out. Set before run_signal reads it.
os.environ.setdefault('TA_ENGINE_TIMEOUT_SEC', '1500')
os.environ.setdefault('TA_MAX_TOTAL_RUN_SEC', '3600')

SOL = 'gpt-6.2-sol'
SONNET = 'claude-sonnet-5-6'
NAMES = {SONNET: 'Claude Sonnet 5.6', 'claude-haiku-5-5': 'Claude Haiku 5.5', SOL: 'GPT-6.2 Sol'}
VIP = (os.getenv('TA_PLAN') or '').strip().upper() == 'VIP'

if VIP:  # set before run_signal reads them
    os.environ.update(TA_CLAUDE_MODEL=SONNET, TA_CLAUDE_QUICK_MODEL=SONNET,
                      TA_OPENAI_MODEL=SOL, TA_OPENAI_QUICK_MODEL=SOL)
    if (os.getenv('OPENAI_API_KEY') or '').startswith('1xai-') and not (os.getenv('ONE_XAI_BASE_URL') or '').strip():
        os.environ['ONE_XAI_BASE_URL'] = os.environ['OPENAI_BASE_URL'] = 'https://1xai.ir/v1'

import run_signal as rs
import run_two


def name(model):
    return next((label for key, label in NAMES.items() if model.startswith(key)), model)


def track_openai():
    """Record Sol calls in the same list as the Claude calls."""
    try:
        from tradingagents.llm_clients.openai_client import NormalizedChatOpenAI as chat
    except ImportError:
        return
    original = chat.invoke

    def invoke(self, *args, **kwargs):
        message = original(self, *args, **kwargs)
        meta = getattr(message, 'usage_metadata', None) or {}
        run_two.usage.append((str(self.model_name), meta.get('input_tokens', 0),
                              meta.get('output_tokens', 0), 0, 0))
        return message

    chat.invoke = invoke


def mix_models():
    """Move the deep tier of the graph to Sol; the quick tier stays on Claude."""
    try:
        from tradingagents.graph.trading_graph import TradingAgentsGraph as graph
    except ImportError:
        return  # engines_test installs no packages
    original = graph.__init__

    def init(self, *args, **kwargs):
        kwargs['config'] = dict(kwargs['config'], deep_think_provider='openai', deep_think_llm=SOL,
                                deep_think_backend_url=rs.GATEWAY_URLS.get('openai') or None)
        print(f"VIP models: deep={SOL} quick={kwargs['config']['quick_think_llm']}")
        original(self, *args, **kwargs)

    graph.__init__ = init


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

if VIP:
    rows = {row[0]: row for row in rs.PROVIDERS}
    test = '--test-engines' in sys.argv
    rs.PROVIDERS = (rows['anthropic'], rows['openai']) if test else (rows['anthropic'],)
    if not test:
        rs.ENGINE_NAMES['anthropic'] = 'Claude Sonnet 5.6 + GPT-6.2 Sol'
        track_openai()
        mix_models()
    probe = rs.probe_request

    def probe_request(provider, key, model):
        url, headers, body = probe(provider, key, model)
        if provider == 'openai':
            body['max_completion_tokens'] = 2000  # reasoning models need room to answer
        return url, headers, body

    rs.probe_request = probe_request

rs.__file__ = __file__  # ALL mode starts child processes from this file


def main():
    if VIP and '--test-engines' not in sys.argv and not rs.env('OPENAI_API_KEY'):
        rs.notify('🚨 خطای VIP', 'کلید OPENAI_API_KEY به ربات نرسیده؛ هیچ مدلی صدا زده نشد.', 'urgent', 'warning')
        raise SystemExit(1)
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

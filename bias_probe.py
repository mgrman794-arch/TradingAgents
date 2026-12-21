#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Market-direction probe: is a SELL-heavy bot only following a falling market?

No model is called and no token is spent. It reads closed 30m candles from Binance's public
market-data endpoint (no key) and reports the real price direction over 4h / 12h / 24h.
Compare this table with the signals that reached ntfy:
  market mostly rising, bot says SELL   -> bug in the bot
  market mostly falling, bot says SELL  -> the bot follows the market
Coverage: GOLD (via PAXG, a gold-backed token) and crypto. Forex pairs are not covered.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

KLINES = 'https://data-api.binance.vision/api/v3/klines'
SYMBOLS = {
    'GOLD': 'PAXGUSDT', 'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT', 'LTC': 'LTCUSDT', 'SOL': 'SOLUSDT',
    'TRX': 'TRXUSDT', 'XRP': 'XRPUSDT', 'DOGE': 'DOGEUSDT', 'ADA': 'ADAUSDT',
}
HORIZONS = (4, 12, 24)   # hours
DEAD_ZONE = 0.001        # |return| below 0.1% counts as flat
BARS_PER_HOUR = 2        # 30m candles
EMA_WINDOW = 48          # last bars used for the EMA9-vs-EMA21 share
BAR = '━' * 18


def ema(values, span):
    k = 2.0 / (span + 1)
    out, cur = [], None
    for v in values:
        cur = v if cur is None else v * k + cur * (1 - k)
        out.append(cur)
    return out


def closed_closes(rows, now_ms):
    """Closes of CLOSED candles, oldest first. Binance row: [openTime, o, h, l, c, v, closeTime, ...]."""
    seen = {}
    for row in rows or []:
        try:
            if int(row[6]) > now_ms:
                continue  # candle still forming
            seen[int(row[0])] = float(row[4])
        except (IndexError, TypeError, ValueError):
            continue
    return [seen[k] for k in sorted(seen)]


def arrow(ret):
    if ret is None:
        return '?'
    return '↑' if ret > DEAD_ZONE else '↓' if ret < -DEAD_ZONE else '→'


def summarize(closes):
    """{'rets': {hours: return|None}, 'ema_up_share', 'ema_up'}; None when there are too few bars."""
    if len(closes) < 30:
        return None
    rets = {}
    for h in HORIZONS:
        n = int(h * BARS_PER_HOUR)
        rets[h] = closes[-1] / closes[-1 - n] - 1 if len(closes) > n and closes[-1 - n] > 0 else None
    e9, e21 = ema(closes, 9), ema(closes, 21)
    tail = list(zip(e9[-EMA_WINDOW:], e21[-EMA_WINDOW:]))
    up = sum(1 for a, b in tail if a > b)
    return {'rets': rets, 'ema_up_share': up / len(tail), 'ema_up': e9[-1] > e21[-1]}


def verdict(summaries):
    """Assets counted by their 12h direction: (up, down, flat)."""
    arrows = [arrow(s['rets'][12]) for s in summaries.values() if s]
    return arrows.count('↑'), arrows.count('↓'), arrows.count('→')


def line(name, s):
    parts = []
    for h in HORIZONS:
        r = s['rets'][h]
        parts.append(f'{h}h{arrow(r)}' + ('' if r is None else f'{r * 100:+.1f}%'))
    ema_txt = 'EMA صعودی' if s['ema_up'] else 'EMA نزولی'
    return f'{name:<5} ' + ' '.join(parts) + f' | {ema_txt} ({s["ema_up_share"] * 100:.0f}%)'


def report(summaries, errors):
    up, down, flat = verdict(summaries)
    lines = [BAR, '\U0001F4CA جهت واقعی بازار (بدون مدل، بدون هزینه)', BAR]
    lines += [line(n, s) for n, s in summaries.items()]
    lines += [f'⚠️ {n}: {why}' for n, why in errors.items()]
    lines += [BAR, f'۱۲ ساعت اخیر: {up} صعودی | {down} نزولی | {flat} خنثی',
              'بازار عمدتاً صعودی و ربات فقط SELL => باگ در ربات.',
              'بازار نزولی و ربات SELL => ربات با بازار هم‌جهت است.']
    return '\n'.join(lines)


def fetch(symbol):
    url = f'{KLINES}?symbol={symbol}&interval=30m&limit=200'
    req = urllib.request.Request(url, headers={'User-Agent': 'tradingagents-probe/1.0'})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode('utf-8'))


def scan(symbols, fetcher, now_ms):
    out, errors = {}, {}
    for name, sym in symbols.items():
        try:
            summary = summarize(closed_closes(fetcher(sym), now_ms))
        except Exception as exc:  # one failing asset must not stop the others
            errors[name] = f'{sym}: {type(exc).__name__} {str(exc)[:60]}'
            continue
        if summary:
            out[name] = summary
        else:
            errors[name] = f'{sym}: too few bars'
    return out, errors


def notify(text):
    topic = (os.getenv('NTFY_TOPIC') or '').strip()
    if not topic:
        print('NTFY_TOPIC is empty; printed only.')
        return
    server = (os.getenv('NTFY_SERVER') or 'https://ntfy.sh').strip().rstrip('/')
    req = urllib.request.Request(f'{server}/{topic}', data=text.encode('utf-8'), method='POST',
                                 headers={'Title': 'Market direction probe', 'Tags': 'bar_chart'})
    with urllib.request.urlopen(req, timeout=15) as resp:
        print('ntfy status', resp.status)


def main():
    wanted = [a.strip().upper() for a in (os.getenv('TA_PROBE_ASSETS') or '').split(',') if a.strip()]
    symbols = {a: s for a, s in SYMBOLS.items() if not wanted or a in wanted}
    summaries, errors = scan(symbols, fetch, int(time.time() * 1000))
    text = report(summaries, errors)
    print(text)
    try:
        notify(text)
    except Exception as exc:
        print('ntfy failed:', type(exc).__name__, exc)
    return 0 if summaries else 1


if __name__ == '__main__':
    sys.exit(main())

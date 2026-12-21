#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Market-regime probe: is a SELL-heavy bot only following a falling market?

No model is called and no token is spent. For every asset it reads closed bars from the same
price feed run_signal.py uses and reports the real price direction over 4h / 12h / 24h.
Put this table next to the signals you got on ntfy:
  market mostly rising, bot says SELL   -> bug in the bot
  market mostly falling, bot says SELL  -> the bot follows the market (not a bug)
"""
from __future__ import annotations

from urllib.parse import quote as urlquote

HORIZONS = (4, 12, 24)   # hours
DEAD_ZONE = 0.001        # |return| below 0.1% counts as flat
EMA_WINDOW = 48          # bars used for the EMA9-vs-EMA21 share
BAR = '━━━━━━━━━━━━━━━━━━'


def ema(values, span):
    k = 2.0 / (span + 1)
    out, cur = [], None
    for v in values:
        cur = v if cur is None else v * k + cur * (1 - k)
        out.append(cur)
    return out


def parse_closes(payload):
    """Closes of CLOSED bars, oldest first. The feed sends newest-first plus one open bar."""
    rows = payload.get('bars') if isinstance(payload, dict) else None
    seen = {}
    for bar in rows or []:
        if not isinstance(bar, dict) or bar.get('isOpen'):
            continue
        try:
            seen[str(bar['openTime'])] = float(bar['close'])
        except (KeyError, TypeError, ValueError):
            continue
    return [seen[k] for k in sorted(seen)]


def arrow(ret):
    if ret is None:
        return '?'
    return '↑' if ret > DEAD_ZONE else '↓' if ret < -DEAD_ZONE else '→'


def summarize(closes, bars_per_hour):
    """Returns {'rets': {hours: return or None}, 'ema_up_share', 'ema_up'}; None if too few bars."""
    if len(closes) < 30:
        return None
    rets = {}
    for h in HORIZONS:
        n = int(h * bars_per_hour)
        ok = len(closes) > n and closes[-1 - n] > 0
        rets[h] = closes[-1] / closes[-1 - n] - 1 if ok else None
    e9, e21 = ema(closes, 9), ema(closes, 21)
    tail = list(zip(e9[-EMA_WINDOW:], e21[-EMA_WINDOW:]))
    up = sum(1 for a, b in tail if a > b)
    return {'rets': rets, 'ema_up_share': up / len(tail), 'ema_up': e9[-1] > e21[-1]}


def verdict(summaries):
    """Assets counted by 12h direction (up, down, flat)."""
    arrows = [arrow(s['rets'][12]) for s in summaries.values() if s]
    return arrows.count('↑'), arrows.count('↓'), arrows.count('→')


def line(name, s):
    parts = []
    for h in HORIZONS:
        r = s['rets'][h]
        parts.append(f'{h}h{arrow(r)}' + ('' if r is None else f'{r * 100:+.1f}%'))
    ema_txt = 'EMA صعودی' if s['ema_up'] else 'EMA نزولی'
    return f'{name:<6} ' + ' '.join(parts) + f' | {ema_txt} ({s["ema_up_share"] * 100:.0f}%)'


def report(summaries, errors):
    up, down, flat = verdict(summaries)
    lines = [BAR, '📊 جهت واقعی بازار (بدون مدل، بدون هزینه)', BAR]
    lines += [line(n, s) for n, s in summaries.items()]
    lines += [f'⚠️ {n}: {why}' for n, why in errors.items()]
    lines += [BAR, f'۱۲ ساعت اخیر: {up} صعودی | {down} نزولی | {flat} خنثی',
              'بازار عمدتاً صعودی و ربات فقط SELL => باگ در ربات.',
              'بازار نزولی و ربات SELL => ربات با بازار هم‌جهت است.']
    return '\n'.join(lines)


def scan(assets, get, not_found, intervals, interval_key='30m', bars_per_hour=2):
    """assets: {name: (feed symbol candidates, ...)}; get(path, params) -> parsed JSON."""
    out, errors = {}, {}
    for name, spec in assets.items():
        last = 'no symbol'
        for sym in spec[0]:
            try:
                payload = get('/' + urlquote(sym, safe='') + '/ohlc',
                              {'interval': intervals[interval_key], 'limit': 200})
            except not_found:
                last = f'{sym}: not found'
                continue
            except Exception as exc:
                last = f'{sym}: {type(exc).__name__}'
                break
            summary = summarize(parse_closes(payload), bars_per_hour)
            if summary:
                out[name], last = summary, None
                break
            last = f'{sym}: too few bars'
        if last:
            errors[name] = last
    return out, errors


def main():
    import run_signal as rs
    wanted = [a.strip().upper() for a in rs.env('TA_PROBE_ASSETS').split(',') if a.strip()] or list(rs.ASSETS)
    assets = {a: rs.ASSETS[a] for a in wanted if a in rs.ASSETS}
    summaries, errors = scan(assets, rs._get, rs.SymbolNotFound, rs.INTERVALS)
    text = report(summaries, errors)
    print(text)
    rs.notify('📊 بررسی جهت بازار', text, 'default', 'bar_chart')


if __name__ == '__main__':
    main()

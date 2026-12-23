"""Run run_signal, but publish each signal as two right-to-left ntfy messages."""
import re
import sys
import traceback

import run_signal as rs

RLM = '\u200f'
MARK = '🧠 تحلیل TradingAgents\n'
LABELS = {'Rating': 'رتبه', 'Executive Summary': 'جمع‌بندی', 'Investment Thesis': 'دلایل و توضیحات'}
send = rs.notify
pending = {}


def rtl(text):
    return '\n'.join(RLM + line if line.strip() else '' for line in text.splitlines())


def field(text, name):
    found = re.findall(r'^\W*' + name + r'\**\s*:\s*\**\s*(.+)$', text, re.I | re.M)
    return found[-1].strip(' *') if found else 'اعلام نشده'


def tidy(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if re.match(r'^\W*(Price Target|Time Horizon)\**\s*:', line, re.I) or re.match(r'^[|\s:\-=━]+$', line):
            continue
        if line.startswith('|'):
            line = '• ' + ' | '.join(c.strip() for c in line.strip('|').split('|'))
        line = re.sub(r'^#+\s*', '▪️ ', line)
        line = re.sub(r'^[-*]\s+', '• ', line).replace('**', '')
        for en, fa in LABELS.items():
            if line.startswith(en + ':'):
                line = '\n▪️ ' + fa + ':\n' + line[len(en) + 1:].strip()
        out.append(line)
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip()


def flush():
    if not pending:
        return True
    head, body = pending['body'].split(MARK, 1)
    body, _, footer = body.rpartition('\n\n⚠️')
    full = '\n'.join([body] + pending['more'])
    card = head.rstrip().rstrip(rs.BAR).rstrip() + '\n\n⚠️' + footer
    end = (f'\n{rs.BAR}\n🎯 هدف قیمتی (Price Target): {field(full, "Price Target")}'
           f'\n⏳ افق زمانی (Time Horizon): {field(full, "Time Horizon")}')
    top = f'📝 توضیحات سیگنال\n{rs.BAR}\n'
    text = tidy(full)
    print(text)
    note = '\n… (متن کامل در لاگ Actions)'
    kept = text.splitlines()
    cut = False
    while kept and len(rtl(top + '\n'.join(kept) + note + end).encode('utf-8')) > 3800:
        kept.pop()
        cut = True
    explain = top + '\n'.join(kept) + (note if cut else '') + end
    title, priority, tags = pending['title'], pending['priority'], pending['tags']
    pending.clear()
    first = send(title, rtl(card), priority, tags)
    second = send('📝 توضیحات | ' + title, rtl(explain), 'default', 'page_facing_up')
    return first and second


FRAMES = (  # timeframe, feed interval, candles shown to the agents, job
    ('1D', '1d', 15, 'main trend and key support/resistance: overall direction'),
    ('4H', '4h', 20, 'trend, BOS, CHOCH, supply and demand zones: market structure'),
    ('1H', '1h', 24, 'possible entry areas, liquidity, structure: finer analysis'),
    ('15M', '15m', 20, 'break of structure, pullback, liquidity: setup confirmation'),
    ('5M', '5m', 12, 'entry confirmation and stop-loss placement: entry point'),
)
base_instruction = rs.intraday_instruction


def candles(symbol, interval, count):
    data = rs._get('/' + rs.urlquote(symbol, safe='') + '/ohlc', {'interval': interval, 'limit': 200})
    bars = [b for b in data.get('bars') or [] if not b.get('isOpen')]
    bars.sort(key=lambda b: b['openTime'])
    if len(bars) < 30:
        raise ValueError(f'only {len(bars)} closed bars')
    ema = {}
    for span in (9, 21):
        value = float(bars[0]['close'])
        for bar in bars[1:]:
            value += 2 / (span + 1) * (float(bar['close']) - value)
        ema[span] = value
    rows = '; '.join(f"{b['openTime'][5:16]} {float(b['high']):g}/{float(b['low']):g}/{float(b['close']):g}"
                     for b in bars[-count:])
    return (f"EMA9 {ema[9]:.5g}, EMA21 {ema[21]:.5g}, 50-bar high {max(float(b['high']) for b in bars[-50:]):g}, "
            f"low {min(float(b['low']) for b in bars[-50:]):g}. Closed bars, time high/low/close: {rows}")


def intraday_instruction(symbol, timeframe, quote):
    parts = [base_instruction(symbol, timeframe, quote),
             '\n\nMULTI-TIMEFRAME METHOD (mandatory, top-down, overrides the 30-minute weighting above). '
             'Check 1D, then 4H, 1H, 15M, 5M, using only the verified candles below. Give Buy or Sell only when '
             '4H structure and 1H agree and 15M and 5M confirm the entry; a trade against the 1D trend needs a '
             'clear 4H CHOCH. Otherwise, or if a timeframe is unavailable, answer Hold. '
             'In the Investment Thesis write one short line for each timeframe.']
    for name, interval, count, job in FRAMES:
        try:
            data = candles(symbol, interval, count)
        except Exception as exc:
            print(f'{name} candles unavailable: {exc}')
            data = 'UNAVAILABLE'
        parts.append(f'\n[{name}] {job}. {data}')
    return ''.join(parts)


rs.intraday_instruction = intraday_instruction


def notify(title, body, priority='default', tags=''):
    if 'شروع تحلیل بازار' in title:
        body = re.sub(r' و تایم‌فریم \w+', '', body)
    if MARK in body:
        flush()
        pending.update(title=title, body=body, priority=priority, tags=tags, more=[])
        return True
    if pending and 'ادامهٔ تحلیل' in title:
        pending['more'].append(body)
        return True
    if pending:
        flush()
    if title.startswith(('📊 گزارش اجرای AI', '✅ ')):
        print(body)
        return True
    return send(title, rtl(body), priority, tags)


rs.notify = notify
rs.__file__ = __file__  # ALL mode starts child processes from this file

if __name__ == '__main__':
    try:
        try:
            rs.main()
        finally:
            flush()
    except SystemExit:
        raise
    except Exception as exc:
        traceback.print_exc()
        send('🚨 خطای TradingAgents',
             rtl(f'تحلیل کامل نشد: {type(exc).__name__}: {rs.clip(exc, 600)}\n'
                 'این اعلان سیگنال نیست؛ لاگ Actions را بررسی کنید.'),
             'urgent', 'warning')
        raise SystemExit(1)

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


LINE = '━━━━━━━━━━━━━━'
SIGN = '♾ Infinity'


def price(value):
    number = float(value)
    return f'{number:.2f}' if abs(number) >= 100 else f'{number:.5f}'


def make_card(head):
    """Channel-ready card; returns (symbol, text). Levels are copied from the bot, never invented."""
    symbol = re.search(r'🚨 .*\| (\S+)', head).group(1)
    zone = re.search(r'Entry zone: ([\d.]+) – ([\d.]+)', head)
    if not zone:
        why = ('بازار در وضعیت خنثی است' if 'neutral direction' in head
               else 'شرایط ورود تأیید نشد')
        return symbol, (f'⏸ Infinity | فعلاً بدون سیگنال ⏸\n{LINE}\n\n💎 نماد: {symbol}\n'
                        f'🟡 وضعیت: صبر · {why}\n{LINE}\n\n'
                        f'🛡 حفظ سرمایه هم بخشی از معامله‌گری است.\n\n{SIGN}')
    sell = '(SELL)' in head
    low, high = map(float, zone.groups())
    stop = float(re.search(r'Stop Loss: ([\d.]+)', head).group(1))
    target = float(re.search(r'TP1: ([\d.]+)', head).group(1))
    entry = (low + high) / 2
    ratio = f'{abs(target - entry) / abs(entry - stop):.1f}'.translate(str.maketrans('0123456789.', '۰۱۲۳۴۵۶۷۸۹٫'))
    side = '🔴 نوع معامله: SELL · فروش 📉' if sell else '🟢 نوع معامله: BUY · خرید 📈'
    return symbol, (f'🚨🔥 سیگنال جدید Infinity 🔥🚨\n{LINE}\n\n💎 نماد: {symbol}\n{side}\n{LINE}\n\n'
                    f'🎯 محدودهٔ ورود: {price(low)} تا {price(high)}\n'
                    f'🛑 حد ضرر: {price(stop)}\n✅ حد سود ۱: {price(target)}\n{LINE}\n\n'
                    f'⚖️ ریسک به ریوارد: ۱ به {ratio}\n'
                    f'⚠️ مدیریت ریسک را رعایت کنید؛ این یک تحلیل است و سود قطعی نیست.\n\n{SIGN}')


def flush():
    if not pending:
        return True
    head, body = pending['body'].split(MARK, 1)
    body = body.rpartition('\n\n⚠️')[0]
    full = '\n'.join([body] + pending['more'])
    symbol, card = make_card(head)
    flags = re.findall(r'^🔻 (.+?) \(-1\)$', head, re.M)
    risks = '\n'.join(f'• {flag}' for flag in flags)
    end = (f'\n{LINE}\n' + (f'🚩 نکات ریسک:\n{risks}\n{LINE}\n' if flags else '')
           + f'🎯 هدف قیمتی (Price Target): {field(full, "Price Target")}'
           f'\n⏳ افق زمانی (Time Horizon): {field(full, "Time Horizon")}\n\n{SIGN}')
    top = f'📊 تحلیل سیگنال | {symbol}\n{LINE}\n'
    text = tidy(full)
    print(head)
    print(text)
    text = re.sub(r'^(موتور|رأی موتورها):.*\n?', '', text, flags=re.M).strip()
    for emoji, label in (('🧭', 'رتبه'), ('📌', 'جمع‌بندی'), ('🔍', 'دلایل و توضیحات')):
        text = text.replace('▪️ ' + label + ':', emoji + ' ' + label + ':')
    for en, fa in (('Sell', 'فروش'), ('Buy', 'خرید'), ('Hold', 'صبر')):
        text = re.sub(r'(رتبه:\s*)' + en + r'\b', r'\g<1>' + fa, text, flags=re.I)
    kept = text.splitlines()
    cut = False
    while kept and len(rtl(top + '\n'.join(kept) + '\n…' + end).encode('utf-8')) > 3800:
        kept.pop()
        cut = True
    explain = top + '\n'.join(kept) + ('\n…' if cut else '') + end
    priority = pending['priority']
    pending.clear()
    first = send(f'♾ Infinity | {symbol}', rtl(card), priority, '')
    second = send(f'📊 تحلیل | {symbol}', rtl(explain), 'default', '')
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
        title, tags = '♾ Infinity', ''
        body = f'🔎 بررسی بازار آغاز شد\n{LINE}\n💎 {body.rstrip(".")}\n⏳ نتیجه به‌زودی اعلام می‌شود.\n\n{SIGN}'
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

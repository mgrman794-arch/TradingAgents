"""Run run_signal, but publish each signal as two right-to-left ntfy messages."""
import datetime as dt
import functools
import json
import os
import re
import sys
import traceback
import urllib.parse
import urllib.request

import run_signal as rs

RLM = '\u200f'
MARK = '🧠 تحلیل TradingAgents\n'
LABELS = {'Rating': 'رتبه', 'Executive Summary': 'جمع‌بندی', 'Investment Thesis': 'دلایل و توضیحات'}
send = rs.notify
pending = {}


def rtl(text):
    return '\n'.join(RLM + line if line.strip() else '' for line in text.splitlines())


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


DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٫', '0123456789.', ',٬')
NUM = r'(\d+(?:\.\d+)?)'
LEVELS = re.compile(r'LEVELS\W*entry\s*=\s*' + NUM + r'\s*(?:-|–|—|to|تا)\s*' + NUM
                    + r'\s*;\s*stop\s*=\s*' + NUM + r'\s*;\s*target\s*=\s*' + NUM, re.I)


def agreed_levels(head, full, symbol):
    """Always returns a direction and levels when there is a fresh live price.

    Models' own levels are used when they are coherent; otherwise levels come from 15M ATR
    and the card says the setup is weak. Without a live price nothing is published.
    """
    try:
        quote = rs.first_quote([symbol], '30m')[1]
        bid, ask = float(quote['bid']), float(quote['ask'])
        if quote['state'] != 'open' or float(quote['age']) > 120:
            raise ValueError('market closed or stale quote')
    except Exception as exc:
        print(f'live quote failed: {exc}')
        return None, 'قیمت لحظه‌ای در دسترس نیست'
    rated = 'SELL' if '(SELL)' in head else 'BUY' if '(BUY)' in head else None
    found = LEVELS.findall(full.translate(DIGITS))
    if found:
        first, second, stop, target = map(float, found[-1])
        low, high = sorted((first, second))
        sell = rated == 'SELL' if rated else target < stop
        mid = (low + high) / 2
        live = bid if sell else ask
        ordered = target < low and high < stop if sell else stop < low and high < target
        alive = target < live < stop if sell else stop < live < target
        near = abs(live - mid) <= abs(mid - stop)
        if ordered and alive and near and abs(target - mid) >= abs(mid - stop):
            waiting = not low <= live <= high
            return (low, high, stop, target, live, sell, waiting, rated is None), ''
    bars = rs._get('/' + rs.urlquote(symbol, safe='') + '/ohlc', {'interval': '15m', 'limit': 50}).get('bars') or []
    bars = sorted((b for b in bars if not b.get('isOpen')), key=lambda b: b['openTime'])[-15:]
    ranges = [max(float(b['high']), float(a['close'])) - min(float(b['low']), float(a['close']))
              for a, b in zip(bars, bars[1:])]
    if not ranges:
        return None, 'داده‌ی کندل در دسترس نیست'
    atr = sum(ranges) / len(ranges)
    if rated:
        sell = rated == 'SELL'
    else:
        sell = float(bars[-1]['close']) < sum(float(b['close']) for b in bars) / len(bars)
    live = bid if sell else ask
    way = -1 if sell else 1
    return (live - atr / 4, live + atr / 4, live - way * atr, live + way * 1.5 * atr,
            live, sell, False, True), ''


FIRST_TARGET = re.compile(r'^\W*(?:هدف|حد سود)\s*(?:ی\s*)?اول[^:\n]{0,40}:\D{0,30}?' + NUM, re.M)


def first_target(plan, levels):
    """First target written in the trade plan, so the card and the plan show the same number."""
    found = FIRST_TARGET.search(plan.translate(DIGITS).replace('**', ''))
    if not found or not levels:
        return None
    low, high, _, target, _, sell, _, _ = levels
    value = float(found.group(1))
    return value if (target < value < low if sell else high < value < target) else None


def make_card(symbol, levels, why, first=None):
    if not levels:
        return (f'⏸ Infinity | سیگنال ارسال نشد ⏸\n{LINE}\n\n💎 نماد: {symbol}\n'
                f'🟡 علت: {why}\n{LINE}\n\n{SIGN}')
    low, high, stop, target, live, sell, waiting, weak = levels
    entry = (low + high) / 2
    ratio = f'{abs(target - entry) / abs(entry - stop):.1f}'.translate(str.maketrans('0123456789.', '۰۱۲۳۴۵۶۷۸۹٫'))
    side = '🔴 نوع معامله: SELL · فروش 📉' if sell else '🟢 نوع معامله: BUY · خرید 📈'
    risk = ('🔥 درجه ریسک: بالا · با حجم کم وارد شوید' if weak
            else '🛡 درجه ریسک: معمول · مدیریت سرمایه الزامی')
    wait = '⏳ ورود فقط وقتی قیمت به محدوده برسد\n' if waiting else ''
    targets = (f'✅ حد سود ۱: {price(first)} (بستن نیمی)\n🏁 حد سود نهایی: {price(target)}' if first
               else f'✅ حد سود نهایی: {price(target)}')
    return (f'🚨🔥 سیگنال جدید Infinity 🔥🚨\n{LINE}\n\n💎 نماد: {symbol}\n{side}\n{LINE}\n\n'
            f'🎯 محدودهٔ ورود: {price(low)} تا {price(high)}\n'
            f'🛑 حد ضرر: {price(stop)}\n{targets}\n{LINE}\n\n'
            f'{wait}💹 قیمت لحظهٔ ارسال: {price(live)}\n'
            f'⚖️ ریسک به ریوارد: ۱ به {ratio}\n{risk}\n'
            f'⚠️ این یک تحلیل است و سود قطعی نیست.\n\n{SIGN}')


@functools.lru_cache(maxsize=None)
def fred_status():
    """One free FRED request per run. The key is never printed."""
    key = os.environ.get('FRED_API_KEY', '').strip()
    if not key:
        return '❌ داده FRED وصل نیست: کلید به ربات نرسیده'
    query = urllib.parse.urlencode({'series_id': 'DFF', 'api_key': key, 'file_type': 'json',
                                    'sort_order': 'desc', 'limit': 1})
    try:
        with urllib.request.urlopen('https://api.stlouisfed.org/fred/series/observations?' + query,
                                    timeout=10) as response:
            latest = json.load(response)['observations'][0]
        return f"✅ داده FRED وصل است (نرخ بهرهٔ فدرال: {latest['value']}٪ در {latest['date']})"
    except Exception as exc:
        code = getattr(exc, 'code', type(exc).__name__)
        print(f'FRED check failed: {code}')
        return f'❌ داده FRED وصل نیست (خطا: {code})'


CALENDAR_URL = 'https://nfs.faireconomy.media/ff_calendar_thisweek.json'  # ForexFactory, free, no key


@functools.lru_cache(maxsize=1)
def calendar_events():
    """This week's economic events, or None when the calendar cannot be read."""
    for attempt in range(2):
        try:
            request = urllib.request.Request(CALENDAR_URL, headers={'User-Agent': 'TradingAgents-Signal/1.0'})
            with urllib.request.urlopen(request, timeout=15) as response:
                return tuple(json.load(response))
        except Exception as exc:
            print(f'calendar attempt {attempt + 1}: {type(exc).__name__} {getattr(exc, "code", "")}')
    return None


def news_report(symbol, now=None):
    """(warning for the next hour or '', news section for the trade plan).

    Only high-impact events of the currencies that move this symbol. An unreadable
    calendar is reported as unknown, never as "no news".
    """
    events = calendar_events()
    unknown = '⚠️ تقویم اقتصادی در دسترس نبود؛ پیش از ورود خودتان خبرها را بررسی کنید.'
    if events is None:
        return '', f'📰 اخبار امروز\n{unknown}'
    now = now or dt.datetime.now(rs.TEHRAN)
    currencies = {'USD'} | {code for code in ('EUR', 'GBP') if code in symbol[:6]}
    today = []
    for event in events:
        try:
            if event['impact'] != 'High' or event['country'] not in currencies:
                continue
            when = dt.datetime.fromisoformat(event['date']).astimezone(rs.TEHRAN)
        except (KeyError, TypeError, ValueError):
            continue
        minutes = (when - now).total_seconds() / 60
        if when.date() == now.date() or 0 <= minutes <= 60:
            today.append((when, minutes, f"{when:%H:%M} | {event['country']} | {event.get('title', '')}"))
    today.sort()
    if not today:
        return '', '📰 اخبار امروز\n✅ امروز خبر پرتأثیری برای این نماد در تقویم نیست.'
    soon = [(minutes, text) for _, minutes, text in today if 0 <= minutes <= 60]
    warning = ''
    if soon:
        warning = ('🚨 هشدار خبر مهم تا یک ساعت آینده\n'
                   + '\n'.join(f'⏰ {text} (حدود {int(minutes)} دقیقه دیگر)' for minutes, text in soon)
                   + '\n⚠️ نوسان شدید محتمل است؛ با احتیاط و حجم کم.')
    lines = [('⏰ ' if 0 <= minutes <= 60 else '✔️ ' if minutes < 0 else '🗓 ') + text
             for _, minutes, text in today]
    state = '🔴 امروز خبر پرتأثیر داریم (ساعت تهران):'
    if not soon:
        state += '\n✅ تا یک ساعت آینده خبری نیست.'
    return warning, '📰 اخبار امروز\n' + state + '\n' + '\n'.join(lines)


PLAN = re.compile(r'^\W*(?:طرح|برنامه)(?:\u200c?ی)?\s+معامل')


def trade_plan(full):
    """Only the trade-plan section: from its last heading to the end of the text."""
    lines = tidy('\n'.join(l for l in full.splitlines() if 'LEVELS' not in l.upper())).splitlines()
    starts = [i for i, line in enumerate(lines) if PLAN.match(line)]
    if not starts:
        return ''
    body = '\n'.join(lines[starts[-1] + 1:])
    return re.sub(r'^(موتور|رأی موتورها):.*\n?', '', body, flags=re.M).strip()


PLAN_ICONS = (  # first match wins, so the longer phrases come first
    ('لغو', '🚫'), ('خروج', '🚪'), ('بدون', '👀'), ('فروش', '🔴'), ('خرید', '🟢'),
    ('پس از', '🔒'), ('انتقال', '🔒'), ('تریگر', '🎯'), ('ماشه', '🎯'), ('حد ضرر', '🛑'), ('هدف اول', '🥇'), ('هدف نهایی', '🏁'),
    ('اندازه', '📦'), ('ریسک', '⚖️'), ('نگهداری', '⏰'),
)


def pretty_plan(plan):
    """One emoji per item and a blank line between items."""
    out = []
    for line in plan.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith('•'):
            text = line.lstrip('• ').strip()
            label = text.split(':', 1)[0]
            icon = next((icon for key, icon in PLAN_ICONS if key in label), '🔹')
            line = f'{icon} {text}'
        out.append(line)
    return '\n\n'.join(out)


def flush():
    if not pending:
        return True
    head, body = pending['body'].split(MARK, 1)
    body = body.rpartition('\n\n⚠️')[0]
    full = '\n'.join([body] + pending['more'])
    symbol = re.search(r'🚨 .*\| (\S+)', head).group(1)
    levels, why = agreed_levels(head, full, symbol)
    plan = trade_plan(full)
    card = make_card(symbol, levels, why, first_target(plan, levels))
    warning, news = news_report(symbol)
    if warning:
        card = f'{warning}\n{LINE}\n{card}'
    print(news)
    print(head)
    print(full)
    print(fred_status())
    sections = []
    if levels and plan:
        note = '⚠️ اگر عددهای طرح با کارت فرق دارند، کارت ملاک است.\n' if levels[-1] else ''
        sections.append(note + pretty_plan(plan))
    elif levels:
        print('trade plan heading not found')
    sections.append(news)  # sent even when there is no plan
    body = f'\n\n{LINE}\n'.join(sections)
    parts = split_message(f'{LINE}\n{body}\n\n{LINE}\n{SIGN}')
    priority = pending['priority']
    pending.clear()
    first = send(f'♾ Infinity | {symbol}', rtl(card), priority, '')
    sent = [first]
    for number, part in enumerate(parts, 1):
        label = f' ({number}/{len(parts)})' if len(parts) > 1 else ''
        sent.append(send(f'🗺 طرح معامله{label} | {symbol}', rtl(part), 'default', ''))
    return all(sent)


def split_message(text, limit=3800):
    """Cut at line ends so every ntfy message fits and nothing is dropped."""
    parts, current = [], ''
    for line in text.splitlines():
        while len(rtl(line).encode('utf-8')) > limit:
            cut = line.rfind(' ', 0, 1200)
            cut = cut if cut > 0 else 1200
            parts += [current] if current else []
            parts.append(line[:cut])
            current, line = '', line[cut:].lstrip()
        joined = current + '\n' + line if current else line
        if len(rtl(joined).encode('utf-8')) > limit:
            parts.append(current)
            current = line
        else:
            current = joined
    return parts + ([current] if current.strip() else [])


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


NO_FORCED_TOOL = 'claude-sonnet-5-6'


def skip_failing_structured_call():
    """Ask Sonnet 5.6 for free text straight away, so each manager is paid for once.

    It rejects the forced tool call behind structured output, so TradingAgents paid for that
    attempt and then asked again as free text. Raising NotImplementedError here is the
    library's own signal to skip structured output.
    """
    try:
        from tradingagents.llm_clients.anthropic_client import NormalizedChatAnthropic as chat
    except ImportError as exc:
        print(f'structured-output patch not applied: {exc}')
        return
    if getattr(chat, '_skips_forced_tool', False):
        return
    original = chat.with_structured_output

    def with_structured_output(self, *args, **kwargs):
        if str(self.model).startswith(NO_FORCED_TOOL):
            raise NotImplementedError(f'{self.model} does not support forced tool calling')
        return original(self, *args, **kwargs)

    chat.with_structured_output = with_structured_output
    chat._skips_forced_tool = True


# 1xAi list prices in toman per million tokens (input, output), read 2026-12-23.
# Update them when the gateway changes its prices; the report is an estimate.
PRICES_TOMAN = {'claude-sonnet-5-6': (586_800, 2_934_000), 'claude-haiku-5-5': (29_340, 146_700)}
usage = []  # one (model, input, output, cache read, cache write) per Claude call; append is thread-safe


def track_usage():
    """Record the tokens of every Claude call, so the run can report what it cost."""
    try:
        from tradingagents.llm_clients.anthropic_client import NormalizedChatAnthropic as chat
    except ImportError as exc:
        print(f'usage tracking not applied: {exc}')
        return
    if getattr(chat, '_tracks_usage', False):
        return
    original = chat.invoke

    def invoke(self, *args, **kwargs):
        message = original(self, *args, **kwargs)
        meta = getattr(message, 'usage_metadata', None) or {}
        details = meta.get('input_token_details') or {}
        written = sum(value or 0 for key, value in details.items() if key.startswith(('cache_creation', 'ephemeral')))
        usage.append((str(self.model), meta.get('input_tokens', 0), meta.get('output_tokens', 0),
                      details.get('cache_read', 0) or 0, written))
        return message

    chat.invoke = invoke
    chat._tracks_usage = True


def call_cost(model, tokens_in, tokens_out, read, written):
    """Toman for one call, or None for a model without a known price."""
    name = next((key for key in PRICES_TOMAN if model.startswith(key)), None)
    if not name:
        return None
    price_in, price_out = PRICES_TOMAN[name]
    # Anthropic's cache ratios, and Haiku 5.5 costs 5x for prompts above 100K tokens.
    read_ratio = 0.05 if 'sonnet' in name else 0.1
    step = 5 if 'haiku' in name and tokens_in > 100_000 else 1
    plain = max(0, tokens_in - read - written)
    return step * (price_in * (plain + read_ratio * read + 1.25 * written) + price_out * tokens_out) / 1_000_000


def cost_report():
    lines, total, unpriced = [], 0.0, False
    for model in sorted({row[0] for row in usage}):
        rows = [row for row in usage if row[0] == model]
        costs = [call_cost(*row) for row in rows]
        unpriced = unpriced or None in costs
        cost = sum(value or 0 for value in costs)
        total += cost
        lines.append(f'🤖 {model}\n📞 {len(rows)} تماس | 📥 {sum(r[1] for r in rows):,} | 📤 {sum(r[2] for r in rows):,} توکن\n'
                     + (f'💵 {cost:,.0f} تومان' if None not in costs else '💵 قیمت این مدل ثبت نشده'))
    note = '\nℹ️ فقط تماس‌های Claude حساب شده است.' if rs.env('TA_PLAN').upper() == 'VIP' else ''
    if rs.analyst_status:
        note += '\n🧩 تحلیلگرها: ' + ' '.join(('✅ ' if ok else '❌ ') + name for name, ok in rs.analyst_status.items())
    return (f"💰 هزینهٔ اجرا | {rs.env('TA_ASSET') or 'GOLD'} | {rs.env('TA_PLAN') or 'NORMAL'}\n{LINE}\n"
            + '\n\n'.join(lines)
            + f"\n{LINE}\n🧾 جمع تقریبی: {total:,.0f} تومان{' (ناقص)' if unpriced else ''}{note}")


def send_cost_report():
    """To the admin only, never to a subscriber who started the run."""
    if not usage:
        return
    text = cost_report()
    print(text)
    admin = rs.env('ADMIN_CHAT_ID')
    title, body = text.split('\n', 1)
    if admin:
        rs.send_telegram(admin, title, rtl(body))
    elif not rs.telegram_chat():  # started on the GitHub site: ntfy is private to the owner
        send(title, rtl(body), 'low', '')


def intraday_instruction(symbol, timeframe, quote):
    track_usage()
    skip_failing_structured_call()  # runs after the library import, before the agents are built
    parts = [base_instruction(symbol, timeframe, quote),
             '\n\nMULTI-TIMEFRAME METHOD (mandatory, top-down, overrides the 30-minute weighting above). '
             'Check 1D, then 4H, 1H, 15M, 5M, using only the verified candles below. A signal is always required: '
             'the rating must be Buy or Sell, never Hold. Pick the side with the stronger 4H, 1H, 15M and 5M '
             'evidence, and say plainly in the text when the setup is weak or goes against the 1D trend. '
             'In the Investment Thesis write one short line for each timeframe.',
             f'\nAll prices must be {symbol} spot prices from this data, never GC=F futures. '
             'The Executive Summary must end with one separate line exactly like '
             '"LEVELS: entry=LOW-HIGH; stop=PRICE; target=PRICE" (Western digits, target at least as far as stop). '
             'These levels are published as the signal: use the same numbers everywhere in your text.',
             '\nThe Investment Thesis must also contain, in Persian, a complete trade plan as short bullet lines '
             '(no tables): entry trigger; stop-loss with its distance in dollars and ATR; first target (close half); '
             'final target (the LEVELS target); position size as a percent of standard size; move the stop to entry '
             'after the first target; reward-to-risk; when to cancel the order; early-exit condition; maximum holding '
             'time; and what to do with no position, an existing Sell, or an existing Buy. Put this plan last in the '
             'Investment Thesis, under a heading line that is exactly «طرح معامله», with nothing after it.']
    for name, interval, count, job in FRAMES:
        try:
            data = candles(symbol, interval, count)
        except Exception as exc:
            print(f'{name} candles unavailable: {exc}')
            data = 'UNAVAILABLE'
        parts.append(f'\n[{name}] {job}. {data}')
    return ''.join(parts)


rs.intraday_instruction = intraday_instruction
rs.TREND_GATE = False
if hasattr(rs, 'SCHEMA_INTRADAY'):
    rs.SCHEMA_INTRADAY['rating'] = ('The rating for a trade held a few hours: Buy or Sell only. Never Hold, '
                                    'Overweight or Underweight. Choose the side with the stronger evidence.')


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
            try:
                flush()
            finally:
                send_cost_report()  # also after a failed run: the tokens were still paid for
    except SystemExit:
        raise
    except Exception as exc:
        traceback.print_exc()
        send('🚨 خطای TradingAgents',
             rtl(f'تحلیل کامل نشد: {type(exc).__name__}: {rs.clip(exc, 600)}\n'
                 'این اعلان سیگنال نیست؛ لاگ Actions را بررسی کنید.'),
             'urgent', 'warning')
        raise SystemExit(1)

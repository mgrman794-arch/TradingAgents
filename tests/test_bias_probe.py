import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bias_probe as bp  # noqa: E402

STEP = 1_800_000
START = 1_700_000_000_000


def series(drift, n=200):
    out, p = [], 100.0
    for i in range(n):
        p *= 1 + drift + (0.0005 if i % 2 else -0.0005)
        out.append(p)
    return out


def rows(closes, with_open_bar=True):
    out = [[START + i * STEP, 0, 0, 0, str(c), 0, START + i * STEP + STEP - 1] for i, c in enumerate(closes)]
    if with_open_bar:
        i = len(closes)
        out.append([START + i * STEP, 0, 0, 0, '999999', 0, START + i * STEP + STEP - 1])
    return out


def now_ms(closes):
    return START + len(closes) * STEP  # the last appended bar is still open


def test_closed_closes_skips_open_bar_and_keeps_order():
    closes = series(0.001, 60)
    assert bp.closed_closes(rows(closes), now_ms(closes)) == closes


def test_closed_closes_ignores_garbage_rows():
    assert bp.closed_closes([None, [], ['x']], 1) == []


def test_direction_is_symmetric():
    up, down = bp.summarize(series(0.002)), bp.summarize(series(-0.002))
    assert all(bp.arrow(up['rets'][h]) == '\u2191' for h in bp.HORIZONS)
    assert all(bp.arrow(down['rets'][h]) == '\u2193' for h in bp.HORIZONS)
    assert up['ema_up'] and not down['ema_up']
    assert up['ema_up_share'] > 0.9 and down['ema_up_share'] < 0.1


def test_too_few_bars_and_flat_market():
    assert bp.summarize(series(0.001, 10)) is None
    flat = bp.summarize([100.0] * 100)
    assert all(bp.arrow(flat['rets'][h]) == '\u2192' for h in bp.HORIZONS)


def test_scan_isolates_failures():
    good, short = series(0.002), series(0.002, 10)

    def fetcher(sym):
        if sym == 'BAD':
            raise TimeoutError('slow')
        return rows(short if sym == 'SHORT' else good)

    ok, err = bp.scan({'A': 'GOOD', 'B': 'BAD', 'C': 'SHORT'}, fetcher, now_ms(good))
    assert list(ok) == ['A']
    assert 'TimeoutError' in err['B'] and 'too few' in err['C']


def test_report_counts():
    ok = {'A': bp.summarize(series(0.002)), 'B': bp.summarize(series(-0.002)), 'C': bp.summarize(series(-0.002))}
    assert bp.verdict(ok) == (1, 2, 0)
    text = bp.report(ok, {})
    assert '1 \u0635\u0639\u0648\u062f\u06cc' in text and '2 \u0646\u0632\u0648\u0644\u06cc' in text

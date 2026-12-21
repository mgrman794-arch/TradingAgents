import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bias_probe as bp  # noqa: E402


class NotFound(RuntimeError):
    pass


def series(drift, n=200):
    out, p = [], 100.0
    for i in range(n):
        p *= 1 + drift + (0.0005 if i % 2 else -0.0005)
        out.append(p)
    return out


def payload(closes):
    t0 = dt.datetime(2026, 12, 1)
    bars = [{'openTime': (t0 + dt.timedelta(minutes=30 * i)).isoformat() + 'Z', 'close': c, 'isOpen': False}
            for i, c in enumerate(closes)]
    bars.reverse()  # the feed is newest-first
    bars.insert(0, {'openTime': '2099-01-01T00:00:00Z', 'close': 999999, 'isOpen': True})
    return {'bars': bars}


def test_parse_closes_oldest_first_and_skips_open_bar():
    closes = series(0.001, 60)
    assert bp.parse_closes(payload(closes)) == closes


def test_direction_is_symmetric():
    up, down = bp.summarize(series(0.002), 2), bp.summarize(series(-0.002), 2)
    assert all(bp.arrow(up['rets'][h]) == '↑' for h in bp.HORIZONS)
    assert all(bp.arrow(down['rets'][h]) == '↓' for h in bp.HORIZONS)
    assert up['ema_up'] and not down['ema_up']
    assert up['ema_up_share'] > 0.9 and down['ema_up_share'] < 0.1


def test_too_few_bars_and_flat_market():
    assert bp.summarize(series(0.001, 10), 2) is None
    flat = bp.summarize([100.0] * 100, 2)
    assert all(bp.arrow(flat['rets'][h]) == '→' for h in bp.HORIZONS)


def test_scan_falls_back_and_reports_errors():
    def get(path, params):
        if 'AAA' in path:
            raise NotFound(path)
        if 'BBB' in path:
            return payload(series(0.002))
        if 'CCC' in path:
            raise TimeoutError('x')
        raise NotFound(path)

    assets = {'X': (('AAA', 'BBB'),), 'Y': (('AAA',),), 'Z': (('CCC',),)}
    ok, err = bp.scan(assets, get, NotFound, {'30m': '30m'})
    assert list(ok) == ['X']
    assert 'Y' in err and 'TimeoutError' in err['Z']


def test_report_counts():
    ok = {'A': bp.summarize(series(0.002), 2), 'B': bp.summarize(series(-0.002), 2),
          'C': bp.summarize(series(-0.002), 2)}
    assert bp.verdict(ok) == (1, 2, 0)
    text = bp.report(ok, {})
    assert '1 صعودی' in text and '2 نزولی' in text

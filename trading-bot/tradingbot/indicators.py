"""Technical indicators. Each returns one value per bar, None until there is enough history.
Value i only ever uses bars 0..i."""
from math import sqrt


def sma(xs, n):
    out, total = [], 0.0
    for i, x in enumerate(xs):
        total += x
        if i >= n:
            total -= xs[i - n]
        out.append(total / n if i >= n - 1 else None)
    return out


def ema(xs, n):
    out, k, value = [], 2 / (n + 1), None
    seen = []
    for x in xs:
        if x is None:
            out.append(None)
            continue
        if value is None:
            seen.append(x)
            if len(seen) == n:
                value = sum(seen) / n
        else:
            value += k * (x - value)
        out.append(value)
    return out


def _wilder(xs, n):
    out, value = [], None
    for i, x in enumerate(xs):
        if i == n - 1:
            value = sum(xs[:n]) / n
        elif i >= n:
            value += (x - value) / n
        out.append(value)
    return out


def rsi(closes, n=14):
    moves = [b - a for a, b in zip(closes, closes[1:])]
    up, down = _wilder([max(m, 0) for m in moves], n), _wilder([max(-m, 0) for m in moves], n)
    out = [None]
    for u, d in zip(up, down):
        out.append(None if u is None else 50.0 if u + d == 0 else 100 * u / (u + d))
    return out


def atr(highs, lows, closes, n=14):
    ranges = [highs[0] - lows[0]] if highs else []
    for h, l, prev in zip(highs[1:], lows[1:], closes):
        ranges.append(max(h - l, abs(h - prev), abs(l - prev)))
    return _wilder(ranges, n)


def macd_histogram(closes, fast=12, slow=26, signal=9):
    line = [None if a is None or b is None else a - b for a, b in zip(ema(closes, fast), ema(closes, slow))]
    return [None if a is None or b is None else a - b for a, b in zip(line, ema(line, signal))]


def bollinger(closes, n=20, width=2):
    mid, lower, upper = sma(closes, n), [], []
    for i, m in enumerate(mid):
        if m is None:
            lower.append(None)
            upper.append(None)
            continue
        dev = sqrt(sum((x - m) ** 2 for x in closes[i - n + 1:i + 1]) / n)
        lower.append(m - width * dev)
        upper.append(m + width * dev)
    return lower, mid, upper


def vwap(highs, lows, closes, volumes, n=20):
    """Rolling volume-weighted average price over the last n bars."""
    value = sma([(h + l + c) / 3 * v for h, l, c, v in zip(highs, lows, closes, volumes)], n)
    volume = sma(volumes, n)
    return [None if a is None else a / b if b > 0 else closes[i] for i, (a, b) in enumerate(zip(value, volume))]


def prior_extreme(xs, n, pick):
    """Highest or lowest of the n bars before this one."""
    return [pick(xs[i - n:i]) if i >= n else None for i in range(len(xs))]

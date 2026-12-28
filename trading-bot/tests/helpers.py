"""Made-up prices for tests only. Nothing here is used by the bot."""
import math

from tradingbot.strategy import Bar

DAY = 86400


def bars_from(closes, seconds=DAY, start=1_700_006_400, volume=100):
    out = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        out.append(Bar(start + i * seconds, o, max(o, c) * 1.005, min(o, c) * 0.995, c, volume * (1 + 0.8 * ((i * 7) % 5 == 0))))
    return out


def wavy(n, drift=0.001, phase=0.0):
    return bars_from([100 * math.exp(drift * i + 0.08 * math.sin(i / 9 + phase) + 0.02 * math.sin(i * 1.7 + phase)) for i in range(n)])


def breakout(n=160):
    """A gentle rise, then a strong close on heavy volume."""
    closes = [100 + i * 0.05 + 1.5 * math.sin(i / 3) for i in range(n - 1)]
    bars = bars_from(closes + [max(closes) + 1.2])
    b = bars[-1]
    bars[-1] = b._replace(high=b.close * 1.001, volume=400)
    return bars

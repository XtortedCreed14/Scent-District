"""Finds trade setups and scores them. A trade needs a named setup, enough agreeing evidence, and a
worthwhile reward after costs. A price that is merely moving matches no setup."""
from dataclasses import asdict, dataclass
from typing import NamedTuple

from . import indicators as I

WARMUP = 120   # bars needed before the first signal
HISTORY = 300  # bars fetched when running live


class Bar(NamedTuple):
    time: int  # start of the bar, unix seconds
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class Signal:
    symbol: str
    side: int          # 1 long, -1 short
    setup: str
    confidence: float  # 0 to 100: share of the evidence that agrees, adjusted by the learned model if there is one
    price: float
    atr: float
    stop: float
    target: float
    reward_risk: float  # after costs
    time: int
    checks: dict
    features: list


@dataclass
class Position:
    symbol: str
    side: int
    qty: float
    entry: float
    stop: float
    target: float
    initial_risk: float  # price distance from entry to the first stop
    risk_cash: float     # planned loss at the first stop, costs included
    entry_fee: float
    opened: int
    setup: str = ""
    confidence: float = 0
    features: list = None
    stop_order_id: str = ""

    def exit_on_price(self, price):
        if (price - self.stop) * self.side <= 0:
            return "stop"
        if (price - self.target) * self.side >= 0:
            return "target"
        return None

    def exit_on_bar(self, bar):
        """Backtest exit: (reason, price) or None. If stop and target are both inside the bar, assume the stop came first."""
        worst, best = (bar.low, bar.high) if self.side > 0 else (bar.high, bar.low)
        if (worst - self.stop) * self.side <= 0:
            gapped = (bar.open - self.stop) * self.side < 0
            return "stop", bar.open if gapped else self.stop
        if (best - self.target) * self.side >= 0:
            return "target", self.target
        return None

    def trailed_stop(self, close, atr, strategy):
        """Once the trade is up by its initial risk, trail behind the close. Never loosens."""
        if (close - self.entry) * self.side < self.initial_risk:
            return self.stop
        trail = close - self.side * strategy.stop_atr * atr
        return max(self.stop, trail) if self.side > 0 else min(self.stop, trail)

    def pnl(self, price):
        return self.side * self.qty * (price - self.entry)


class Indicators:
    def __init__(self, bars):
        self.bars = bars
        c, h, l, v = ([getattr(b, k) for b in bars] for k in ("close", "high", "low", "volume"))
        self.ema_fast, self.ema_slow, self.sma_long = I.ema(c, 12), I.ema(c, 26), I.sma(c, 100)
        self.rsi, self.atr, self.macd = I.rsi(c), I.atr(h, l, c), I.macd_histogram(c)
        self.bb_low, self.bb_mid, self.bb_high = I.bollinger(c)
        self.vwap, self.volume_avg = I.vwap(h, l, c, v), I.sma(v, 20)
        self.high20, self.low20 = I.prior_extreme(h, 20, max), I.prior_extreme(l, 20, min)

    def regime(self, i):
        c = self.bars[i].close
        if self.ema_fast[i] > self.ema_slow[i] and c > self.sma_long[i]:
            return "uptrend"
        if self.ema_fast[i] < self.ema_slow[i] and c < self.sma_long[i]:
            return "downtrend"
        return "mixed"


def _checks(ind, i, s):
    """Evidence for every setup present on bar i, for side s. {setup: {description: (passed, weight)}}"""
    b, p, atr = ind.bars[i], ind.bars[i - 1], ind.atr[i]
    word, over = ("up", "above") if s > 0 else ("down", "below")
    rsi = ind.rsi[i] if s > 0 else 100 - ind.rsi[i]          # mirrored, so 70+ is stretched in our direction
    prev_rsi = ind.rsi[i - 1] if s > 0 else 100 - ind.rsi[i - 1]
    volume = b.volume / ind.volume_avg[i] if ind.volume_avg[i] > 0 else 0
    place = (b.close - b.low) / (b.high - b.low) if b.high > b.low else 0.5
    place = place if s > 0 else 1 - place
    trend = (ind.ema_fast[i] - ind.ema_slow[i]) * s > 0
    long_trend = (b.close - ind.sma_long[i]) * s > 0
    macd_side, macd_turn = ind.macd[i] * s > 0, (ind.macd[i] - ind.macd[i - 1]) * s > 0
    over_vwap = (b.close - ind.vwap[i]) * s > 0
    found = {}

    level = ind.high20[i] if s > 0 else ind.low20[i]
    if (b.close - level) * s > 0:
        found["breakout"] = {
            f"Trend is {word} (EMA 12 vs 26)": (trend, 20),
            f"Long trend is {word} (SMA 100)": (long_trend, 15),
            "Volume at least 1.5x normal": (volume >= 1.5, 25),
            "MACD agrees": (macd_side, 10),
            f"Price {over} VWAP": (over_vwap, 5),
            "RSI strong but not stretched": (50 <= rsi <= 75, 15),
            "Closed near the bar's extreme": (place >= 0.7, 10),
        }
    if trend and (p.close - ind.ema_fast[i - 1]) * s <= 0 and (b.close - ind.ema_fast[i]) * s > 0:
        found["pullback"] = {
            f"Long trend is {word} (SMA 100)": (long_trend, 25),
            "RSI has room to run": (45 <= rsi <= 65, 15),
            "MACD turning our way": (macd_turn, 20),
            f"Price {over} VWAP": (over_vwap, 15),
            "Volume at least normal": (volume >= 1, 15),
            "Closed near the bar's extreme": (place >= 0.6, 10),
        }
    band, prev_band = (ind.bb_low[i], ind.bb_low[i - 1]) if s > 0 else (ind.bb_high[i], ind.bb_high[i - 1])
    if (p.close - prev_band) * s < 0 and (b.close - band) * s > 0:
        found["reversal"] = {
            f"Long trend is {word} (SMA 100)": (long_trend, 30),
            "RSI turning from a stretched low" if s > 0 else "RSI turning from a stretched high": (prev_rsi < 35 and rsi > prev_rsi, 20),
            "MACD turning our way": (macd_turn, 15),
            "Volume at least 1.2x normal": (volume >= 1.2, 15),
            "Closed near the bar's extreme": (place >= 0.6, 10),
            "Room to return to the average": (abs(ind.bb_mid[i] - b.close) >= atr, 10),
        }
    return found


def _features(ind, i, s, setup):
    b, atr = ind.bars[i], ind.atr[i]
    clip = lambda x, m=3: max(-m, min(m, x))
    volume = b.volume / ind.volume_avg[i] if ind.volume_avg[i] > 0 else 0
    return [
        clip(s * (ind.ema_fast[i] - ind.ema_slow[i]) / atr), clip(s * (b.close - ind.sma_long[i]) / atr, 10),
        clip(s * ind.macd[i] / atr), s * (ind.rsi[i] - 50) / 50, clip(s * (b.close - ind.vwap[i]) / atr),
        clip(volume, 5), atr / b.close * 100, float(setup == "breakout"), float(setup == "reversal"),
    ]


def candidates(ind, i, symbol, strategy, cost, allow_short=False):
    """Every setup on bar i, best first, before any quality filter."""
    if i < WARMUP - 1 or not ind.atr[i]:
        return []
    b, atr, out = ind.bars[i], ind.atr[i], []
    for s in (1, -1) if allow_short else (1,):
        for setup, checks in _checks(ind, i, s).items():
            score = 100 * sum(w for ok, w in checks.values() if ok) / sum(w for _, w in checks.values())
            stop, target = b.close - s * strategy.stop_atr * atr, b.close + s * strategy.target_atr * atr
            if stop <= 0 or target <= 0:
                continue
            fees = 2 * cost * b.close
            rr = (strategy.target_atr * atr - fees) / (strategy.stop_atr * atr + fees)
            out.append(Signal(symbol, s, setup, score, b.close, atr, stop, target, rr, b.time,
                              {k: ok for k, (ok, _) in checks.items()}, _features(ind, i, s, setup)))
    return sorted(out, key=lambda x: -x.confidence)


def analyse(ind, i, symbol, strategy, cost, allow_short=False, model=None):
    """Returns (best setup or None, reason it is not tradable or '')."""
    found = candidates(ind, i, symbol, strategy, cost, allow_short)
    if not found:
        return None, "No setup"
    if model:
        for sig in found:
            sig.confidence = model.adjust(sig.confidence, sig.features)
        found.sort(key=lambda x: -x.confidence)
    best = found[0]
    if best.confidence < strategy.min_confidence:
        return best, f"Confidence {best.confidence:.0f} is under {strategy.min_confidence:.0f}"
    if best.reward_risk < strategy.min_reward_risk:
        return best, f"Reward/risk after costs is only {best.reward_risk:.2f}"
    return best, ""


def moved_away(sig, price, strategy):
    return abs(price - sig.price) > strategy.max_chase_atr * sig.atr


def position_from(sig, qty, fill, entry_fee, risk_cash, now, strategy):
    """Stop and target are measured from the real fill."""
    d = strategy.stop_atr * sig.atr
    return Position(sig.symbol, sig.side, qty, fill, fill - sig.side * d, fill + sig.side * strategy.target_atr * sig.atr,
                    d, risk_cash, entry_fee, now, sig.setup, sig.confidence, sig.features)


to_dict = asdict

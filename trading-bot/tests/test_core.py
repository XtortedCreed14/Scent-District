import copy
import math
import os
import random
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from tradingbot import backtest, config, feeds, indicators as I, learning
from tradingbot.risk import Guard, size
from tradingbot.strategy import Bar, Indicators, Position, analyse, candidates
from tests.helpers import DAY, bars_from, breakout, wavy

BASE = tomllib.loads((config.ROOT / "config.toml").read_text())


def cfg(**changes):
    d = copy.deepcopy(BASE)
    for k, v in changes.items():
        d[k] = {**d.get(k, {}), **v} if isinstance(v, dict) else v
    return config.parse(d)


class Settings(unittest.TestCase):
    def test_default_is_paper_and_one_percent(self):
        c = cfg()
        self.assertEqual((c.mode, c.broker, c.risk.risk_per_trade), ("paper", "sim", 0.01))

    def test_dangerous_or_mistyped_settings_are_refused(self):
        for bad in (dict(risk={"risk_per_trade": 0.5}), dict(risk={"max_exposure": 3}), dict(risk={"riskpertrade": 0.01}), dict(mode="real")):
            with self.assertRaises(config.ConfigError):
                cfg(**bad)

    def test_live_needs_the_phrase(self):
        with mock.patch.dict(os.environ, {"LIVE_TRADING_CONFIRM": "yes"}), self.assertRaises(config.ConfigError):
            cfg(mode="live", broker="alpaca")
        with mock.patch.dict(os.environ, {"LIVE_TRADING_CONFIRM": config.LIVE_PHRASE}):
            self.assertEqual(cfg(mode="live", broker="alpaca").mode, "live")
            with self.assertRaises(config.ConfigError):
                cfg(mode="live", broker="sim")


class IndicatorValues(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(I.sma([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])
        self.assertEqual(I.ema([1, 2, 3, 6], 3), [None, None, 2, 4])
        self.assertEqual(I.rsi([1, 2, 3, 4, 5], 3)[-1], 100)
        self.assertAlmostEqual(I.rsi([10, 11, 10, 11, 10], 2)[-1], 37.5)
        self.assertEqual(I.atr([3, 4, 9], [1, 2, 5], [2, 3, 6], 2), [None, 2, 4])
        self.assertAlmostEqual(I.vwap([1, 3], [1, 3], [1, 3], [1, 3], 2)[-1], 2.5)
        low, mid, high = I.bollinger([1, 3], 2)
        self.assertEqual((low[-1], mid[-1], high[-1]), (0, 2, 4))

    def test_never_uses_the_future(self):
        a, b = wavy(300), wavy(300)
        b[200:] = [x._replace(open=1, high=2, low=0.5, close=1, volume=9e6) for x in b[200:]]
        x, y = Indicators(a), Indicators(b)
        for name in vars(x):
            if name != "bars":
                self.assertEqual(getattr(x, name)[:200], getattr(y, name)[:200], name)


class Setups(unittest.TestCase):
    s = config.Strategy()

    def test_breakout_found_with_reasons(self):
        bars = breakout()
        sig, why = analyse(Indicators(bars), len(bars) - 1, "X", self.s, 0.001)
        self.assertEqual((sig.setup, sig.side, why), ("breakout", 1, ""))
        self.assertAlmostEqual(sig.target - sig.price, 2 * (sig.price - sig.stop))

    def test_weak_or_costly_setups_are_refused(self):
        bars = breakout()
        thin = bars[:-1] + [bars[-1]._replace(volume=50)]
        sig, why = analyse(Indicators(thin), len(bars) - 1, "X", config.Strategy(min_confidence=90), 0.001)
        self.assertIn("Confidence", why)
        self.assertIn("Reward/risk", analyse(Indicators(bars), len(bars) - 1, "X", self.s, 0.02)[1])

    def test_movement_without_a_setup_is_not_a_trade(self):
        bars = bars_from([100 - i * 0.2 for i in range(159)] + [72])  # a jump inside a downtrend
        self.assertEqual(analyse(Indicators(bars), 159, "X", self.s, 0)[0], None)

    def test_shorts_mirror_longs(self):
        up = breakout()
        down = [Bar(b.time, 200 - b.open, 200 - b.low, 200 - b.high, 200 - b.close, b.volume) for b in up]
        long = candidates(Indicators(up), 159, "X", self.s, 0, True)[0]
        short = candidates(Indicators(down), 159, "X", self.s, 0, True)[0]
        self.assertEqual((short.setup, short.side, short.confidence), (long.setup, -1, long.confidence))
        self.assertEqual(candidates(Indicators(down), 159, "X", self.s, 0), [])


class Exits(unittest.TestCase):
    def pos(self, side=1):
        return Position("X", side, 1, 100, 100 - 10 * side, 100 + 20 * side, 10, 10, 0, 0)

    def test_stop_assumed_before_target(self):
        self.assertEqual(self.pos().exit_on_bar(Bar(0, 100, 125, 85, 110, 1)), ("stop", 90))
        self.assertEqual(self.pos().exit_on_bar(Bar(0, 80, 85, 75, 80, 1)), ("stop", 80))  # gap
        self.assertEqual(self.pos(-1).exit_on_bar(Bar(0, 100, 105, 79, 85, 1)), ("target", 80))

    def test_trailing_only_tightens(self):
        p, s = self.pos(), config.Strategy()
        self.assertEqual(p.trailed_stop(105, 5, s), 90)
        p.stop = p.trailed_stop(115, 5, s)
        self.assertEqual(p.stop, 105)
        self.assertEqual(p.trailed_stop(111, 5, s), 105)
        self.assertEqual(self.pos(-1).trailed_stop(85, 5, s), 95)


class RiskRules(unittest.TestCase):
    r = config.Risk()

    def test_never_risks_more_than_one_percent(self):
        for distance in (0.5, 2, 5, 20, 60):
            qty, risk, why = size(10000, 100, distance, 0.007, [], {}, self.r)
            self.assertFalse(why)
            self.assertLessEqual(qty * (distance + 1.4), 100.0001)
            self.assertLessEqual(qty * 100, 2500)

    def test_limits_count_open_trades(self):
        held = [Position(str(i), 1, 24, 100, 90, 120, 10, 100, 0, 0) for i in range(4)]
        self.assertIn("Maximum number", size(10000, 100, 5, 0, held, {}, self.r)[2])
        self.assertIn("risk allowance", size(10000, 100, 5, 0, held[:3], {}, self.r)[2])

    def test_daily_limit_locks_until_tomorrow_and_drawdown_until_cleared(self):
        g = Guard()
        self.assertIsNone(g.update(0, 1000, self.r))
        self.assertIsNone(g.update(10, 971, self.r))
        self.assertIn("Daily loss", g.update(20, 970, self.r))
        g.update(30, 1000, self.r)
        self.assertTrue(g.blocked)
        g.update(DAY, 970, self.r)
        self.assertFalse(g.blocked)
        self.assertIn("halted", g.update(DAY + 1, 850, self.r))
        g.update(DAY * 5, 900, self.r)
        self.assertTrue(g.blocked)
        g.clear_halt(900)
        self.assertFalse(g.blocked)


class Backtests(unittest.TestCase):
    def go(self, history, **changes):
        c = cfg(**changes)
        m = c.markets[0]
        return backtest.run(history, {s: m for s in history}, c)

    def test_books_balance_and_risk_is_respected(self):
        r = self.go({"A": wavy(900), "B": wavy(900, 0.0005, 2)}, strategy={"min_confidence": 50}, risk={"max_drawdown": 0.5})
        self.assertGreater(r["count"], 10)
        self.assertAlmostEqual(r["final"] - 10000, sum(t["pnl"] for t in r["trades"]), places=6)
        self.assertGreater(min(t["r"] for t in r["trades"] if t["reason"] == "stop"), -1.6)  # beyond -1 only through gaps

    def test_changing_the_future_does_not_change_the_past(self):
        a, b = wavy(900), wavy(900)
        b[600:] = [x._replace(open=1, high=1.1, low=0.9, close=1) for x in b[600:]]
        cut = a[600].time
        past = lambda bars: [t for t in self.go({"A": bars}, strategy={"min_confidence": 50})["trades"] if t["closed"] < cut]
        self.assertGreater(len(past(a)), 3)
        self.assertEqual(past(a), past(b))


class Learning(unittest.TestCase):
    def data(self, real):
        rng, out = random.Random(1), []
        for i in range(600):
            x = [rng.gauss(0, 1) for _ in range(9)]
            p = 1 / (1 + math.exp(-2 * x[0])) if real else 0.4
            out.append((i * 10, i * 10 + 5, x, int(rng.random() < p)))
        return out

    def test_kept_only_when_it_helps_on_unseen_trades(self):
        model, report = learning.train(self.data(True))
        self.assertTrue(report["adopted"])
        self.assertGreater(model.adjust(70, [2] + [0] * 8), 70)
        self.assertLess(model.adjust(70, [-2] + [0] * 8), 70)
        self.assertIsNone(learning.train(self.data(False))[0])
        self.assertIsNone(learning.train(self.data(True)[:50])[0])

    def test_saved_and_loaded(self):
        with tempfile.TemporaryDirectory() as d:
            model, report = learning.train(self.data(True))
            learning.save(Path(d) / "m.json", model, report)
            self.assertEqual(learning.load(Path(d) / "m.json"), (model, report))


class Data(unittest.TestCase):
    def test_unfinished_duplicate_and_broken_bars_are_dropped(self):
        good = Bar(0, 2, 3, 1, 2, 5)
        rows = [good._replace(time=60), good, good, good._replace(time=120, high=1.5), good._replace(time=180)]
        self.assertEqual([b.time for b in feeds.tidy(rows, 60, 200, 10)], [0, 60])

    def test_coinbase_pages_cover_every_bar_once(self):
        now, asked = 86400 * 20000 + 5000, []

        def fake(method, url, headers=None, params=None, **k):
            start, end = feeds.parse_time(params["start"]), feeds.parse_time(params["end"])
            times = range(int(start), int(end) + 1, DAY)
            self.assertLessEqual(len(times), 300)
            asked.extend(times)
            return [[t, 1, 3, 2, 2, 9] for t in reversed(times)]

        with mock.patch.object(feeds, "request", fake), mock.patch.object(feeds.time, "time", lambda: now), mock.patch.object(feeds.time, "sleep"):
            bars = feeds.Coinbase().bars("BTC-USD", DAY, 700)
        self.assertEqual(len(bars), 700)
        self.assertEqual(bars[-1].time, 86400 * 19999)
        self.assertEqual(len(asked), len(set(asked)))
        self.assertEqual((bars[0].low, bars[0].high), (1, 3))

    def test_alpaca_and_oanda_formats(self):
        with mock.patch.object(feeds, "request", lambda *a, **k: {"bars": [{"t": "2026-01-05T05:00:00Z", "o": 2, "h": 3, "l": 1, "c": 2, "v": 7}], "next_page_token": None}):
            self.assertEqual(feeds.AlpacaStocks("u", {}).bars("SPY", DAY, 10)[0].volume, 7)
        candle = lambda done: {"complete": done, "volume": 4, "time": "1700000000.000000000", "mid": dict(o="1.1", h="1.3", l="1.0", c="1.2")}
        with mock.patch.dict(os.environ, {"OANDA_PRACTICE_TOKEN": "x"}), mock.patch.object(feeds, "request", lambda *a, **k: {"candles": [candle(True), candle(False)]}):
            o = feeds.Oanda()
            self.assertEqual(o.bars("EUR_USD", 3600, 5), [Bar(1700000000, 1.1, 1.3, 1.0, 1.2, 4)])
            self.assertEqual(o.quote("EUR_USD"), (1.2, 1700000000))

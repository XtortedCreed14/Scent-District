"""Plays real past prices through the live engine at high speed, so you can watch it work.
Signals come from daily (or configured) bars; stops and targets are checked against real hourly prices."""
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor

from . import feeds
from .strategy import HISTORY

HOUR = 3600


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class ReplayFeed:
    """Answers like a live feed, but only ever shows what was known at the replay's current time."""
    def __init__(self, clock, bars, hours):
        self.clock, self.history, self.hours = clock, bars, hours
        self.ends = {s: [b.time + HOUR for b in h] for s, h in hours.items()}

    def is_open(self, now):
        return True

    def quote(self, symbol):
        i = bisect_right(self.ends[symbol], self.clock()) - 1
        if i < 0:
            raise ValueError("no price yet")
        return feeds.Quote(self.hours[symbol][i].close, self.ends[symbol][i])

    def bars(self, symbol, seconds, count):
        now = self.clock()
        return [b for b in self.history[symbol] if b.time + seconds <= now][-count:]


def load(cfg, days, clock):
    """Crypto only: it is the one market open every hour. Returns (feed, first tick, last tick)."""
    if any(m.cls != "crypto" for m in cfg.markets):
        raise ValueError("Replay supports crypto only. Remove other markets from config.toml first.")
    source, jobs = feeds.make("crypto", "paper"), [(s, m.seconds) for m in cfg.markets for s in m.symbols]
    with ThreadPoolExecutor(3) as pool:
        hours = dict(zip([s for s, _ in jobs], pool.map(lambda j: source.bars(j[0], HOUR, days * 24), jobs)))
        bars = dict(zip([s for s, _ in jobs], pool.map(lambda j: source.bars(j[0], j[1], days * 86400 // j[1] + HISTORY), jobs)))
    first, last = min(h[0].time for h in hours.values()) + HOUR, max(h[-1].time for h in hours.values()) + HOUR
    return ReplayFeed(clock, bars, hours), first, last


def play(engine, clock, first, last, seconds):
    """Runs every hour from first to last, spread over about `seconds` of real time."""
    steps, began = int((last - first) // HOUR) + 1, time.time()
    for i in range(steps):
        if engine.stopping:
            return
        clock.now = first + i * HOUR + 10  # just after the hour, when its bar has closed
        engine.tick()
        wait = began + seconds * (i + 1) / steps - time.time()
        if wait > 0:
            time.sleep(wait)

"""Market data. Prices come only from the exchange or broker; nothing is filled in or made up."""
import os
import time
from datetime import datetime, timezone
from typing import NamedTuple

from .config import ConfigError
from .net import NetError, request
from .strategy import Bar

STALE_SECONDS = 300


class Quote(NamedTuple):
    price: float
    time: float

    def stale(self, now):
        return now - self.time > STALE_SECONDS


def parse_time(text):
    """2026-01-02T03:04:05.123456789Z to unix seconds."""
    return datetime.fromisoformat(text[:19]).replace(tzinfo=timezone.utc).timestamp()


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def key(name):
    value = os.environ.get(name, "")
    if not value:
        raise ConfigError(f"{name} is missing. Add it to .env")
    return value


def tidy(bars, seconds, now, count):
    """Sorted, unique, closed bars with believable prices."""
    good = {b.time: b for b in bars if b.time + seconds <= now and 0 < b.low <= min(b.open, b.close) and max(b.open, b.close) <= b.high}
    return [good[t] for t in sorted(good)][-count:]


class Coinbase:
    url = "https://api.exchange.coinbase.com"

    def is_open(self, now):
        return True

    def quote(self, symbol):
        d = request("GET", f"{self.url}/products/{symbol}/ticker")
        return Quote(float(d["price"]), parse_time(d["time"]))

    def bars(self, symbol, seconds, count):
        now, page, out = time.time(), 300, []
        end = now // seconds * seconds  # start of the bar still forming
        start = end - count * seconds
        while start < end:
            stop = min(start + (page - 1) * seconds, end)
            rows = request("GET", f"{self.url}/products/{symbol}/candles",
                           params=dict(granularity=seconds, start=iso(start), end=iso(stop)))
            out += [Bar(int(t), o, h, l, c, v) for t, l, h, o, c, v in rows]
            start = stop + seconds
            if start < end:
                time.sleep(0.15)
        return tidy(out, seconds, now, count)


class AlpacaStocks:
    url = "https://data.alpaca.markets"

    def __init__(self, broker_url, headers):
        self.broker_url, self.headers = broker_url, headers

    def is_open(self, now):
        return bool(request("GET", f"{self.broker_url}/v2/clock", self.headers)["is_open"])

    def quote(self, symbol):
        d = request("GET", f"{self.url}/v2/stocks/{symbol}/trades/latest", self.headers, dict(feed="iex"))["trade"]
        return Quote(float(d["p"]), parse_time(d["t"]))

    def bars(self, symbol, seconds, count):
        now, out, token = time.time(), [], None
        # Markets are open about 1 hour in 5, and about 5 days in 7.
        start = now - count * seconds * (1.6 if seconds == 86400 else 5.5) - 7 * 86400
        while len(out) < count:
            params = dict(timeframe="1Day" if seconds == 86400 else "1Hour", start=iso(start), limit=min(10000, count + 5),
                          adjustment="all", feed="iex", sort="desc")
            if token:
                params["page_token"] = token
            d = request("GET", f"{self.url}/v2/stocks/{symbol}/bars", self.headers, params)
            out += [Bar(int(parse_time(b["t"])), b["o"], b["h"], b["l"], b["c"], b["v"]) for b in d.get("bars") or []]
            token = d.get("next_page_token")
            if not token:
                break
        return tidy(out, seconds, now, count)


class Oanda:
    url = "https://api-fxpractice.oanda.com"
    names = {3600: "H1", 14400: "H4", 86400: "D"}

    def __init__(self):
        self.headers = {"Authorization": f"Bearer {key('OANDA_PRACTICE_TOKEN')}", "Accept-Datetime-Format": "UNIX"}

    def is_open(self, now):
        # Closed from about 17:00 New York time Friday to Sunday. The later of the two UTC hours is not used on
        # Friday, so near the close a stale price is what stops trading.
        d = datetime.fromtimestamp(now, timezone.utc)
        return not (d.weekday() == 5 or d.weekday() == 4 and d.hour >= 22 or d.weekday() == 6 and d.hour < 22)

    def _candles(self, symbol, **params):
        return request("GET", f"{self.url}/v3/instruments/{symbol}/candles", self.headers, params)["candles"]

    def quote(self, symbol):
        rows = self._candles(symbol, granularity="S5", count=1, price="M")
        if not rows:
            raise NetError(f"No price for {symbol}")
        return Quote(float(rows[-1]["mid"]["c"]), float(rows[-1]["time"]))

    def bars(self, symbol, seconds, count):
        rows = self._candles(symbol, granularity=self.names[seconds], count=min(count + 1, 5000), price="M")
        out = [Bar(int(float(c["time"])), *(float(c["mid"][k]) for k in "ohlc"), c["volume"]) for c in rows if c["complete"]]
        return tidy(out, seconds, time.time(), count)


def alpaca_login(mode):
    kind = "LIVE" if mode == "live" else "PAPER"
    url = "https://api.alpaca.markets" if mode == "live" else "https://paper-api.alpaca.markets"
    return url, {"APCA-API-KEY-ID": key(f"ALPACA_{kind}_KEY_ID"), "APCA-API-SECRET-KEY": key(f"ALPACA_{kind}_SECRET_KEY")}


def make(cls, mode):
    if cls == "crypto":
        return Coinbase()
    return Oanda() if cls == "forex" else AlpacaStocks(*alpaca_login(mode))

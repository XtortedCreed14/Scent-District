"""The live loop, a pretend Alpaca server, the dashboard and alerts. Nothing here touches the internet."""
import base64
import json
import os
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from tradingbot import brokers, dashboard, net, replay
from tradingbot.config import ConfigError
from tradingbot.engine import Engine
from tradingbot.feeds import Quote
from tradingbot.notify import Notifier
from tradingbot.strategy import Bar
from tradingbot.store import SingleInstance, Store
from tests.helpers import DAY, breakout
from tests.test_core import cfg


class Feed:
    def __init__(self, bars):
        self.all, self.price, self.now, self.open, self.fail, self.age = bars, bars[-1].close, bars[-1].time + DAY + 60, True, False, 0

    def is_open(self, now):
        return self.open

    def quote(self, sym):
        if self.fail:
            raise net.NetError("offline")
        return Quote(self.price, self.now - self.age)

    def bars(self, sym, seconds, count):
        return [b for b in self.all if b.time + seconds <= self.now][-count:]


class LiveCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.feed, self.sent = Feed(breakout()), []
        self.e = self.engine()

    def engine(self, broker=None, **changes):
        c = cfg(markets=[dict(**{"class": "crypto"}, symbols=["BTC-USD"], fee=0.001, slippage=0.0005)], **changes)
        notifier = mock.Mock(enabled=True, send=lambda kind, msg: self.sent.append(kind))
        store = Store(Path(self.dir.name) / "t.db")
        self.addCleanup(store.db.close)
        e = Engine(c, broker or brokers.SimBroker(10000), {"crypto": self.feed}, store, notifier, Path(self.dir.name) / "m.json", clock=lambda: self.feed.now)
        e.trained = 1e18  # no background training in tests
        return e

    def step(self, price=None, seconds=30):
        self.feed.price = price or self.feed.price
        self.feed.now += seconds
        self.e.tick()


class Loop(LiveCase):
    def test_opens_once_with_stop_and_target_then_takes_profit(self):
        self.e.tick()
        p = self.e.positions["BTC-USD"]
        self.assertTrue(p.stop < p.entry < p.target)
        self.assertLessEqual(p.risk_cash, 100.01)
        self.step(p.target + 0.01)
        self.assertEqual(self.e.positions, {})
        for _ in range(3):
            self.step(self.feed.all[-1].close)  # price returns, but this bar was already used
        self.assertEqual(self.e.positions, {})
        self.assertEqual(self.sent, ["opportunity", "opened", "target"])
        t = self.e.store.trades()
        self.assertEqual(len(t), 1)
        self.assertAlmostEqual(self.e.broker.balance - 10000, t[0]["pnl"], places=6)

    def test_restart_remembers_everything(self):
        self.e.tick()
        before, balance = self.e.positions, self.e.broker.balance
        self.e = self.engine()
        self.assertEqual((self.e.positions, self.e.broker.balance), (before, balance))
        self.step(before["BTC-USD"].stop - 0.01)
        self.assertEqual(self.sent[-1], "stop")
        self.e = self.engine()
        self.step(self.feed.all[-1].close)
        self.assertEqual(self.e.positions, {})

    def test_does_not_chase(self):
        self.step(self.feed.price * 1.05)
        self.assertEqual(self.e.positions, {})
        self.assertIn("too far", self.e.analysis["BTC-USD"]["decision"])

    def test_pause_blocks_entries_but_not_stops(self):
        self.e.command("pause")
        self.e.tick()
        self.assertEqual(self.e.positions, {})
        self.e.command("resume")
        self.step()
        self.assertEqual(len(self.e.positions), 1)
        self.e.command("pause")
        self.step(self.e.positions["BTC-USD"].stop * 0.99)
        self.assertEqual(self.e.positions, {})

    def test_manual_close(self):
        self.e.tick()
        self.e.command("close", "BTC-USD")
        self.step()
        self.assertEqual(self.e.store.trades()[0]["reason"], "manual")

    def test_daily_limit_closes_everything(self):
        self.e.tick()
        self.e.guard.day_start = self.e.equity / 0.96
        self.step()
        self.assertEqual(self.e.positions, {})
        self.assertTrue(self.e.guard.locked)
        self.assertIn("risk", self.sent)

    def test_outage_and_stale_prices_never_trade_and_recover(self):
        self.feed.fail = True
        self.e.tick(); self.step()
        self.assertEqual((self.e.positions, self.sent.count("error")), ({}, 1))
        self.feed.fail, self.feed.age = False, 900
        self.step()
        self.assertEqual(self.e.positions, {})
        self.feed.age = 0
        self.step()
        self.assertEqual(len(self.e.positions), 1)

    def test_closed_market_waits(self):
        self.feed.open = False
        self.e.tick()
        self.assertEqual(self.e.positions, {})
        self.feed.open = True
        self.step()
        self.assertEqual(len(self.e.positions), 1)

    def test_only_one_bot(self):
        path = Path(self.dir.name) / "lock"
        first = SingleInstance(path)
        with self.assertRaises(RuntimeError):
            SingleInstance(path)
        first.file.close()


class Replay(LiveCase):
    def test_shows_only_what_was_known_and_trades(self):
        clock, days = replay.Clock(), self.feed.all
        end = days[-1].time + DAY
        hours = [Bar(days[-1].time + h * 3600, *[days[-1].close * (1 + max(0, h - 24) * 0.005)] * 4, 1) for h in range(48)]
        feed = replay.ReplayFeed(clock, {"BTC-USD": days}, {"BTC-USD": hours})
        clock.now = end - 1
        self.assertEqual(feed.bars("BTC-USD", DAY, 500), days[:-1])
        self.assertEqual(feed.quote("BTC-USD").time, end - 3600)
        self.e.feeds, self.e.clock = {"crypto": feed}, clock
        replay.play(self.e, clock, hours[0].time + 3600, hours[-1].time + 3600, 0)
        self.assertEqual([t["reason"] for t in self.e.store.trades()], ["target"])
        self.assertGreaterEqual(self.e.store.trades()[0]["opened"], end)


class FakeAlpaca:
    """Enough of Alpaca's order API to test against. Written from its documentation, not a recording of it."""
    def __init__(self):
        self.orders, self.position, self.price, self.reject_stops, self.drop_reply, self.seen = {}, 0.0, 100.0, False, False, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def handle_any(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                outer.seen.append((self.command, self.path, body, self.headers.get("APCA-API-KEY-ID")))
                code, out = outer.answer(self.command, self.path, body)
                if code is None:
                    self.close_connection = True
                    return
                data = json.dumps(out).encode() if out is not None else b""
                self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            do_GET = do_POST = do_DELETE = do_PATCH = handle_any
            def log_message(self, *a): pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs=dict(poll_interval=0.01), daemon=True).start()

    def fill(self, o):
        q = float(o["qty"])
        o.update(status="filled", filled_qty=o["qty"], filled_avg_price=str(self.price))
        self.position = round(self.position + (q * 0.9975 if o["side"] == "buy" else -q), 9)

    def answer(self, method, path, body):
        if path == "/v2/account": return 200, dict(equity="10000", cash="10000")
        if path == "/v2/positions": return 200, [dict(symbol="BTCUSD", qty=str(self.position))] if self.position > 1e-6 else []
        if path.startswith("/v2/assets/"):
            assert path == "/v2/assets/BTC%2FUSD", path
            return 200, dict(min_trade_increment="0.000001", price_increment="0.01")
        if method == "POST":
            if body["type"] != "market" and self.reject_stops: return 422, dict(message="no")
            o = dict(body, id=f"o{len(self.orders)}", status="new", filled_qty="0", filled_avg_price=None)
            self.orders[o["id"]] = o
            if body["type"] == "market": self.fill(o)
            if self.drop_reply:
                self.drop_reply = False
                return None, None
            return 200, o
        if "by_client_order_id" in path:
            cid = path.split("client_order_id=")[1]
            return next(((200, o) for o in self.orders.values() if o["client_order_id"] == cid), (404, {}))
        o = self.orders.get(re.sub(".*/", "", path))
        if not o: return 404, {}
        if method == "DELETE":
            if o["status"] != "new": return 422, {}
            o["status"] = "canceled"
            return 204, None
        if method == "PATCH":
            new = dict(o, **body, id=f"o{len(self.orders)}")
            self.orders[new["id"]] = new
            o.update(status="replaced", replaced_by=new["id"])
            return 200, new
        return 200, o


class Alpaca(LiveCase):
    def setUp(self):
        self.api = FakeAlpaca()
        self.addCleanup(self.api.server.server_close)
        self.addCleanup(self.api.server.shutdown)
        super().setUp()
        self.api.price = self.feed.price
        self.e = self.make()

    def make(self):
        return self.engine(brokers.AlpacaBroker(self.api.url, {"APCA-API-KEY-ID": "secret-key"}, wait=1))

    def engine(self, broker=None, **changes):
        e = super().engine(broker, **changes)
        if broker:
            e.cfg.broker = "alpaca"
        return e

    def resting(self):
        return [o for o in self.api.orders.values() if o["type"] != "market" and o["status"] == "new"]

    def test_entry_leaves_a_stop_at_alpaca_for_what_is_really_held(self):
        self.e.tick()
        (stop,), p = self.resting(), self.e.positions["BTC-USD"]
        self.assertAlmostEqual(float(stop["qty"]), self.api.position, places=5)
        self.assertAlmostEqual(float(stop["stop_price"]), p.stop, delta=0.02)
        self.step()
        self.assertFalse(self.e.paused)

    def test_manual_close_cancels_the_stop_and_sells_all(self):
        self.e.tick()
        self.e.command("close", "BTC-USD")
        self.step()
        self.assertEqual((self.e.positions, self.resting()), ({}, []))
        self.assertAlmostEqual(self.api.position, 0, places=5)

    def test_stop_filled_at_alpaca_is_noticed(self):
        self.e.tick()
        self.api.price *= 0.95
        self.api.fill(self.resting()[0])
        self.step()
        self.assertEqual((self.e.positions, self.sent[-1], self.e.paused), ({}, "stop", False))

    def test_moved_stop_is_followed(self):
        self.e.tick()
        p = self.e.positions["BTC-USD"]
        p.stop_order_id = self.e.broker.move_stop(self.e.markets["BTC-USD"], p, p.stop + 1)
        p.stop += 1
        self.step()
        self.assertEqual([o["id"] for o in self.resting()], [p.stop_order_id])

    def test_no_stop_means_no_position(self):
        self.api.reject_stops = True
        self.e.tick()
        self.assertEqual(self.e.positions, {})
        self.assertAlmostEqual(self.api.position, 0, places=5)
        self.assertIn("error", self.sent)

    def test_lost_reply_never_doubles_the_order(self):
        self.api.drop_reply = True
        self.e.tick()
        self.assertEqual(sum(o["side"] == "buy" for o in self.api.orders.values()), 1)
        self.assertEqual(len(self.e.positions), 1)

    def test_unknown_holding_pauses_trading(self):
        self.api.position = 3
        self.e.tick()
        self.assertTrue(self.e.paused)
        self.assertEqual(self.api.orders, {})

    def test_errors_do_not_contain_keys(self):
        with self.assertRaises(net.NetError) as c:
            self.e.broker._call("GET", "/v2/orders/none")
        self.assertNotIn("secret-key", str(c.exception))


class Web(LiveCase):
    def start(self, **env):
        with mock.patch.dict(os.environ, {"PORT": "8931", "DASHBOARD_PASSWORD": "", "DASHBOARD_HOST": "", **env}):
            server = dashboard.serve(self.e)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def call(self, path, body=None, **headers):
        req = urllib.request.Request("http://127.0.0.1:8931" + path, json.dumps(body).encode() if body else None, {k.replace("_", "-"): v for k, v in headers.items()})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    def test_local_access_and_cross_site_protection(self):
        self.e.tick()
        self.start()
        code, body = self.call("/api/state")
        s = json.loads(body)
        self.assertEqual((code, s["status"], len(s["positions"])), (200, "running", 1))
        self.assertEqual(self.call("/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.call("/api/command", {"name": "pause"})[0], 403)
        self.assertEqual(self.call("/api/command", {"name": "explode"}, X_Trading_Bot="1")[0], 400)
        self.assertEqual(self.call("/api/command", {"name": "pause"}, X_Trading_Bot="1")[0], 202)
        self.step()
        self.assertTrue(self.e.paused)

    def test_password(self):
        with self.assertRaises(ConfigError):
            self.start(DASHBOARD_HOST="0.0.0.0")
        self.start(DASHBOARD_PASSWORD="a-long-password")
        login = lambda p: "Basic " + base64.b64encode(f"me:{p}".encode()).decode()
        self.assertEqual(self.call("/")[0], 401)
        self.assertEqual(self.call("/", Authorization=login("wrong"))[0], 401)
        self.assertEqual(self.call("/", Authorization=login("a-long-password"))[0], 200)


class Alerts(unittest.TestCase):
    def test_both_channels(self):
        calls = []
        env = {"NTFY_TOPIC": "topic", "DISCORD_WEBHOOK_URL": "https://discord.example/hook"}
        with mock.patch.dict(os.environ, env), mock.patch("tradingbot.notify.request", lambda m, url, body: calls.append((url, body))):
            Notifier().deliver("stop", "BTC closed")
        self.assertEqual(calls[0][1]["title"], "Stop-loss hit")
        self.assertIn("BTC closed", calls[1][1]["content"])


if __name__ == "__main__":
    unittest.main()

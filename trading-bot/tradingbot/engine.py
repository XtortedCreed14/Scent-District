"""The live loop. One thread owns all trading state; the dashboard only reads snapshots and queues commands."""
import json
import logging
import queue
import threading
import time
from dataclasses import asdict

from . import learning
from .backtest import stats
from .brokers import OrderError
from .net import NetError
from .risk import Guard, size
from .strategy import HISTORY, WARMUP, Indicators, Position, analyse, moved_away, position_from

log = logging.getLogger("bot")
RETRAIN = 7 * 86400
TRAIN_BARS = {3600: 5000, 14400: 4000, 21600: 3000, 86400: 2000}
ERRORS = (NetError, OrderError, KeyError, ValueError, TypeError)


class Engine:
    def __init__(self, cfg, broker, feeds, store, notifier, model_path, clock=time.time):
        self.cfg, self.broker, self.feeds, self.store = cfg, broker, feeds, store
        self.notifier, self.model_path, self.clock = notifier, model_path, clock
        self.markets = {s: m for m in cfg.markets for s in m.symbols}
        self.commands, self.wake, self.stopping = queue.Queue(), threading.Event(), False
        self.prices, self.quotes, self.analysis, self.next_check, self.alerted = {}, {}, {}, {}, {}
        self.open_now, self.equity, self.trained, self.training = {}, None, 0, False
        self.model, self.model_report = learning.load(model_path)
        self.started, self.snapshot = clock(), "{}"

        s = store.load() or {}
        self.positions = {k: Position(**v) for k, v in s.get("positions", {}).items()}
        self.guard = Guard(**s.get("guard", {}))
        self.acted = s.get("acted", {})        # last bar acted on, per symbol: one decision per bar, even after a restart
        self.paused, self.flatten = s.get("paused", False), s.get("flatten", False)
        self.initial = s.get("initial")
        if "balance" in s:
            broker.balance = s["balance"]

    # ---- saving and reporting

    def save(self, trade=None):
        state = dict(positions={k: asdict(p) for k, p in self.positions.items()}, guard=asdict(self.guard), acted=self.acted,
                     paused=self.paused, flatten=self.flatten, initial=self.initial)
        if hasattr(self.broker, "balance"):
            state["balance"] = self.broker.balance
        self.store.save(state, trade)

    def event(self, kind, message):
        (log.error if kind == "error" else log.info)("%s: %s", kind, message)
        self.store.add_event(self.clock(), kind, message)
        self.notifier.send(kind, message)

    def problem(self, where, error):
        """Alerts once an hour per place, so an outage is not a flood."""
        now = self.clock()
        if now - self.alerted.get(where, -1e9) > 3600:
            self.alerted[where] = now
            self.event("error", f"{where}: {error}")
        else:
            log.warning("%s: %s", where, error)

    # ---- main loop

    def run(self):
        self.event("info", f"Bot started. {'REAL MONEY' if self.cfg.mode == 'live' else 'Paper trading'}, broker: {self.cfg.broker}")
        while not self.stopping:
            try:
                self.tick()
            except Exception as e:  # the loop must survive anything, because it is guarding open positions
                log.exception("Unexpected error")
                self.problem("Unexpected error", f"{type(e).__name__}: {e}")
            self.wake.wait(self.cfg.poll_seconds)
            self.wake.clear()
        self.event("info", "Bot stopped")

    def stop(self):
        self.stopping = True
        self.wake.set()

    def command(self, name, symbol=None):
        self.commands.put((name, symbol))
        self.wake.set()

    def tick(self):
        self.refresh_prices()
        self.run_commands()
        self.manage_positions()
        account_ok = self.check_account()
        self.find_trades(account_ok)
        self.save()
        self.maybe_train()
        self.publish()

    def refresh_prices(self):
        now, self.quotes = self.clock(), {}
        for market in self.cfg.markets:
            feed = self.feeds[market.cls]
            try:
                self.open_now[market.cls] = feed.is_open(now)
            except ERRORS as e:
                self.open_now[market.cls] = False
                self.problem(f"{market.cls} market hours", e)
            if not self.open_now[market.cls]:
                continue
            for sym in market.symbols:
                try:
                    q = feed.quote(sym)
                    if not q.price > 0:
                        raise ValueError("unusable price")
                    if q.stale(now):
                        log.warning("%s: last price is %d seconds old, ignoring it", sym, now - q.time)
                        if sym in self.positions:
                            self.problem(f"{sym} price", "Price is out of date, so this open position cannot be checked")
                        continue
                    self.quotes[sym] = self.prices[sym] = q.price
                except ERRORS as e:
                    self.problem(f"{sym} price", e)

    # ---- positions

    def manage_positions(self):
        for sym, pos in list(self.positions.items()):
            if sym not in self.markets:
                self.problem(sym, "Open position is no longer in config.toml. Put the symbol back so it can be managed.")
                continue
            market = self.markets[sym]
            try:
                fill = self.broker.stopped_out(market, pos)
                if fill:
                    self.record_close(pos, fill, "stop")
                    continue
                price = self.quotes.get(sym)
                if price is None:
                    continue
                reason = "loss limit" if self.flatten else pos.exit_on_price(price)
                if reason:
                    self.close(pos, price, reason)
                elif self.cfg.broker == "alpaca" and not pos.stop_order_id:
                    pos.stop_order_id = self.broker.move_stop(market, pos, pos.stop)
            except ERRORS as e:
                self.problem(f"{sym} position", e)
        if self.flatten and not self.positions:
            self.flatten = False

    def close(self, pos, price, reason):
        self.record_close(pos, self.broker.close(self.markets[pos.symbol], pos, price), reason)

    def record_close(self, pos, fill, reason):
        net = pos.side * fill.qty * (fill.price - pos.entry) - fill.fee - pos.entry_fee * fill.qty / pos.qty
        trade = dict(symbol=pos.symbol, side=pos.side, setup=pos.setup, confidence=pos.confidence, opened=pos.opened, closed=self.clock(),
                     entry=pos.entry, exit=fill.price, qty=fill.qty, pnl=net, r=net / pos.risk_cash, reason=reason, features=pos.features)
        if fill.qty < pos.qty * 0.99:  # part of it is still open: keep managing the rest
            left = pos.qty - fill.qty
            pos.entry_fee, pos.risk_cash = pos.entry_fee * left / pos.qty, pos.risk_cash * left / pos.qty
            pos.qty, pos.stop_order_id = left, ""
        else:
            del self.positions[pos.symbol]
        self.save(trade)
        kind = reason if reason in ("stop", "target") else "closed"
        self.event(kind, f"Closed {pos.symbol} at {fill.price:,.6g} ({reason}). {'Made' if net >= 0 else 'Lost'} ${abs(net):,.2f}")

    # ---- account limits

    def check_account(self):
        """Returns True if it is safe to consider new trades."""
        try:
            self.equity = self.broker.equity(list(self.positions.values()), self.prices)
            wrong = self.broker.mismatches(list(self.positions.values()), list(self.markets))
        except ERRORS as e:
            self.problem("Account", e)
            return False
        if self.initial is None:
            self.initial = self.equity
        now = self.clock()
        self.store.add_equity(now, self.equity)
        message = self.guard.update(now, self.equity, self.cfg.risk)
        if message:
            self.event("risk", message)
            self.flatten = True
            self.save()
            self.manage_positions()
        if wrong:
            if not self.paused:
                self.paused = True
                self.event("error", "New trades are paused because positions do not match. Holdings the bot does not know about have no stop. Fix it at Alpaca, then press Resume. " + "; ".join(wrong))
            return False
        return True

    # ---- signals

    def find_trades(self, account_ok):
        ideas = []
        for sym, market in self.markets.items():
            try:
                self.analyse_new_bar(sym, market)
            except ERRORS as e:
                self.problem(f"{sym} history", e)
            a = self.analysis.get(sym)
            if a and a["tradable"] and self.acted.get(sym, 0) < a["bar"]:
                ideas.append(a)
        for a in sorted(ideas, key=lambda a: -a["signal"].confidence):
            self.consider(a, account_ok)

    def analyse_new_bar(self, sym, market):
        now = self.clock()
        if now < self.next_check.get(sym, 0):
            return
        self.next_check[sym] = now + 300
        bars = self.feeds[market.cls].bars(sym, market.seconds, HISTORY)
        if len(bars) < WARMUP:
            self.analysis[sym] = dict(symbol=sym, bar=0, tradable=False, signal=None, decision=f"Only {len(bars)} bars of history; {WARMUP} needed")
            return
        i, last = len(bars) - 1, bars[-1]
        next_close = last.time + 2 * market.seconds
        if next_close > now:
            self.next_check[sym] = next_close + 5
        old = self.analysis.get(sym)
        if old and old["bar"] == last.time:
            return
        ind = Indicators(bars)
        pos = self.positions.get(sym)
        if pos and last.time + market.seconds > pos.opened:
            stop = pos.trailed_stop(last.close, ind.atr[i], self.cfg.strategy)
            if stop != pos.stop:
                pos.stop_order_id = self.broker.move_stop(market, pos, stop)
                pos.stop = stop
                self.save()
                self.event("info", f"{sym} stop moved to {stop:,.6g}")
        sig, why = analyse(ind, i, sym, self.cfg.strategy, market.cost, market.allow_short, self.model)
        self.analysis[sym] = dict(symbol=sym, bar=last.time, tradable=bool(sig and not why), signal=sig, decision=why, regime=ind.regime(i),
                                  rsi=ind.rsi[i], macd=ind.macd[i] / ind.atr[i], volatility=ind.atr[i] / last.close,
                                  volume=last.volume / ind.volume_avg[i] if ind.volume_avg[i] else 0,
                                  vwap=last.close / ind.vwap[i] - 1, close=last.close)
        if sig and not why and self.acted.get(sym, 0) < last.time and sym not in self.positions:
            self.event("opportunity", f"{sym} {'long' if sig.side > 0 else 'short'} {sig.setup}, confidence {sig.confidence:.0f}, reward/risk {sig.reward_risk:.1f}")

    def consider(self, a, account_ok):
        sig, sym, cfg = a["signal"], a["symbol"], self.cfg
        market, price = self.markets[sym], self.quotes.get(sym)

        def skip(why, final=True):
            a["decision"] = why
            if final:
                self.acted[sym] = a["bar"]
                log.info("%s skipped: %s", sym, why)

        if sym in self.positions:
            return skip("Already holding this")
        if self.guard.blocked:
            return skip("Loss limit reached")
        if self.paused:
            return skip("Paused", final=False)
        if price is None or not account_ok:
            return skip("Waiting for the market or a fresh price", final=False)
        if moved_away(sig, price, cfg.strategy):
            return skip("Price has already moved too far")
        qty, risk_cash, why = size(self.equity, price, cfg.strategy.stop_atr * sig.atr, market.cost, list(self.positions.values()), self.prices, cfg.risk)
        if why:
            return skip(why)
        try:
            cash = self.broker.buying_power()
        except ERRORS as e:
            self.problem("Account", e)
            return skip("Could not check the cash balance", final=False)
        if cash is not None and qty * price * (1 + market.cost) > cash:
            return skip("Not enough cash")
        # Saved before ordering: after a crash the bot may miss a trade but never doubles one.
        self.acted[sym] = a["bar"]
        self.save()
        try:
            fill = self.broker.open(market, sym, sig.side, qty, price, price - sig.side * cfg.strategy.stop_atr * sig.atr)
        except ERRORS as e:
            a["decision"] = "Order failed"
            return self.event("error", str(e))
        pos = position_from(sig, fill.qty, fill.price, fill.fee, risk_cash * fill.qty / qty, self.clock(), cfg.strategy)
        pos.stop_order_id = fill.stop_order_id
        self.positions[sym] = pos
        a["decision"] = "Trade opened"
        self.save()
        self.event("opened", f"{'Bought' if sig.side > 0 else 'Sold short'} {fill.qty:.6g} {sym} at {fill.price:,.6g}. "
                             f"Stop {pos.stop:,.6g}, target {pos.target:,.6g}, risking ${pos.risk_cash:,.2f}")

    # ---- manual override

    def run_commands(self):
        while True:
            try:
                name, sym = self.commands.get_nowait()
            except queue.Empty:
                return
            if name in ("pause", "resume"):
                self.paused = name == "pause"
                self.event("info", "New trades paused by you" if self.paused else "Trading resumed by you")
            elif name == "clear_halt" and self.guard.halted and self.equity:
                self.guard.clear_halt(self.equity)
                self.event("info", "Halt cleared by you")
            elif name in ("close", "close_all"):
                if name == "close_all":
                    self.paused = True
                    self.event("info", "Close all pressed. New trades are paused.")
                for pos in list(self.positions.values()):
                    if name == "close" and pos.symbol != sym:
                        continue
                    price = self.quotes.get(pos.symbol)
                    if price is None:
                        self.event("error", f"{pos.symbol} was not closed: its market is closed or has no fresh price. Try again when it opens.")
                        continue
                    try:
                        self.close(pos, price, "manual")
                    except ERRORS as e:
                        self.event("error", f"{pos.symbol} was not closed: {e}")
            self.save()

    # ---- learning

    def maybe_train(self):
        if self.training or self.clock() - self.trained < RETRAIN:
            return
        self.training, self.trained = True, self.clock()
        own = [(t["opened"], t["closed"], t["features"], int(t["pnl"] > 0)) for t in self.store.trades() if t.get("features")]
        threading.Thread(target=self.train, args=(own,), daemon=True).start()

    def train(self, own=()):
        try:
            data = list(own)
            for sym, market in self.markets.items():
                bars = self.feeds[market.cls].bars(sym, market.seconds, TRAIN_BARS[market.seconds])
                data += learning.samples(sym, bars, market, self.cfg.strategy)
            model, report = learning.train(data)
            learning.save(self.model_path, model, report)
            self.model, self.model_report = model, report
            log.info("Learning: %s", report)
        except Exception as e:
            log.warning("Learning failed, keeping the previous model: %s", e)
        finally:
            self.training = False

    # ---- dashboard

    def publish(self):
        trades, now = self.store.trades(), self.clock()
        status = ("halted" if self.guard.halted else "locked" if self.guard.locked else "paused" if self.paused else "running")
        if self.equity is None:
            status = "no account"
        rows = []
        for sym, market in self.markets.items():
            a = self.analysis.get(sym, {})
            sig = a.get("signal")
            rows.append({**{k: a.get(k) for k in ("bar", "regime", "rsi", "macd", "volatility", "volume", "vwap", "decision", "tradable")},
                         "symbol": sym, "cls": market.cls, "timeframe": market.timeframe, "open": self.open_now.get(market.cls, False), "price": self.prices.get(sym),
                         "signal": asdict(sig) if sig else None})
        positions = [{**asdict(p), "price": self.prices.get(p.symbol), "pnl": p.pnl(self.prices[p.symbol]) - p.entry_fee if p.symbol in self.prices else None}
                     for p in self.positions.values()]
        day_pnl = self.equity - self.guard.day_start if self.equity is not None else None
        self.snapshot = json.dumps(dict(
            time=now, poll=self.cfg.poll_seconds, started=self.started, mode=self.cfg.mode, broker=self.cfg.broker, status=status,
            equity=self.equity, day_pnl=day_pnl, day_start=self.guard.day_start, total_pnl=self.equity - self.initial if self.equity is not None else None,
            initial=self.initial, limits=asdict(self.cfg.risk), peak=self.guard.peak, min_confidence=self.cfg.strategy.min_confidence, positions=positions, markets=rows,
            trades=[{k: v for k, v in t.items() if k != "features"} for t in trades[-50:][::-1]], stats=stats(trades),
            events=self.store.events(), curve=self.store.equity(), learning=self.model_report, alerts=self.notifier.enabled))

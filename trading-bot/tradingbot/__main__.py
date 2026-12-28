import argparse
import logging
import os
import signal
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import backtest, brokers, config, dashboard, feeds, learning, replay
from .engine import TRAIN_BARS, Engine
from .net import NetError
from .notify import Notifier
from .store import SingleInstance, Store


def data_dir():
    return Path(os.environ.get("BOT_DATA_DIR") or config.ROOT / "data")


def setup_logs():
    data_dir().mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    root = logging.getLogger("bot")
    root.setLevel(logging.INFO)
    for h in (logging.StreamHandler(), RotatingFileHandler(data_dir() / "bot.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")):
        h.setFormatter(fmt)
        root.addHandler(h)


def make_engine(cfg):
    broker = brokers.SimBroker(cfg.starting_balance) if cfg.broker == "sim" else brokers.AlpacaBroker(*feeds.alpaca_login(cfg.mode))
    sources = {m.cls: feeds.make(m.cls, cfg.mode) for m in cfg.markets}
    # Separate files, so paper results can never mix with real ones.
    return Engine(cfg, broker, sources, Store(data_dir() / f"{cfg.mode}-{cfg.broker}.db"), Notifier(), data_dir() / "model.json")


def cmd_run(cfg, args):
    lock = SingleInstance(data_dir() / "bot.lock")  # held until exit
    setup_logs()
    engine = make_engine(cfg)
    server = dashboard.serve(engine)
    print(f"{'*** REAL MONEY ***' if cfg.mode == 'live' else 'Paper trading'}. Dashboard: http://{server.server_address[0]}:{server.server_address[1]}  Ctrl+C stops the bot.")
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: engine.stop())
    engine.run()
    server.shutdown()
    del lock


def percent(x):
    return "n/a" if x is None else f"{x:.1%}"


def show(title, r):
    day = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
    num = lambda x: "n/a" if x is None else f"{x:.2f}"
    print(f"\n{title}: {day(r['start'])} to {day(r['end'])}")
    print(f"  Bot       {percent(r['total_return']):>8}   worst drop {percent(r['max_drawdown'])}")
    print(f"  Just hold {percent(r['hold_return']):>8}   (equal split across the symbols)")
    print(f"  {r['count']} trades, {percent(r['win_rate'])} won, average win/loss {num(r['reward_risk'])}, "
          f"profit factor {num(r['profit_factor'])}, average result {num(r['average_r'])}R")
    if r["halted"]:
        print("  HALTED: hit the maximum drawdown and stopped trading")


def fetch(cfg, count=None):
    out = {}
    for m in cfg.markets:
        feed = feeds.make(m.cls, cfg.mode)
        for sym in m.symbols:
            out[sym] = feed.bars(sym, m.seconds, count or TRAIN_BARS[m.seconds])
            print(f"{sym}: {len(out[sym])} bars")
    return out


def cmd_backtest(cfg, args):
    history, markets = fetch(cfg, args.bars), {s: m for m in cfg.markets for s in m.symbols}
    full = backtest.run(history, markets, cfg)
    show("Whole period", full)
    split = full["start"] + (full["end"] - full["start"]) * 0.7
    show("Last 30% on its own", backtest.run(history, markets, cfg, start=split))
    by = {}
    for t in full["trades"]:
        by.setdefault(t["setup"], []).append(t)
    print("\nBy setup:")
    for name, ts in sorted(by.items()):
        s = backtest.stats(ts)
        print(f"  {name:9} {s['count']:4} trades, {percent(s['win_rate'])} won, average {s['average_r']:+.2f}R")
    print("\nRule scores only, without the learned model. Past results do not predict future ones.")


def cmd_replay(cfg, args):
    if not 1 <= args.days <= 1500:
        raise ValueError("days must be from 1 to 1500")
    # Pretend money in its own file, no alerts, and no learned model: it would have seen this period already.
    cfg.mode, cfg.broker, clock = "replay", "sim", replay.Clock()
    lock = SingleInstance(data_dir() / "replay.lock")
    path = data_dir() / "replay.db"
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    print(f"Downloading {args.days} days of real prices...")
    feed, clock.now, last = replay.load(cfg, args.days, clock)
    notifier = Notifier()
    notifier.topic = notifier.discord = ""
    engine = Engine(cfg, brokers.SimBroker(cfg.starting_balance), {"crypto": feed}, Store(path), notifier, data_dir() / "replay-no-model.json", clock)
    engine.trained = float("inf")
    server = dashboard.serve(engine)
    print(f"REPLAY of past prices. Dashboard: http://{server.server_address[0]}:{server.server_address[1]}")
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: engine.stop())
    replay.play(engine, clock, clock.now, last, args.seconds)
    day = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
    trades = engine.store.trades()
    for t in trades:
        print(f"{day(t['opened'])} to {day(t['closed'])}  {t['symbol']:9} {t['setup']:9} {t['reason']:10} {t['pnl']:+9.2f}")
    hold = sum(h[-1].close / h[0].close - 1 for h in feed.hours.values()) / len(feed.hours)
    print(f"Ended at ${engine.equity:,.2f} ({engine.equity / engine.initial - 1:+.1%}) with {len(trades)} closed and {len(engine.positions)} open trades. "
          f"Just holding: {hold:+.1%} before costs.")
    if engine.guard.halted:
        print("HALTED: hit the maximum drawdown and stopped trading")
    if not args.exit and not engine.stopping:
        print("Replay finished. The dashboard stays up until you press Ctrl+C.")
        while not engine.stopping:
            time.sleep(0.5)
    server.shutdown()
    del lock


def cmd_learn(cfg, args):
    history, data = fetch(cfg), []
    for m in cfg.markets:
        for sym in m.symbols:
            data += learning.samples(sym, history[sym], m, cfg.strategy)
    model, report = learning.train(data)
    learning.save(data_dir() / "model.json", model, report)
    for k, v in report.items():
        print(f"{k}: {v}")


def cmd_check(cfg, args):
    print(f"Settings are valid. Mode: {cfg.mode}, broker: {cfg.broker}")
    for m in cfg.markets:
        feed = feeds.make(m.cls, cfg.mode)
        q = feed.quote(m.symbols[0])
        print(f"{m.cls}: connected. {m.symbols[0]} {q.price:g}, {time.time() - q.time:.0f} seconds ago")
    if cfg.broker == "alpaca":
        print(f"Alpaca {cfg.mode} account: ${brokers.AlpacaBroker(*feeds.alpaca_login(cfg.mode)).equity([], {}):,.2f}")
    if Notifier().enabled and args.alert:
        Notifier().deliver("opened", "Test alert. No trade was made.")
        print("Test alert sent")


def main():
    p = argparse.ArgumentParser(prog="python -m tradingbot")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="start the bot and dashboard").set_defaults(fn=cmd_run)
    b = sub.add_parser("backtest", help="test the strategy on past prices")
    b.add_argument("--bars", type=int, help="bars of history per symbol")
    b.set_defaults(fn=cmd_backtest)
    r = sub.add_parser("replay", help="watch the bot trade real past prices at high speed (crypto)")
    r.add_argument("--days", type=int, default=365)
    r.add_argument("--seconds", type=float, default=300, help="how long the replay should take")
    r.add_argument("--exit", action="store_true", help="exit when finished")
    r.set_defaults(fn=cmd_replay)
    sub.add_parser("learn", help="train the model now (the bot also does this weekly)").set_defaults(fn=cmd_learn)
    c = sub.add_parser("check", help="test settings and connections")
    c.add_argument("--alert", action="store_true", help="also send a test alert")
    c.set_defaults(fn=cmd_check)
    args = p.parse_args()
    try:
        args.fn(config.load(), args)
    except (config.ConfigError, NetError, RuntimeError, ValueError, OSError) as e:
        sys.exit(f"Error: {e}")


if __name__ == "__main__":
    main()

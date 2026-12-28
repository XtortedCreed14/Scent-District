"""Replays history through the same strategy, sizing and loss limits the live bot uses.
Signals come from closed bars and fill at the next bar's open, with fees and slippage."""
from .risk import Guard, size
from .strategy import WARMUP, Indicators, analyse, moved_away, position_from


def run(history, markets, cfg, start=None):
    """history: {symbol: bars}. markets: {symbol: Market}. start: first unix time allowed to trade."""
    s, r = cfg.strategy, cfg.risk
    inds = {sym: Indicators(b) for sym, b in history.items()}
    events = sorted((b.time, sym, i) for sym, bars in history.items() for i, b in enumerate(bars)
                    if i >= WARMUP and (start is None or b.time >= start))
    if not events:
        raise ValueError("Not enough price history to backtest")
    balance, positions, prices, guard, trades, curve = cfg.starting_balance, {}, {}, Guard(), [], []
    guard.update(events[0][0], balance, r)
    equity = lambda: balance + sum(p.pnl(prices[p.symbol]) for p in positions.values())

    def close(sym, price, reason, time):
        nonlocal balance
        p, m = positions.pop(sym), markets[sym]
        fill = price * (1 - p.side * m.slippage)
        fee = fill * p.qty * m.fee
        balance += p.pnl(fill) - fee
        net = p.pnl(fill) - fee - p.entry_fee
        trades.append(dict(symbol=sym, side=p.side, setup=p.setup, opened=p.opened, closed=time, entry=p.entry, exit=fill,
                           qty=p.qty, pnl=net, r=net / p.risk_cash, reason=reason))

    k = 0
    while k < len(events):
        now, group = events[k][0], []
        while k < len(events) and events[k][0] == now:
            group.append(events[k][1:])
            k += 1
        for sym, i in group:
            prices[sym] = history[sym][i].open
        guard.update(now, equity(), r)
        ideas = []
        for sym, i in group:
            if sym in positions or guard.blocked:
                continue
            m = markets[sym]
            sig, why = analyse(inds[sym], i - 1, sym, s, m.cost, m.allow_short)
            if sig and not why and not moved_away(sig, prices[sym], s):
                ideas.append(sig)
        for sig in sorted(ideas, key=lambda x: -x.confidence):
            m, price = markets[sig.symbol], prices[sig.symbol]
            qty, risk_cash, _ = size(equity(), price, s.stop_atr * sig.atr, m.cost, list(positions.values()), prices, r)
            if qty:
                fill = price * (1 + sig.side * m.slippage)
                fee = fill * qty * m.fee
                balance -= fee
                positions[sig.symbol] = position_from(sig, qty, fill, fee, risk_cash, now, s)
        for sym, i in group:
            bar = history[sym][i]
            if sym in positions:
                hit = positions[sym].exit_on_bar(bar)
                if hit:
                    close(sym, hit[1], hit[0], now)
                else:
                    p = positions[sym]
                    p.stop = p.trailed_stop(bar.close, inds[sym].atr[i], s)
            prices[sym] = bar.close
        if guard.update(now, equity(), r):
            for sym in list(positions):
                close(sym, prices[sym], "loss limit", now)
        curve.append((now, equity()))
    for sym in list(positions):
        close(sym, prices[sym], "end of test", now)
    curve[-1] = (now, balance)

    holds = []
    for sym, m in markets.items():
        bars = [b for i, b in enumerate(history.get(sym, [])) if i >= WARMUP and (start is None or b.time >= start)]
        if bars:
            holds.append(bars[-1].close / bars[0].open * (1 - m.cost) / (1 + m.cost) - 1)
    return dict(curve=curve, trades=trades, halted=guard.halted, start=curve[0][0], end=now, final=balance,
                total_return=balance / cfg.starting_balance - 1, max_drawdown=drawdown([v for _, v in curve]),
                hold_return=sum(holds) / len(holds), **stats(trades))


def drawdown(values):
    peak = worst = 0
    for v in values:
        peak = max(peak, v)
        worst = max(worst, 1 - v / peak)
    return worst


def stats(trades):
    wins, losses = [t["pnl"] for t in trades if t["pnl"] > 0], [-t["pnl"] for t in trades if t["pnl"] <= 0]
    avg = lambda xs: sum(xs) / len(xs) if xs else None
    return dict(count=len(trades), win_rate=len(wins) / len(trades) if trades else None,
                reward_risk=avg(wins) / avg(losses) if wins and losses and sum(losses) else None,
                profit_factor=sum(wins) / sum(losses) if sum(losses) else None,
                average_r=avg([t["r"] for t in trades]))

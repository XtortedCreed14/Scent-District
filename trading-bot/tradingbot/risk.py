"""Position sizing and account-level loss limits."""
from dataclasses import dataclass


def size(equity, price, stop_distance, cost, positions, prices, r):
    """Returns (quantity, planned loss at the stop, reason for refusing or '')."""
    if equity <= 0 or price <= 0 or stop_distance <= 0:
        return 0, 0, "Invalid price or stop"
    if len(positions) >= r.max_open_positions:
        return 0, 0, "Maximum number of positions open"
    open_risk = sum(p.risk_cash for p in positions)
    budget = min(equity * r.risk_per_trade, equity * r.max_open_risk - open_risk)
    if budget <= 0:
        return 0, 0, "Open trades already use the risk allowance"
    exposure = sum(p.qty * prices.get(p.symbol, p.entry) for p in positions)
    # Leave room for the entry cost so the position never needs borrowed money.
    room = min(equity * r.max_position, equity * r.max_exposure - exposure) / (1 + cost)
    per_unit = stop_distance + 2 * cost * price
    qty = min(budget / per_unit, room / price)
    if qty * price < 10:
        return 0, 0, "Position would be under $10"
    return qty, qty * per_unit, ""


@dataclass
class Guard:
    """Daily loss limit and maximum drawdown. Saved to disk, so a restart does not reset them."""
    day: int = -1
    day_start: float = 0
    peak: float = 0
    locked: bool = False   # until the next UTC day
    halted: bool = False   # until a person clears it

    def update(self, now, equity, r):
        """Call often. Returns a message when a limit is newly hit."""
        day = int(now // 86400)
        if day != self.day:
            self.day, self.day_start, self.locked = day, equity, False
        self.peak = max(self.peak, equity)
        if not self.halted and equity <= self.peak * (1 - r.max_drawdown):
            self.halted = True
            return f"Account is down {1 - equity / self.peak:.1%} from its peak. Trading is halted until you clear it."
        if not self.locked and not self.halted and equity <= self.day_start * (1 - r.daily_loss_limit):
            self.locked = True
            return f"Daily loss limit reached ({1 - equity / self.day_start:.1%}). No new trades until tomorrow (UTC)."
        return None

    @property
    def blocked(self):
        return self.halted or self.locked

    def clear_halt(self, equity):
        self.halted, self.peak = False, equity

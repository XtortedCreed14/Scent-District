"""Loads and checks config.toml and .env. Bad settings stop the bot before it can trade."""
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE_PHRASE = "I ACCEPT REAL MONEY RISK"
SECONDS = {"1h": 3600, "4h": 14400, "6h": 21600, "1d": 86400}
TIMEFRAMES = {"crypto": ("1h", "6h", "1d"), "stocks": ("1h", "1d"), "forex": ("1h", "4h", "1d")}


class ConfigError(Exception):
    pass


@dataclass
class Risk:
    risk_per_trade: float = 0.01
    daily_loss_limit: float = 0.03
    max_drawdown: float = 0.15
    max_open_risk: float = 0.03
    max_open_positions: int = 4
    max_position: float = 0.25
    max_exposure: float = 1.0


@dataclass
class Strategy:
    min_confidence: float = 70
    stop_atr: float = 2.0
    target_atr: float = 4.0
    min_reward_risk: float = 1.3
    max_chase_atr: float = 0.5


@dataclass
class Market:
    cls: str
    symbols: list
    timeframe: str = "1d"
    fee: float = 0.0
    slippage: float = 0.0005
    allow_short: bool = False

    @property
    def seconds(self):
        return SECONDS[self.timeframe]

    @property
    def cost(self):
        return self.fee + self.slippage


@dataclass
class Config:
    mode: str = "paper"
    broker: str = "sim"
    starting_balance: float = 10000
    poll_seconds: float = 30
    risk: Risk = field(default_factory=Risk)
    strategy: Strategy = field(default_factory=Strategy)
    markets: list = field(default_factory=list)


def load_env(path=ROOT / ".env"):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, eq, value = line.strip().partition("=")
        if eq and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _build(cls, data, where):
    unknown = set(data) - set(cls.__dataclass_fields__)
    if unknown:
        raise ConfigError(f"Unknown setting in {where}: {', '.join(sorted(unknown))}")
    return cls(**data)


def parse(data):
    data = dict(data)
    risk = _build(Risk, data.pop("risk", {}), "[risk]")
    strategy = _build(Strategy, data.pop("strategy", {}), "[strategy]")
    markets = []
    for m in data.pop("markets", []):
        m = dict(m)
        m["cls"] = m.pop("class", None)
        markets.append(_build(Market, m, "[[markets]]"))
    cfg = _build(Config, data, "config.toml")
    cfg.risk, cfg.strategy, cfg.markets = risk, strategy, markets
    check(cfg)
    return cfg


def check(cfg):
    def need(ok, msg):
        if not ok:
            raise ConfigError(msg)

    r, s = cfg.risk, cfg.strategy
    need(cfg.mode in ("paper", "live"), 'mode must be "paper" or "live"')
    need(cfg.broker in ("sim", "alpaca"), 'broker must be "sim" or "alpaca"')
    need(cfg.starting_balance > 0, "starting_balance must be above 0")
    need(5 <= cfg.poll_seconds <= 300, "poll_seconds must be from 5 to 300")
    need(0 < r.risk_per_trade <= 0.02, "risk_per_trade must be above 0 and at most 0.02 (2%)")
    need(0 < r.daily_loss_limit <= 0.10, "daily_loss_limit must be above 0 and at most 0.10")
    need(0 < r.max_drawdown <= 0.50, "max_drawdown must be above 0 and at most 0.50")
    need(r.risk_per_trade <= r.max_open_risk <= 0.10, "max_open_risk must be from risk_per_trade to 0.10")
    need(isinstance(r.max_open_positions, int) and r.max_open_positions >= 1, "max_open_positions must be 1 or more")
    need(0 < r.max_position <= r.max_exposure <= 1.0, "max_position must be at most max_exposure, and max_exposure at most 1.0")
    need(0 <= s.min_confidence <= 100, "min_confidence must be from 0 to 100")
    need(s.stop_atr > 0 and s.target_atr > 0, "stop_atr and target_atr must be above 0")
    need(s.min_reward_risk >= 1, "min_reward_risk must be 1 or more")
    need(s.max_chase_atr > 0, "max_chase_atr must be above 0")
    need(cfg.markets, "Add at least one [[markets]] section")
    seen = set()
    for m in cfg.markets:
        need(m.cls in TIMEFRAMES, "market class must be crypto, stocks or forex")
        need(m.timeframe in TIMEFRAMES[m.cls], f"{m.cls} timeframe must be one of {', '.join(TIMEFRAMES[m.cls])}")
        need(m.symbols, f"{m.cls} has no symbols")
        need(0 <= m.fee < 0.05 and 0 <= m.slippage < 0.05, "fee and slippage must be from 0 to 0.05")
        need(not m.allow_short or m.cls == "forex", "allow_short is only supported for forex")
        need(cfg.broker == "sim" or m.cls != "forex", 'forex only works with broker = "sim"')
        for sym in m.symbols:
            need(sym not in seen, f"{sym} is listed twice")
            seen.add(sym)
            need(sym.replace("-", "").replace("_", "").replace(".", "").isalnum(), f"{sym} is not a valid symbol")
            need(m.cls != "crypto" or sym.endswith("-USD"), f"{sym}: crypto symbols must look like BTC-USD")
            need(m.cls != "forex" or sym.endswith("_USD"), f"{sym}: forex pairs must look like EUR_USD")
    if cfg.mode == "live":
        need(cfg.broker == "alpaca", 'mode = "live" needs broker = "alpaca"')
        need(os.environ.get("LIVE_TRADING_CONFIRM") == LIVE_PHRASE,
             f'Real money is locked. To unlock it, set LIVE_TRADING_CONFIRM={LIVE_PHRASE} in .env')


def load(path=ROOT / "config.toml"):
    load_env()
    try:
        return parse(tomllib.loads(Path(path).read_text()))
    except (tomllib.TOMLDecodeError, TypeError, AttributeError) as e:
        raise ConfigError(f"config.toml could not be read: {e}") from None

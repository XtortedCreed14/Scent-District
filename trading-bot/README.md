# Trading bot

Watches crypto, stock and forex prices, scores trade setups, manages risk, and places trades by itself. It has a dashboard and phone alerts. It starts in **paper trading**: real prices, pretend money.

**It is not proven to make money.** On about five years of daily crypto prices to 27 December 2026, the default settings lost 5.7% after costs and hit the 15% drawdown halt. Holding the same five coins lost 64%. On the last 30% of that period the bot lost 7.3%. The coins were picked today, so these results leave out coins that failed. Do not use real money unless your own backtests and months of paper trading give you a reason to.

## Install and launch

You need Python 3.11 or newer. There is nothing else to install.

    cd trading-bot
    python -m tradingbot check      # tests settings and connections
    python -m tradingbot backtest   # tests the strategy on past prices
    python -m tradingbot run        # starts the bot and dashboard

Open http://localhost:8080. Crypto works straight away with no account. On some computers the command is `python3`.

## Watch a replay

    python -m tradingbot replay --days 365 --seconds 300

This plays the last year of real crypto prices through the bot in about five minutes, so you can watch it trade on the dashboard. It is labelled as a replay, uses its own file, and sends no alerts. Only one dashboard can use a port, so stop the bot first or set `PORT`. Prices are checked hourly, not every 30 seconds.

## Configure

Everything except keys is in `config.toml`, with comments. For keys, copy `.env.example` to `.env` and fill in what you use. Git ignores `.env`. Restart the bot after any change.

| Market | Prices from | What you need |
|---|---|---|
| Crypto | Coinbase | Nothing |
| Stocks | Alpaca (IEX feed) | Free Alpaca paper keys |
| Forex | OANDA | Free OANDA practice token. Simulated trades only |

To add stocks or forex, remove the `#` marks from that section of `config.toml`.

**Phone alerts:** install the free ntfy app, subscribe to a long random topic name, and put the same name in `NTFY_TOPIC`. Anyone who knows the name can read the alerts. Test with `python -m tradingbot check --alert`.

## Connect an exchange

1. Create an account at alpaca.markets and generate **paper** keys.
2. Put them in `.env` as `ALPACA_PAPER_KEY_ID` and `ALPACA_PAPER_SECRET_KEY`.
3. Set `broker = "alpaca"` in `config.toml` and run `check`, then `run`.

The bot now sends orders to your Alpaca paper account, with a stop order resting at Alpaca for every position. Use an account only the bot trades in. If the holdings do not match what the bot expects, it pauses.

### Real money

Off by default, and it takes all three of these: `mode = "live"` with `broker = "alpaca"`, separate `ALPACA_LIVE_...` keys, and `LIVE_TRADING_CONFIRM=I ACCEPT REAL MONEY RISK` in `.env`. Paper results are kept in a separate file.

## How it decides

It acts once per closed bar, and only on one of three setups:

- **Breakout:** closes beyond the last 20 bars' range.
- **Pullback:** a trend dips to its average and turns back.
- **Reversal:** price returns inside the Bollinger Bands after being stretched.

Each setup is scored from 0 to 100 on how much evidence agrees: trend (EMA, SMA), RSI, MACD, VWAP, volume, and where the bar closed. The score is not a probability of winning. A trade needs 70 or more, a reward/risk of at least 1.3 after costs, and a price that has not already run away. The dashboard shows every check.

**Learning:** once a week the bot studies how past setups turned out, including its own trades. This is a small statistical model, not a chatbot. It may adjust scores only if it beats guessing on newer trades it has not seen. When last tested on crypto it did not, so it switched itself off.

## How it protects the account

- Risks at most 1% of the account per trade, costs included. A price gap can lose more.
- Stop-loss and take-profit on every trade. The stop trails once the trade is up by the amount it risked.
- Down 3% in a day (UTC): closes everything and stops until tomorrow.
- Down 15% from the peak: closes everything and halts until you clear it.
- No leverage, at most 4 positions, at most 3% at risk in total.
- One position per symbol and one decision per bar, even after a restart.
- Ignores prices older than 5 minutes.

Stops and targets are checked every 30 seconds while the bot runs. With the simulator, nothing is watched while it is off.

**Manual override:** the dashboard has Pause, Close and Close all.

## Run it all the time

Use any host that runs a Dockerfile and offers a persistent disk. Point it at the `trading-bot` folder, mount the disk at `/data`, run one instance, and set `DASHBOARD_PASSWORD` (12 characters or more) plus your keys in the host's settings. Use HTTPS.

## Files

| File | Job |
|---|---|
| `strategy.py`, `indicators.py` | Setups, scores, stops and targets |
| `risk.py` | Position size and loss limits |
| `learning.py` | The learned model |
| `backtest.py` | Replays history with the same rules |
| `feeds.py`, `brokers.py`, `net.py` | Prices, orders and connections |
| `engine.py` | The live loop |
| `store.py`, `notify.py`, `dashboard.py` | Storage, alerts and the dashboard |

Logs are in `data/bot.log`. Run the tests with `python -m unittest`.

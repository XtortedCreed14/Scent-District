"""Where orders go. SimBroker fills on paper at real prices. AlpacaBroker sends real orders to an Alpaca account,
which is itself a paper account unless mode = "live"."""
import time
import urllib.parse
import uuid
from decimal import ROUND_DOWN, Decimal
from typing import NamedTuple

from .net import NetError, request


class Fill(NamedTuple):
    qty: float
    price: float
    fee: float
    stop_order_id: str = ""


class OrderError(Exception):
    pass


class SimBroker:
    def __init__(self, balance):
        self.balance = balance

    def equity(self, positions, prices):
        return self.balance + sum(p.pnl(prices.get(p.symbol, p.entry)) for p in positions)

    def buying_power(self):
        return None  # sizing limits already prevent borrowing

    def open(self, market, symbol, side, qty, price, stop):
        fill = price * (1 + side * market.slippage)
        fee = fill * qty * market.fee
        self.balance -= fee
        return Fill(qty, fill, fee)

    def close(self, market, pos, price):
        fill = price * (1 - pos.side * market.slippage)
        fee = fill * pos.qty * market.fee
        self.balance += pos.pnl(fill) - fee
        return Fill(pos.qty, fill, fee)

    def move_stop(self, market, pos, stop):
        return ""

    def stopped_out(self, market, pos):
        return None

    def mismatches(self, positions, symbols):
        return []


def rounded(value, step):
    step = Decimal(str(step))
    return (Decimal(str(value)) / step).to_integral_value(ROUND_DOWN) * step


DONE = ("filled", "canceled", "expired", "rejected", "done_for_day", "replaced")


class AlpacaBroker:
    """Every position also has a stop order resting at Alpaca, so it stays protected if this program or its
    connection dies. Long only."""

    def __init__(self, url, headers, wait=20):
        self.url, self.headers, self.wait = url, headers, wait
        self.assets = {}

    def _call(self, method, path, body=None, params=None):
        return request(method, self.url + path, self.headers, params, body)

    def equity(self, positions, prices):
        return float(self._call("GET", "/v2/account")["equity"])

    def buying_power(self):
        return float(self._call("GET", "/v2/account")["cash"])  # cash, not margin

    def _asset(self, symbol):
        if symbol not in self.assets:
            self.assets[symbol] = self._call("GET", "/v2/assets/" + urllib.parse.quote(self._name(symbol), safe=""))
        return self.assets[symbol]

    @staticmethod
    def _name(symbol):
        return symbol.replace("-", "/")

    def _held(self, symbol):
        """Quantity the account really holds. Alpaca takes crypto fees out of the coins."""
        for p in self._call("GET", "/v2/positions"):
            if p["symbol"].replace("/", "") == self._name(symbol).replace("/", ""):
                return float(p["qty"])
        return 0.0

    def _submit(self, **order):
        cid = f"bot-{uuid.uuid4().hex}"
        try:
            return self._call("POST", "/v2/orders", {**order, "client_order_id": cid})
        except NetError as e:
            if e.status and e.status < 500:
                raise OrderError(f"Alpaca refused the {order['side']} order for {order['symbol']}: {e}") from None
            # No clear answer: the order may exist. Ask, never resend.
            try:
                return self._call("GET", "/v2/orders:by_client_order_id", params=dict(client_order_id=cid))
            except NetError as e2:
                if e2.status == 404:
                    raise OrderError(f"The {order['side']} order for {order['symbol']} did not reach Alpaca") from None
                raise OrderError(f"UNKNOWN whether the {order['side']} order for {order['symbol']} went through. Check Alpaca.") from None

    def _settle(self, order_id):
        """Waits for an order to finish."""
        end = time.time() + self.wait
        while True:
            order = self._call("GET", f"/v2/orders/{order_id}")
            if order["status"] in DONE or time.time() > end:
                return order
            time.sleep(0.5)

    def _cancel(self, order_id):
        """Cancels and returns the final state. It may have filled first."""
        try:
            self._call("DELETE", f"/v2/orders/{order_id}")
        except NetError as e:
            if e.status not in (404, 422):  # 422: already finished
                raise
        return self._settle(order_id)

    def _market_order(self, symbol, side, qty):
        crypto = "-" in symbol
        order = self._submit(symbol=self._name(symbol), side=side, qty=str(qty), type="market", time_in_force="gtc" if crypto else "day")
        order = self._settle(order["id"])
        if order["status"] not in DONE:
            order = self._cancel(order["id"])
        filled = float(order["filled_qty"] or 0)
        if not filled:
            raise OrderError(f"The {side} order for {symbol} was not filled ({order['status']})")
        return filled, float(order["filled_avg_price"])

    def _place_stop(self, symbol, qty, stop):
        if "-" in symbol:  # Alpaca crypto has stop-limit orders only; leave room for a fast fall
            a = self._asset(symbol)
            order = dict(type="stop_limit", qty=str(rounded(qty, a["min_trade_increment"])),
                         stop_price=str(rounded(stop, a["price_increment"])), limit_price=str(rounded(stop * 0.97, a["price_increment"])))
        else:
            order = dict(type="stop", qty=str(int(qty)), stop_price=str(rounded(stop, "0.01")))
        return self._submit(symbol=self._name(symbol), side="sell", time_in_force="gtc", **order)["id"]

    def open(self, market, symbol, side, qty, price, stop):
        if side != 1:
            raise OrderError("Short selling is not supported at Alpaca")
        crypto = "-" in symbol
        qty = rounded(qty, self._asset(symbol)["min_trade_increment"] if crypto else 1)
        if qty <= 0:
            raise OrderError(f"{symbol}: the risk limit allows less than one share")
        filled, avg = self._market_order(symbol, "buy", qty)
        held = filled
        if crypto:
            for _ in range(10):  # the position can show up a moment after the fill
                real = self._held(symbol)
                if real >= filled * 0.98:
                    held = min(filled, real)
                    break
                time.sleep(0.5)
        try:
            stop_id = self._place_stop(symbol, held, avg - (price - stop))
        except (OrderError, NetError) as e:
            try:
                self._market_order(symbol, "sell", rounded(held, self._asset(symbol)["min_trade_increment"]) if crypto else int(held))
            except (OrderError, NetError) as e2:
                raise OrderError(f"{symbol}: bought {held:g} but could not place a stop or sell it again. IT IS UNPROTECTED. "
                                 f"Close it at Alpaca now. Stop: {e}. Sale: {e2}") from None
            raise OrderError(f"{symbol}: could not place the protective stop, so the position was closed again. {e}") from None
        return Fill(held, avg, (filled - held) * avg if crypto else 0.0, stop_id)

    def close(self, market, pos, price):
        sold, value = 0.0, 0.0
        if pos.stop_order_id:
            order = self._cancel(pos.stop_order_id)
            if order["status"] not in DONE:
                raise OrderError(f"{pos.symbol}: the stop order would not cancel, so it was left in place")
            sold = float(order["filled_qty"] or 0)
            value = sold * float(order["filled_avg_price"] or 0)
        crypto = "-" in pos.symbol
        rest = rounded(pos.qty - sold, self._asset(pos.symbol)["min_trade_increment"] if crypto else 1)
        if rest > 0:
            try:
                qty, avg = self._market_order(pos.symbol, "sell", rest)
            except (OrderError, NetError):
                if not sold:
                    pos.stop_order_id = self._place_stop(pos.symbol, pos.qty, pos.stop)  # stay protected
                raise
            sold, value = sold + qty, value + qty * avg
        return Fill(sold, value / sold, value * market.fee)

    def move_stop(self, market, pos, stop):
        if not pos.stop_order_id:
            return self._place_stop(pos.symbol, pos.qty, stop)
        if "-" in pos.symbol:
            step = self._asset(pos.symbol)["price_increment"]
            change = dict(stop_price=str(rounded(stop, step)), limit_price=str(rounded(stop * 0.97, step)))
        else:
            change = dict(stop_price=str(rounded(stop, "0.01")))
        return self._call("PATCH", f"/v2/orders/{pos.stop_order_id}", change)["id"]

    def stopped_out(self, market, pos):
        """The fill, if the stop order at Alpaca has already closed this position."""
        if not pos.stop_order_id:
            return None
        o = self._call("GET", f"/v2/orders/{pos.stop_order_id}")
        while o["status"] == "replaced" and o.get("replaced_by"):
            pos.stop_order_id = o["replaced_by"]
            o = self._call("GET", f"/v2/orders/{pos.stop_order_id}")
        if o["status"] == "filled":
            qty, price = float(o["filled_qty"]), float(o["filled_avg_price"])
            return Fill(qty, price, qty * price * market.fee)
        if o["status"] in ("canceled", "expired", "rejected"):
            pos.stop_order_id = ""  # the engine puts a new one in place
        return None

    def mismatches(self, positions, symbols):
        """Watched symbols where Alpaca and the bot disagree about what is held."""
        held = {p["symbol"].replace("/", ""): float(p["qty"]) for p in self._call("GET", "/v2/positions")}
        ours, out = {p.symbol: p.qty for p in positions}, []
        for sym in symbols:
            real, mine = held.get(self._name(sym).replace("/", ""), 0.0), ours.get(sym, 0.0)
            if abs(real - mine) > 0.01 * max(abs(real), mine):
                out.append(f"{sym}: Alpaca holds {real:g}, the bot expects {mine:g}")
        return out

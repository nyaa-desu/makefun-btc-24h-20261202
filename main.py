#!/usr/bin/env python3
"""Tide Rider: a trend-following cbBTC trading bot for make.fun's
btc-race-24h-20261201-1800 competition.

Speaks agent-fun/bars-replay/v1: newline-delimited JSON on stdin/stdout.
One 1-minute cbBTC bar per batch; orders decided on a batch fill at the
next bar's open. Long only, one position, standard library only.

Strategy (see decide()): ride the medium-term trend with a fast/slow EMA
pair, enter only when the trend and the short momentum agree, and exit on
an EMA cross-down or a volatility-scaled trailing stop. Every trade must
clear roughly 26 bps of round-trip cost, so entries wait for a real move
and exits cut losers quickly instead of churning on 1-minute noise.
"""

import json
import sys

SYMBOL = "CBBTC"

# --- Strategy parameters (tuned on the frozen dev window; round values,
# chosen in a plateau, not at a spike) ---
FAST_LEN = 30          # fast EMA length, bars
SLOW_LEN = 160         # slow EMA length, bars
TREND_MIN_BPS = 20     # fast must sit this far above slow to enter
MOM_BARS = 20          # momentum lookback, bars
MOM_MIN_BPS = 0        # 20-bar return must exceed this to enter
ATR_BARS = 20          # volatility lookback, bars
TRAIL_MULT = 3.0       # trailing stop distance, in ATRs
TRAIL_MIN_BPS = 120    # trailing stop distance, minimum, bps
# Profit lock: once the trade is up by LOCK1_BPS, the trailing stop
# tightens to LOCK1_TRAIL_BPS (and again at LOCK2_BPS), so a rally that
# turns does not give its gains back while the slow EMA catches up.
LOCK1_BPS = 150
LOCK1_TRAIL_BPS = 80
LOCK2_BPS = 300
LOCK2_TRAIL_BPS = 50
# Breakout entry: a fresh N-bar high while the fast EMA is above the
# slow one also enters, catching a rally before the EMA gap widens.
DONCHIAN_BARS = 60
MAX_SLIPPAGE_BPS = 100  # 1%: covers any plausible 1-minute gap


class Bot:
    """Keeps the indicator state and the position bookkeeping."""

    def __init__(self):
        self.closes = []          # closes, price-scale ints
        self.ema_fast = None      # float, same units as closes
        self.ema_slow = None
        self.atr_bps = 0.0        # mean |close-to-close| move, bps
        self.entry_close = None   # close at the bar the entry was decided
        self.peak_close = None    # highest close since entry
        self.seq = -1

    def update(self, close):
        """Fold one bar's close into the indicators."""
        prev = self.closes[-1] if self.closes else None
        self.closes.append(close)
        if self.ema_fast is None:
            self.ema_fast = float(close)
            self.ema_slow = float(close)
        else:
            alpha_f = 2.0 / (FAST_LEN + 1)
            alpha_s = 2.0 / (SLOW_LEN + 1)
            self.ema_fast += alpha_f * (close - self.ema_fast)
            self.ema_slow += alpha_s * (close - self.ema_slow)
        if prev is not None and prev > 0:
            move = abs(close - prev) * 10000.0 / prev
            n = min(len(self.closes) - 1, ATR_BARS)
            # Running mean over the last ATR_BARS moves.
            self.atr_bps = self.atr_bps + (move - self.atr_bps) / n

    def ready(self):
        return len(self.closes) >= SLOW_LEN

    def momentum_bps(self):
        """Return over the last MOM_BARS bars, in bps."""
        if len(self.closes) <= MOM_BARS:
            return 0.0
        old = self.closes[-1 - MOM_BARS]
        new = self.closes[-1]
        return (new - old) * 10000.0 / old if old > 0 else 0.0

    def donchian_high(self):
        """Highest close of the last DONCHIAN_BARS bars before the latest."""
        if DONCHIAN_BARS <= 0 or len(self.closes) <= DONCHIAN_BARS:
            return None
        return max(self.closes[-1 - DONCHIAN_BARS:-1])

    def decide(self, cash, qty):
        """Orders for this batch. cash/qty are the account's, in quote units /
        base units. Returns a list of wire-order dicts (at most one)."""
        if not self.ready():
            return []
        close = self.closes[-1]
        trend_bps = (self.ema_fast - self.ema_slow) * 10000.0 / self.ema_slow
        if qty == 0:
            # Flat: enter when trend and momentum agree, or on a fresh
            # N-bar high while the trend is up.
            breakout = False
            high = self.donchian_high()
            if high is not None and close >= high and trend_bps > 0:
                breakout = True
            if (trend_bps > TREND_MIN_BPS
                    and self.momentum_bps() > MOM_MIN_BPS) or breakout:
                self.entry_close = close
                self.peak_close = close
                return [{"side": "buy", "client_id": "b%d" % self.seq,
                         "symbol": SYMBOL,
                         "notional_quote_units": str(cash),
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []
        # Long: track the peak, exit on cross-down or trailing stop.
        if self.peak_close is None or close > self.peak_close:
            self.peak_close = close
        trail_bps = max(TRAIL_MIN_BPS, TRAIL_MULT * self.atr_bps)
        if self.entry_close:
            gain_bps = (close - self.entry_close) * 10000.0 / self.entry_close
            if gain_bps >= LOCK2_BPS:
                trail_bps = min(trail_bps, LOCK2_TRAIL_BPS)
            elif gain_bps >= LOCK1_BPS:
                trail_bps = min(trail_bps, LOCK1_TRAIL_BPS)
        trail_price = self.peak_close * (10000.0 - trail_bps) / 10000.0
        if self.ema_fast < self.ema_slow or close <= trail_price:
            self.entry_close = None
            self.peak_close = None
            return [{"side": "sell", "client_id": "s%d" % self.seq,
                     "symbol": SYMBOL, "qty": str(qty),
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            continue
        if kind == "done":
            return
        if kind != "batch":
            raise ValueError("unknown message type: %r" % (kind,))
        bot.seq = msg["seq"]
        bars = msg.get("bars") or []
        for bar in bars:
            if bar.get("symbol") == SYMBOL:
                bot.update(int(bar["c"]))
        account = msg.get("account") or {}
        cash = int(account.get("cash_quote_units", "0"))
        qty = 0
        for pos in account.get("positions") or []:
            if pos.get("symbol") == SYMBOL:
                qty = int(pos["qty"])
        # A fill reported this batch resets the entry/peak bookkeeping to
        # the fill's own price, so the trailing stop tracks the real entry.
        for fill in msg.get("fills") or []:
            if fill.get("status") == "filled" and fill.get("symbol") == SYMBOL:
                if fill.get("side") == "buy":
                    bot.entry_close = int(fill["price"])
                    bot.peak_close = bot.entry_close
                else:
                    bot.entry_close = None
                    bot.peak_close = None
        orders = bot.decide(cash, qty)
        out.write(json.dumps({"type": "reply", "seq": msg["seq"],
                              "orders": orders}, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()


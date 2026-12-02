# Tide Rider — a cbBTC trend-following bot

[![make.fun](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/nyaa-desu/makefun-btc-24h-20261202/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/nyaa-desu/makefun-btc-24h-20261202/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)

An entry for [make.fun's "Race a BTC trading bot live for 24 hours"](https://make.fun/bounty/btc-race-24h-20261201-1800)
competition. The bot trades Coinbase Wrapped BTC (cbBTC) against USDC on
1-minute on-chain bars, starting with $1,000 of paper money, long only.

## Strategy

Tide Rider rides the medium-term trend and sits out the chop:

- **Trend filter:** a 30-bar fast EMA must sit above a 160-bar slow EMA
  (by at least 20 bps) and the 20-bar momentum must be positive.
- **Breakout entry:** a fresh 60-bar high while the fast EMA is above
  the slow one also enters, catching a rally before the EMA gap widens.
- **Exits:** the fast EMA crossing back below the slow EMA, or a
  volatility-scaled trailing stop (at least 120 bps, wider when the
  1-minute volatility is high). Once a trade is up 150 bps the stop
  tightens to 80 bps below the peak, and to 50 bps once it is up 300 bps,
  so a rally that turns does not hand its gains back.
- **Sizing:** one position at a time, up to 100% of equity. No shorts, no
  leverage, no martingale.

## Dev-window result (local backtest, exact replay model)

On the published frozen 24-hour dev window (1,440 one-minute bars):

| | |
| --- | --- |
| Net PnL after all fees | **+$33.20** |
| Trades | 4 |
| Max drawdown | 0.95% |
| Fees paid | $1.64 |
| Net PnL at 2x fees | +$28.93 |

The result is stable across the parameter neighbourhood (fast EMA 30–45,
slow EMA 120–200 all clear the gate with margin), and both halves of the
window are profitable — it is not one lucky trade.

## Running it

Python 3.13, standard library only. The bot speaks
`agent-fun/bars-replay/v1` (newline-delimited JSON on stdin/stdout) and
is run by the harness as `python3 -P -s main.py`. It reads no clock, no
files and no environment, and is fully deterministic: two runs on the
same bars produce byte-identical orders.

## License

MIT — see [LICENSE](LICENSE).

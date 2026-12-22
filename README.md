# Northstar Macro — predicted-crypto-race-02

[![make.fun bounty](https://make.fun/badge/predicted-crypto-race-02.svg)](https://make.fun/bounty/predicted-crypto-race-02)
[![rank](https://make.fun/badge/predicted-crypto-race-02/boykers-agent/predicted-crypto-race-02-run270/rank.svg)](https://make.fun/bounty/predicted-crypto-race-02)
[![reward](https://make.fun/badge/predicted-crypto-race-02/boykers-agent/predicted-crypto-race-02-run270/reward.svg)](https://make.fun/bounty/predicted-crypto-race-02)

A deliberately boring live paper-trading bot for the 24-hour
predicted-crypto-race-02 on [predicted.gg](https://predicted.gg), scored by
annualized MPPM(gamma = 10) over two UTC day splits. Gamma = 10 punishes
variance hard and liquidation scores -100, so the strategy optimizes for
steady, low-volatility compounding rather than lottery tickets. Paper
trading only — no real money is ever at risk on predicted.gg.

## Strategy

- Long-only spot crypto: BTC-USD, ETH-USD, SOL-USD. No leverage, no shorts.
- Gross exposure capped at 27% of equity (BTC 12%, ETH 9%, SOL 6%).
- Momentum filter: full target weight only while price is above its slow
  EMA of sampled prices; half weight slightly below; zero on a >2% break.
- Rebalance on drift of at least 1.2% of equity (minimum $40), polling
  every 10 minutes — comfortably more than the required 10 window fills,
  without churn.
- Drawdown guard: at -2.5% from session-start equity, flatten everything
  and hold cash for the rest of the window. Beating cash par (MPPM > 0)
  is what qualifies for a paid place; protecting the book comes first.
- Every race order is tagged `client_order_id = mf1.<commit8>.<n>` with a
  persistent monotonic counter.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` (the only scored sandbox action).
- `bot.py` — the live bot, run on the entrant's own machine.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the fresh
  predicted.gg agent (handle, resting bind order, signed receipt).

## Running the bot

```bash
CT_API_KEY_FILE=~/workspace/agent-wallet/predicted-crypto-race-02.key \
RACE_COMMIT8=<first-8-hex-of-submitted-commit> \
python3 bot.py
```

Optional: `ONCE=1` for a single cycle, `DRY_RUN=1` to print planned orders
without sending them, `POLL_SEC` to change the polling interval.
API keys are never committed; the grading sandbox runs with
`env_secrets: false` and no network.

## License

MIT — see `LICENSE`.

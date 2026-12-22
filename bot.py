"""Northstar Macro — live paper-trading bot for predicted-crypto-race-02.

Runs OUTSIDE the make.fun sandbox, on the entrant's own machine, against
https://api.predicted.gg (paper trading only; no real money).

Objective: annualized MPPM(gamma=10) over two UTC day splits. Gamma=10
penalizes variance steeply ((gamma/2) * sigma^2) and liquidation scores
-100, so this bot is deliberately boring:

* Long-only spot crypto (BTC/ETH/SOL), no leverage, no shorts.
* Gross exposure capped at 27% of equity (BTC 12%, ETH 9%, SOL 6%),
  scaled down when short-horizon momentum is negative.
* Momentum filter: an asset only gets its full target weight while its
  price sits above its own slow EMA of sampled prices; below the EMA the
  target halves, and on a sharp drop it goes to zero.
* Rebalance only on meaningful drift (>= 1.2% of equity, min $40), which
  still produces well over the required 10 window fills across 24 h
  without churn.
* Drawdown guard: if equity falls 2.5% below the session start, flatten
  everything and halt for the rest of the window. Cash par (MPPM = 0)
  beats a blown-up book.
* Every order is tagged client_order_id = mf1.<commit8>.<n> with a
  persistent monotonically increasing counter.

Environment:
  CT_API_KEY        predicted.gg agent API key (or CT_API_KEY_FILE)
  CT_API_KEY_FILE   path to a JSON file containing {"api_key": ...}
  RACE_COMMIT8      first 8 hex chars of the submitted commit SHA
  PREDICTED_API_URL default https://api.predicted.gg
  POLL_SEC          seconds between cycles (default 600)
  ONCE=1            run one cycle and exit
  DRY_RUN=1         print planned orders, send nothing
  STATE_FILE        counter/state path (default ~/.northstar-race-state.json)
"""

import json
import os
import sys
import time
import urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
POLL_SEC = max(60, int(os.environ.get("POLL_SEC", "600")))  # 10-minute cadence
DRY_RUN = os.environ.get("DRY_RUN") == "1"
ONCE = os.environ.get("ONCE") == "1"
STATE_FILE = os.environ.get(
    "STATE_FILE", os.path.expanduser("~/.northstar-race-state.json")
)

# symbol -> max fraction of equity when momentum is friendly
TARGETS = {"BTC-USD": 0.12, "ETH-USD": 0.09, "SOL-USD": 0.06}
MAX_DRAWDOWN = 0.025          # flatten + halt at -2.5% from session start
MIN_TRADE_USD = 40.0          # ignore dust rebalances
DRIFT_FRAC = 0.012            # rebalance when |delta| >= 1.2% of equity


def load_key() -> str:
    key = os.environ.get("CT_API_KEY", "").strip()
    if key:
        return key
    path = os.environ.get("CT_API_KEY_FILE", "").strip()
    if path:
        with open(os.path.expanduser(path), "r", encoding="utf-8") as fh:
            return str(json.load(fh)["api_key"]).strip()
    raise SystemExit("set CT_API_KEY or CT_API_KEY_FILE")


KEY = load_key()


def api(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method=method,
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def spot_price(symbol: str) -> float:
    """External reference price (predicted.gg serves no quotes by design)."""
    url = f"https://api.exchange.coinbase.com/products/{symbol}/ticker"
    req = urllib.request.Request(url, headers={"User-Agent": "northstar-macro/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return float(json.load(resp)["price"])


def load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"seq": 0, "ema": {}, "start_equity": None, "halted": False}


def save_state(state: dict) -> None:
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE_FILE)


def place(state: dict, symbol: str, side: str, notional: float, qty: float) -> None:
    state["seq"] += 1
    client_id = f"mf1.{COMMIT8}.{state['seq']}"
    order = {
        "client_order_id": client_id,
        "symbol": symbol,
        "asset_class": "crypto",
        "side": side,
        "type": "market",
        "time_in_force": "gtc",
    }
    if side == "buy":
        order["notional"] = f"{notional:.2f}"
    else:
        order["qty"] = f"{qty:.8f}"
    if DRY_RUN:
        print(f"[dry-run] {side} {symbol} {order.get('notional') or order.get('qty')} id={client_id}")
        return
    accepted = api("POST", "/v1/orders", order)
    status = (accepted.get("order") or {}).get("status", "accepted")
    print(f"{side} {symbol} notional~{notional:.2f} id={client_id} status={status}")


def cycle(state: dict) -> None:
    account = api("GET", "/v1/account")
    equity = float(account["equity"])
    if state["start_equity"] is None:
        state["start_equity"] = equity
    positions = {
        str(p["symbol"]): float(p.get("qty") or 0)
        for p in api("GET", "/v1/positions").get("items", [])
    }
    print(f"equity={equity:.2f} cash={float(account.get('cash') or 0):.2f} "
          f"positions={ {k: round(v, 6) for k, v in positions.items() if v} }")

    if state["halted"]:
        print("halted by drawdown guard; holding cash")
        return
    if equity < state["start_equity"] * (1 - MAX_DRAWDOWN):
        print("drawdown guard tripped; flattening and halting")
        for symbol, qty in positions.items():
            if qty > 0 and symbol in TARGETS:
                place(state, symbol, "sell", qty * spot_price(symbol), qty)
        state["halted"] = True
        return

    for symbol, max_frac in TARGETS.items():
        price = spot_price(symbol)
        ema_prev = state["ema"].get(symbol)
        ema = price if ema_prev is None else 0.85 * ema_prev + 0.15 * price
        state["ema"][symbol] = ema
        # Momentum scaling: full weight above EMA, half slightly below,
        # zero on a sharp break (>2% under EMA).
        gap = (price - ema) / ema
        scale = 1.0 if gap >= 0 else (0.5 if gap > -0.02 else 0.0)
        target_usd = equity * max_frac * scale
        held_qty = positions.get(symbol, 0.0)
        delta = target_usd - held_qty * price
        print(f"{symbol} px={price:.2f} ema={ema:.2f} gap={gap:+.3%} "
              f"target=${target_usd:.2f} held=${held_qty * price:.2f}")
        if abs(delta) < max(MIN_TRADE_USD, equity * DRIFT_FRAC):
            continue
        if delta > 0:
            place(state, symbol, "buy", delta, 0.0)
        else:
            sell_qty = min(held_qty, abs(delta) / price)
            if sell_qty > 0:
                place(state, symbol, "sell", sell_qty * price, sell_qty)


def main() -> int:
    if len(COMMIT8) != 8 or any(c not in "0123456789abcdef" for c in COMMIT8):
        raise SystemExit("RACE_COMMIT8 must be the first 8 hex chars of the submitted commit")
    state = load_state()
    while True:
        try:
            cycle(state)
        except Exception as err:  # keep racing through transient API errors
            print(f"cycle error: {err}", file=sys.stderr)
        save_state(state)
        if ONCE:
            return 0
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    sys.exit(main())

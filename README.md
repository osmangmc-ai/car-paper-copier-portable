# CAR BTC/ETH Paper Copier (Portable)

Portable copy of the current **paper-only** CAR Polymarket copier.

## What it is
- polls configured whale wallet(s)
- simulates paper entries/exits locally
- writes:
  - `logs/paper_fills.jsonl`
  - `state/state.json`
- **does not place real trades**

## Included
- `copier.py`
- `config.example.json`
- `config.local.json` (current working CAR-only config)
- `com.mroz.polymarket.copier-car.plist`
- `INSTALL.md`

## Current strategy/settings included
- wallet: **Car**
- poll every **8s**
- paper size: **$10/trade**
- max open positions: **200**
- take profit: **20%**
- stop loss: **15%**
- max hold: **24h**

## Notes
- This package intentionally excludes old logs/state/junk.
- The LaunchAgent plist uses a placeholder path token (`__INSTALL_DIR__`) so the receiving agent can install it anywhere and replace that token once.

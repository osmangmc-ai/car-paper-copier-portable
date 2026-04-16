#!/usr/bin/env python3
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOG_DIR = BASE / 'logs'
STATE_DIR = BASE / 'state'
CONFIG_LOCAL = BASE / 'config.local.json'
CONFIG_EXAMPLE = BASE / 'config.example.json'
STATE_FILE = STATE_DIR / 'state.json'
PAPER_FILLS = LOG_DIR / 'paper_fills.jsonl'
USER_AGENT = 'polymarket-copier/1.0'


def load_config():
    path = CONFIG_LOCAL if CONFIG_LOCAL.exists() else CONFIG_EXAMPLE
    with open(path, 'r', encoding='utf-8') as f:
        cfg = json.load(f)
    cfg.setdefault('poll_seconds', 8)
    cfg.setdefault('wallets', [])
    cfg.setdefault('paper', {})
    p = cfg['paper']
    p.setdefault('usd_per_trade', 10)
    p.setdefault('max_open_positions', 200)
    p.setdefault('take_profit_pct', 0.2)
    p.setdefault('stop_loss_pct', 0.15)
    p.setdefault('max_hold_hours', 24)
    return cfg


def load_state():
    if not STATE_FILE.exists():
        return {'seen_ids': [], 'positions': {}, 'realized_pnl': 0.0}
    try:
        with open(STATE_FILE, 'r', encoding='utf-8') as f:
            state = json.load(f)
    except Exception:
        state = {'seen_ids': [], 'positions': {}, 'realized_pnl': 0.0}
    state.setdefault('seen_ids', [])
    state.setdefault('positions', {})
    state.setdefault('realized_pnl', 0.0)
    return state


def save_state(state):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix('.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def append_fill(obj):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(PAPER_FILLS, 'a', encoding='utf-8') as f:
        f.write(json.dumps(obj, ensure_ascii=False) + '\n')


def http_json(url, timeout=15):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def candidate_urls(wallet, limit=25):
    wallet_q = urllib.parse.quote(wallet)
    return [
        f'https://data-api.polymarket.com/activity?user={wallet_q}&limit={limit}&offset=0',
        f'https://data-api.polymarket.com/trades?user={wallet_q}&limit={limit}&offset=0',
        f'https://data-api.polymarket.com/trades?maker={wallet_q}&limit={limit}&offset=0',
    ]


def fetch_wallet_events(wallet, limit=25):
    last_err = None
    for url in candidate_urls(wallet, limit):
        try:
            data = http_json(url)
            if isinstance(data, dict):
                for key in ('data', 'items', 'results', 'activity', 'trades'):
                    if isinstance(data.get(key), list):
                        return data[key]
            if isinstance(data, list):
                return data
        except Exception as e:
            last_err = e
    if last_err:
        raise last_err
    return []


def ts_any(v):
    if v is None:
        return time.time()
    if isinstance(v, (int, float)):
        return v / 1000.0 if v > 10_000_000_000 else float(v)
    s = str(v)
    try:
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return time.time()


def norm(ev, wallet_name=None, wallet_addr=None):
    if not isinstance(ev, dict):
        return None
    trade_id = ev.get('id') or ev.get('tradeID') or ev.get('trade_id') or ev.get('transactionHash') or ev.get('txHash')
    market = ev.get('marketTitle') or ev.get('title') or ev.get('question') or ev.get('market') or 'Unknown market'
    outcome = ev.get('outcome') or ev.get('sideLabel') or ev.get('tokenName') or ev.get('asset') or 'Unknown'
    side = str(ev.get('side') or ev.get('action') or ev.get('type') or 'TRADE').upper()
    price = ev.get('price') or ev.get('avgPrice') or ev.get('averagePrice') or ev.get('executionPrice')
    if price in (None, ''):
        return None
    try:
        price = float(price)
    except Exception:
        return None
    if not (0 < price < 1.01):
        return None
    event_type = str(ev.get('eventType') or ev.get('type') or '').lower()
    if event_type and all(k not in event_type for k in ('trade', 'fill', 'buy', 'sell')):
        return None
    return {
        'id': str(trade_id) if trade_id else None,
        'market': str(market),
        'outcome': str(outcome),
        'side': side,
        'price': price,
        'ts': ts_any(ev.get('timestamp') or ev.get('createdAt') or ev.get('time') or ev.get('updatedAt')),
        'wallet_name': wallet_name or ev.get('username') or ev.get('name') or 'Whale',
        'wallet_addr': wallet_addr or ev.get('user') or ev.get('proxyWallet') or ev.get('walletAddress') or ev.get('maker') or '',
        'tx': ev.get('transactionHash') or ev.get('txHash') or ev.get('hash') or trade_id,
    }



def is_crypto_updown_market(item):
    market = (item.get("market") or "").lower()
    if "up or down" not in market:
        return False
    if not any(x in market for x in ["bitcoin", "ethereum"]):
        return False
    hour = datetime.fromtimestamp(float(item.get('ts') or time.time()), timezone.utc).hour
    if hour in {1, 14, 15}:
        return False
    return True

def position_key(item):
    return f"{item['market']}|||{item['outcome']}"


def maybe_close_positions(state, now, cfg):
    p = cfg['paper']
    changed = False
    for key, pos in list(state['positions'].items()):
        current = pos.get('last_price', pos['entry_price'])
        move = (current - pos['entry_price']) / pos['entry_price'] if pos['entry_price'] else 0
        held_hours = (now - pos['opened_at']) / 3600.0
        close_reason = None
        if move >= p['take_profit_pct']:
            close_reason = 'take_profit'
        elif move <= -p['stop_loss_pct']:
            close_reason = 'stop_loss'
        elif held_hours >= p['max_hold_hours']:
            close_reason = 'max_hold'
        if close_reason:
            pnl = (current - pos['entry_price']) * pos['shares']
            state['realized_pnl'] += pnl
            append_fill({
                'kind': 'exit', 'closed_at': now, 'reason': close_reason,
                'market': pos['market'], 'outcome': pos['outcome'], 'wallet_name': pos['wallet_name'],
                'entry_price': pos['entry_price'], 'exit_price': current, 'shares': pos['shares'],
                'notional': pos['notional'], 'pnl': pnl, 'trade_ids': pos.get('trade_ids', [])
            })
            del state['positions'][key]
            changed = True
    return changed


def process_event(item, state, cfg):
    key = position_key(item)
    p = cfg['paper']
    if not is_crypto_updown_market(item):
        return False
    if key in state['positions']:
        state['positions'][key]['last_price'] = item['price']
        state['positions'][key]['last_seen_at'] = item['ts']
        state['positions'][key].setdefault('trade_ids', []).append(item['id'])
        return False
    if len(state['positions']) >= p['max_open_positions']:
        return False
    shares = p['usd_per_trade'] / item['price']
    pos = {
        'market': item['market'], 'outcome': item['outcome'], 'wallet_name': item['wallet_name'],
        'wallet_addr': item['wallet_addr'], 'entry_price': item['price'], 'last_price': item['price'],
        'opened_at': item['ts'], 'last_seen_at': item['ts'], 'shares': shares,
        'notional': p['usd_per_trade'], 'trade_ids': [item['id']], 'source_tx': item['tx'],
    }
    state['positions'][key] = pos
    append_fill({
        'kind': 'entry', 'opened_at': item['ts'], 'market': item['market'], 'outcome': item['outcome'],
        'wallet_name': item['wallet_name'], 'wallet_addr': item['wallet_addr'], 'entry_price': item['price'],
        'shares': shares, 'notional': p['usd_per_trade'], 'source_trade_id': item['id'], 'source_tx': item['tx']
    })
    return True


def seed_seen(state, cfg):
    seen = set(state['seen_ids'])
    for wallet in cfg['wallets']:
        addr = wallet['address']
        try:
            events = fetch_wallet_events(addr, 10)
        except Exception:
            continue
        for ev in events:
            item = norm(ev, wallet.get('name'), addr)
            if item and item['id']:
                seen.add(item['id'])
    state['seen_ids'] = list(seen)[-5000:]
    save_state(state)


def main():
    cfg = load_config()
    state = load_state()
    if not cfg.get('wallets'):
        print('No wallets configured')
        return 1
    if not state['seen_ids']:
        seed_seen(state, cfg)
    print(f"paper copier online: wallets={len(cfg['wallets'])} usd_per_trade={cfg['paper']['usd_per_trade']}", flush=True)
    while True:
        cfg = load_config()
        state = load_state()
        seen = set(state['seen_ids'])
        changed = maybe_close_positions(state, time.time(), cfg)
        for wallet in cfg['wallets']:
            addr = wallet['address']
            name = wallet.get('name')
            try:
                events = fetch_wallet_events(addr, 25)
            except Exception as e:
                print(f'fetch failed {addr}: {e}', flush=True)
                time.sleep(0.4)
                continue
            for ev in reversed(events):
                item = norm(ev, name, addr)
                if not item or not item['id'] or item['id'] in seen:
                    continue
                seen.add(item['id'])
                if process_event(item, state, cfg):
                    changed = True
                    print(f"entry {item['wallet_name']} | {item['market']} | {item['outcome']} @ {item['price']}", flush=True)
            time.sleep(0.2)
        state['seen_ids'] = list(seen)[-5000:]
        if changed:
            save_state(state)
        else:
            save_state(state)
        time.sleep(cfg.get('poll_seconds', 8))


if __name__ == '__main__':
    raise SystemExit(main())

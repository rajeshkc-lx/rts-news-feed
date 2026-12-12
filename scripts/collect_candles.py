#!/usr/bin/env python3
"""Fetch OHLC candles for Rajesh's chart reads and save them under candles/.

Markets:
  - Crypto (BTC, ETH, SOL, XRP, LINK, BNB), 15m: Delta Exchange India public
    API, falling back to Binance.US, then Coinbase.
  - Nifty 50 (^NSEI), 5m: Yahoo Finance chart API.
  - Commodities, 15m: NYMEX crude (CL=F), COMEX gold (GC=F) and silver (SI=F)
    plus USDINR (INR=X) from Yahoo Finance. These are international futures,
    not MCX contracts: there is no free MCX intraday feed.

Each file keeps the last MAX_CANDLES candles (oldest first) and indicators
worked out from closed candles only. A file is rewritten only when its candles
or indicators change, so a quiet market makes no commit. A failed fetch keeps
the previous file and records the error in candles/index.json.

Standard library only; no API key needed.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "candles")
MAX_CANDLES = 200
IST_OFFSET = 19800  # seconds, UTC+05:30
UA = "Mozilla/5.0 (X11; Linux x86_64) rts-news-feed candle job"

CRYPTO = {
    # name: (delta symbol, binance.us symbol, coinbase product or None)
    "BTC": ("BTCUSD", "BTCUSDT", "BTC-USD"),
    "ETH": ("ETHUSD", "ETHUSDT", "ETH-USD"),
    "SOL": ("SOLUSD", "SOLUSDT", "SOL-USD"),
    "XRP": ("XRPUSD", "XRPUSDT", "XRP-USD"),
    "LINK": ("LINKUSD", "LINKUSDT", "LINK-USD"),
    "BNB": ("BNBUSD", "BNBUSDT", None),
}

YAHOO = {
    # file path: (yahoo symbol, interval, seconds, range, label, extra)
    "nifty/NIFTY50_5m.json": ("^NSEI", "5m", 300, "5d", "Nifty 50 index (NSE)", {"ema": (9, 21)}),
    "commodities/CRUDE_15m.json": ("CL=F", "15m", 900, "5d",
                                   "NYMEX WTI crude futures, USD per barrel (international proxy, not MCX)", {"h1": True}),
    "commodities/GOLD_15m.json": ("GC=F", "15m", 900, "5d",
                                  "COMEX gold futures, USD per troy ounce (international proxy, not MCX)", {"h1": True}),
    "commodities/SILVER_15m.json": ("SI=F", "15m", 900, "5d",
                                    "COMEX silver futures, USD per troy ounce (international proxy, not MCX)", {"h1": True}),
    "commodities/USDINR_15m.json": ("INR=X", "15m", 900, "5d", "USD/INR spot rate", {}),
}


# ---------------------------------------------------------------- fetching

def get_json(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_delta(symbol: str, now: int) -> list:
    start = now - (MAX_CANDLES + 5) * 900
    url = ("https://api.india.delta.exchange/v2/history/candles"
           f"?symbol={symbol}&resolution=15m&start={start}&end={now}")
    data = get_json(url)
    if not data.get("success", True):
        raise RuntimeError(f"delta error: {data.get('error')}")
    return [[int(c["time"]), float(c["open"]), float(c["high"]), float(c["low"]),
             float(c["close"]), float(c.get("volume") or 0)] for c in data["result"]]


def fetch_binance_us(symbol: str, now: int) -> list:
    url = f"https://api.binance.us/api/v3/klines?symbol={symbol}&interval=15m&limit={MAX_CANDLES}"
    return [[int(k[0]) // 1000, float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])]
            for k in get_json(url)]


def fetch_coinbase(product: str, now: int) -> list:
    url = f"https://api.exchange.coinbase.com/products/{product}/candles?granularity=900"
    # Coinbase rows: [time, low, high, open, close, volume]
    return [[int(r[0]), float(r[3]), float(r[2]), float(r[1]), float(r[4]), float(r[5])]
            for r in get_json(url)]


def fetch_yahoo(symbol: str, interval: str, rng: str) -> list:
    sym = urllib.request.quote(symbol, safe="")
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?interval={interval}&range={rng}&includePrePost=false")
    data = get_json(url)
    res = (data.get("chart") or {}).get("result")
    if not res:
        raise RuntimeError(f"yahoo error: {(data.get('chart') or {}).get('error')}")
    res = res[0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    rows = []
    for i, t in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        v = (q.get("volume") or [None] * len(ts))[i] or 0
        rows.append([int(t), float(o), float(h), float(l), float(c), float(v)])
    return rows


# ---------------------------------------------------------------- indicators

def ema(values: list, n: int):
    if len(values) < n:
        return None
    k = 2 / (n + 1)
    e = sum(values[:n]) / n
    for v in values[n:]:
        e = v * k + e * (1 - k)
    return e


def ema_series_last2(values: list, n: int):
    """EMA now and one candle earlier, to show its slope."""
    if len(values) < n + 1:
        return None, None
    return ema(values, n), ema(values[:-1], n)


def rsi(values: list, n: int = 14):
    if len(values) < n + 1:
        return None
    gains = losses = 0.0
    for a, b in zip(values[:n], values[1:n + 1]):
        d = b - a
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / n, losses / n
    for a, b in zip(values[n:], values[n + 1:]):
        d = b - a
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def rnd(x, places=6):
    return None if x is None else round(x, places)


def indicators(candles: list, fast: int, slow: int) -> dict:
    closes = [c[4] for c in candles]
    ef, ef_prev = ema_series_last2(closes, fast)
    es, _ = ema_series_last2(closes, slow)
    r = rsi(closes)
    last = closes[-1] if closes else None
    trend, strength = None, None
    if None not in (ef, es, ef_prev, last):
        strength = (ef - es) / last * 100
        if last > ef > es and ef > ef_prev:
            trend = "up"
        elif last < ef < es and ef < ef_prev:
            trend = "down"
        else:
            trend = "sideways"
    return {
        "computed_on": "closed candles",
        "last_closed_open_time": iso(candles[-1][0]) if candles else None,
        "close": last,
        f"ema{fast}": rnd(ef),
        f"ema{slow}": rnd(es),
        "rsi14": rnd(r, 2),
        "trend": trend,
        "trend_strength_pct": rnd(strength, 3),
        "trend_rule": f"up: close > EMA{fast} > EMA{slow} and EMA{fast} rising; down: the reverse; else sideways. "
                      f"trend_strength_pct = (EMA{fast} - EMA{slow}) / close * 100.",
    }


def resample_ist_hours(candles: list) -> list:
    """Group 15m candles into 1h candles aligned to IST clock hours."""
    out = {}
    for t, o, h, l, c, v in candles:
        key = (t + IST_OFFSET) // 3600 * 3600 - IST_OFFSET
        if key not in out:
            out[key] = [key, o, h, l, c, v]
        else:
            b = out[key]
            b[2], b[3], b[4], b[5] = max(b[2], h), min(b[3], l), c, b[5] + v
    return [out[k] for k in sorted(out)]


def session_today_ist(candles: list) -> dict | None:
    if not candles:
        return None
    day = lambda t: (t + IST_OFFSET) // 86400
    d = day(candles[-1][0])
    today = [c for c in candles if day(c[0]) == d]
    prev = [c for c in candles if day(c[0]) < d]
    return {
        "date_ist": datetime.fromtimestamp(candles[-1][0] + IST_OFFSET, timezone.utc).strftime("%Y-%m-%d"),
        "open": today[0][1], "high": max(c[2] for c in today), "low": min(c[3] for c in today),
        "last": today[-1][4], "previous_session_close": prev[-1][4] if prev else None,
    }


# ---------------------------------------------------------------- output

def iso(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def dedupe(rows: list) -> list:
    by_t = {}
    for r in rows:
        by_t[r[0]] = r
    return [by_t[t] for t in sorted(by_t)]


def build(name: str, label: str, source: str, interval: str, seconds: int,
          rows: list, now: int, fast: int, slow: int, h1: bool = False, session: bool = False) -> dict:
    full = dedupe(rows)
    rows = full[-MAX_CANDLES:]
    forming = bool(rows) and rows[-1][0] + seconds > now
    if len(rows) < 2:
        raise RuntimeError("too few candles returned")
    closed = rows[:-1] if forming else rows
    doc = {
        "symbol": name,
        "description": label,
        "source": source,
        "interval": interval,
        "times": "UTC, candle open time",
        "columns": ["time", "open", "high", "low", "close", "volume"],
        "last_candle_is_forming": forming,
        "last_candle_open": iso(rows[-1][0]),
        "indicators": indicators(closed, fast, slow),
    }
    if session:
        doc["session_today_ist"] = session_today_ist(rows)
    if h1:
        hours = resample_ist_hours(full)  # all fetched candles, so EMA50 on 1h has enough history
        h_forming = bool(hours) and hours[-1][0] + 3600 > now
        h_closed = hours[:-1] if h_forming else hours
        doc["indicators_1h"] = indicators(h_closed, fast, slow)
        doc["indicators_1h"]["note"] = "1h candles built from the 15m candles, aligned to IST clock hours"
    doc["candles"] = [[iso(r[0])] + [rnd(x, 6) for x in r[1:]] for r in rows]
    return doc


def write_if_changed(rel: str, doc: dict, generated_at: str) -> bool:
    path = os.path.join(OUT, rel)
    old = None
    if os.path.exists(path):
        try:
            with open(path) as f:
                old = json.load(f)
        except Exception:
            old = None
    if old is not None:
        old.pop("generated_at", None)
        if old == doc:
            return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = {"generated_at": generated_at, **doc}
    with open(path, "w") as f:
        json.dump(out, f, separators=(",", ":"))
        f.write("\n")
    return True


def main() -> int:
    now = int(time.time())
    generated_at = iso(now)
    index_path = os.path.join(OUT, "index.json")
    try:
        with open(index_path) as f:
            index = json.load(f)
    except Exception:
        index = {"files": {}}
    files = index.setdefault("files", {})
    changed_any = False

    def record(rel: str, doc: dict | None, err: str | None):
        nonlocal changed_any
        entry = dict(files.get(rel, {}))
        if doc is not None:
            if write_if_changed(rel, doc, generated_at):
                changed_any = True
                entry["updated_at"] = generated_at
            entry.update(source=doc["source"], last_candle_open=doc["last_candle_open"])
            entry.pop("last_error", None)
            entry.pop("last_error_at", None)
        else:
            if entry.get("last_error") != err:
                entry["last_error_at"] = generated_at
            entry["last_error"] = err
        if files.get(rel) != entry:
            files[rel] = entry
            changed_any = True

    for name, (delta_sym, bus_sym, cb_prod) in CRYPTO.items():
        rel = f"crypto/{name}_15m.json"
        attempts = [("delta_india", lambda: fetch_delta(delta_sym, now)),
                    ("binance_us", lambda: fetch_binance_us(bus_sym, now))]
        if cb_prod:
            attempts.append(("coinbase", lambda: fetch_coinbase(cb_prod, now)))
        errors = []
        doc = None
        for source, fn in attempts:
            try:
                rows = fn()
                doc = build(name, f"{name} 15m candles in USD ({source}"
                            + (", perpetual futures" if source == "delta_india" else ", spot") + ")",
                            source, "15m", 900, rows, now, 20, 50)
                # Reject a stale answer (newest candle over 1 hour old).
                if now - rows_last(doc) > 3600:
                    raise RuntimeError("newest candle is over an hour old")
                break
            except Exception as e:  # try the next source
                errors.append(f"{source}: {e}")
                doc = None
        print(rel, "ok" if doc else "FAILED", "; ".join(errors))
        record(rel, doc, None if doc else "; ".join(errors)[:300])

    for rel, (sym, interval, secs, rng, label, extra) in YAHOO.items():
        fast, slow = extra.get("ema", (20, 50))
        try:
            rows = fetch_yahoo(sym, interval, rng)
            doc = build(sym, label, "yahoo_finance", interval, secs, rows, now, fast, slow,
                        h1=extra.get("h1", False), session=rel.startswith("nifty/"))
            err = None
        except Exception as e:
            doc, err = None, f"yahoo_finance: {e}"[:300]
        print(rel, "ok" if doc else "FAILED", err or "")
        record(rel, doc, err)

    if changed_any:
        index["schema"] = "candles index v1"
        index["updated_at"] = generated_at
        os.makedirs(OUT, exist_ok=True)
        with open(index_path, "w") as f:
            json.dump(index, f, indent=1, sort_keys=True)
            f.write("\n")

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as f:
            f.write(f"changed={'true' if changed_any else 'false'}\n")
    print("changed:", changed_any)
    return 0


def rows_last(doc: dict) -> int:
    t = doc["candles"][-1][0]
    return int(datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


if __name__ == "__main__":
    sys.exit(main())

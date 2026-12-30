import json, os, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

# Trading hours in UTC (same as Ghana time). Edit if you like.
PAIRS = {"XAU/USD": (7, 17), "EUR/USD": (7, 16), "BTC/USD": (12, 21)}
DECIMALS = {"XAU/USD": 2, "EUR/USD": 5, "BTC/USD": 2}
REWARD = 2.0  # target = 2 x risk


def secret(name):
    return os.environ.get(name, "").strip()


def send(text):
    url = f"https://api.telegram.org/bot{secret('TELEGRAM_TOKEN')}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": secret("CHAT_ID"), "text": text}).encode()
    urllib.request.urlopen(url, data=data, timeout=30).read()


def candles(symbol, interval, minutes):
    query = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "outputsize": 200,
                                    "timezone": "UTC", "apikey": secret("TD_KEY")})
    with urllib.request.urlopen("https://api.twelvedata.com/time_series?" + query, timeout=30) as r:
        body = json.load(r)
    if "values" not in body:
        raise RuntimeError(body.get("message", "no data"))
    now = datetime.now(timezone.utc)
    out = []
    for v in reversed(body["values"]):  # oldest first
        start = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        end = start + timedelta(minutes=minutes)
        if end <= now:  # closed candles only
            out.append({k: float(v[k]) for k in ("open", "high", "low", "close")} | {"end": end})
    return out


def atr(c, i, n=14):
    return sum(x["high"] - x["low"] for x in c[i - n:i]) / n


def zones(h1):
    found = []
    for i in range(15, len(h1)):
        base, push, size = h1[i - 1], h1[i], atr(h1, i)
        body = push["close"] - push["open"]
        if abs(body) < 1.5 * size or abs(base["close"] - base["open"]) > 0.7 * size:
            continue
        side = "BUY" if body > 0 else "SELL"
        lo, hi = base["low"], base["high"]
        later = h1[i + 1:]
        broken = any(x["close"] < lo if side == "BUY" else x["close"] > hi for x in later)
        if not broken:
            found.append((side, lo, hi))
    return found[::-1]  # newest first


def signal(h1, m15):
    if len(h1) < 30 or len(m15) < 30:
        return None
    prev, cur, size = m15[-2], m15[-1], atr(m15, len(m15) - 1)
    for side, lo, hi in zones(h1):
        d = 1 if side == "BUY" else -1
        engulf = ((prev["close"] - prev["open"]) * d < 0 and (cur["close"] - cur["open"]) * d > 0
                  and (cur["close"] - prev["open"]) * d > 0
                  and (cur["open"] - prev["close"]) * d <= 0.1 * size)
        if side == "BUY":
            touched = min(prev["low"], cur["low"]) <= hi
            near = lo < cur["close"] <= hi + size
            stop = min(lo, prev["low"], cur["low"]) - 0.2 * size
        else:
            touched = max(prev["high"], cur["high"]) >= lo
            near = lo - size <= cur["close"] < hi
            stop = max(hi, prev["high"], cur["high"]) + 0.2 * size
        if engulf and touched and near:
            entry = cur["close"]
            return side, entry, stop, entry + REWARD * (entry - stop), lo, hi
    return None


def main():
    test = secret("TEST") == "1"
    now = datetime.now(timezone.utc)
    report = []
    for symbol, (start, stop_hour) in PAIRS.items():
        in_hours = start <= now.hour < stop_hour and (now.weekday() < 5 or symbol == "BTC/USD")
        if not (test or in_hours):
            continue
        try:
            h1 = candles(symbol, "1h", 60)
            m15 = candles(symbol, "15min", 15)
        except Exception as e:
            report.append(f"{symbol}: ERROR {e}")
            print(report[-1])
            continue
        report.append(f"{symbol}: data OK")
        # ignore old candles so a signal is not stale or sent twice
        if not in_hours or not m15 or now - m15[-1]["end"] >= timedelta(minutes=15):
            continue
        s = signal(h1, m15)
        if s:
            side, entry, sl, tp, lo, hi = s
            p = DECIMALS[symbol]
            send(f"{symbol.replace('/', '')} {side} (M15 engulfing)\n"
                 f"Entry {entry:.{p}f}\nStop {sl:.{p}f}\nTarget {tp:.{p}f}\n"
                 f"H1 zone {lo:.{p}f} - {hi:.{p}f}\nCheck your MT5 chart before trading.")
        print(symbol, s)
        time.sleep(1)
    if test:
        send("Bot connected.\n" + "\n".join(report))


if __name__ == "__main__":
    main()

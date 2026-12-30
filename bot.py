import json, os, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

# Trading hours in UTC (same as Ghana time). Edit if you like.
PAIRS = {"XAU/USD": (7, 17), "EUR/USD": (7, 16), "BTC/USD": (12, 21)}
DECIMALS = {"XAU/USD": 2, "EUR/USD": 5, "BTC/USD": 2}
REWARD = 2.0  # target = 2 x risk
CURRENCIES = {"XAU/USD": ("USD",), "EUR/USD": ("USD", "EUR"), "BTC/USD": ("USD",)}
NEWS_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
PAUSE = 30  # minutes with no signals before and after high-impact news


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


def news():
    """This week's high-impact USD and EUR events, or None if the calendar fails."""
    try:
        request = urllib.request.Request(NEWS_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=30) as r:
            rows = json.load(r)
        events = [(datetime.fromisoformat(x["date"]).astimezone(timezone.utc), x["country"], x["title"])
                  for x in rows if x["impact"] == "High" and x["country"] in ("USD", "EUR")]
        return sorted(events)
    except Exception as e:
        print("news ERROR", e)
        return None


def minutes_until(when, now):
    return (when - now).total_seconds() / 60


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


def signal(h1, m5):
    """Return (kind, side, entry, stop, target), or None."""
    if len(h1) < 60 or len(m5) < 60:
        return None
    prev, cur, size = m5[-2], m5[-1], atr(m5, len(m5) - 1)

    def engulfing(d):
        return ((prev["close"] - prev["open"]) * d < 0 and (cur["close"] - cur["open"]) * d > 0
                and (cur["close"] - prev["open"]) * d > 0
                and (cur["open"] - prev["close"]) * d <= 0.1 * size)

    # Setup 1: confirmation at an H1 supply or demand zone
    for side, lo, hi in zones(h1):
        d = 1 if side == "BUY" else -1
        if side == "BUY":
            touched = min(prev["low"], cur["low"]) <= hi
            near = lo < cur["close"] <= hi + size
            stop = min(lo, prev["low"], cur["low"]) - 0.2 * size
        else:
            touched = max(prev["high"], cur["high"]) >= lo
            near = lo - size <= cur["close"] < hi
            stop = max(hi, prev["high"], cur["high"]) + 0.2 * size
        if engulfing(d) and touched and near:
            entry = cur["close"]
            return "ZONE", side, entry, stop, entry + REWARD * (entry - stop)

    # Setup 2: with the H1 trend, after an M5 pullback to the 20 EMA
    side = trend(h1)
    d = 1 if side == "BUY" else -1
    average = ema(m5, 20)
    extreme = min(prev["low"], cur["low"]) if d == 1 else max(prev["high"], cur["high"])
    if engulfing(d) and (extreme - average) * d <= 0 and (cur["close"] - average) * d > 0:
        entry, stop = cur["close"], extreme - d * 0.2 * size
        return "TREND (higher risk)", side, entry, stop, entry + REWARD * (entry - stop)
    return None


def ema(c, n):
    value = c[0]["close"]
    for x in c[1:]:
        value += (x["close"] - value) * 2 / (n + 1)
    return value


def trend(h1):
    return "BUY" if h1[-1]["close"] > ema(h1, 50) else "SELL"


def status(symbol, h1, price):
    p = DECIMALS[symbol]
    lines = [f"{symbol.replace('/', '')} {price:.{p}f}, H1 trend {'UP' if trend(h1) == 'BUY' else 'DOWN'}"]
    for side, label in (("BUY", "Buy zone"), ("SELL", "Sell zone")):
        usable = [(lo, hi) for s, lo, hi in zones(h1) if s == side]
        if usable:
            lo, hi = min(usable, key=lambda z: abs(price - (z[0] + z[1]) / 2))
            lines.append(f"{label} {lo:.{p}f} - {hi:.{p}f}")
        else:
            lines.append(f"{label}: none now")
    return "\n".join(lines)


def main():
    test = secret("TEST") == "1"
    now = datetime.now(timezone.utc)
    report = []
    events = news()
    hourly = not test and 25 <= now.minute < 30  # one 5-minute run per hour
    for symbol, (start, stop_hour) in PAIRS.items():
        in_hours = start <= now.hour < stop_hour and (now.weekday() < 5 or symbol == "BTC/USD")
        if not (test or in_hours):
            continue
        try:
            h1 = candles(symbol, "1h", 60)
            m5 = candles(symbol, "5min", 5)
        except Exception as e:
            report.append(f"{symbol}: ERROR {e}")
            print(report[-1])
            continue
        if test:
            report.append(f"{symbol}: data OK")
        if not in_hours or len(h1) < 60 or not m5:
            continue
        if hourly:
            report.append(status(symbol, h1, m5[-1]["close"]))
        # ignore old candles so a signal is not stale
        if now - m5[-1]["end"] >= timedelta(minutes=5):
            continue
        if any(c in CURRENCIES[symbol] and abs(minutes_until(when, now)) <= PAUSE
               for when, c, _ in events or []):
            print(symbol, "paused for news")
            continue
        s = signal(h1, m5)
        if s:
            kind, side, entry, sl, tp = s
            p = DECIMALS[symbol]
            send(f"{symbol.replace('/', '')} {side} M5 {kind}\n"
                 f"Entry {entry:.{p}f}\nStop {sl:.{p}f}\nTarget {tp:.{p}f}\n"
                 f"Check your MT5 chart before trading."
                 + ("\nNews check failed: check the calendar yourself." if events is None else ""))
        print(symbol, s)
        time.sleep(1)
    if hourly and report:
        soon = [f"NEWS {w:%H:%M}: {c} {t}" for w, c, t in events or [] if 0 < minutes_until(w, now) <= 120]
        send("Hourly update\n\n" + "\n\n".join(report + soon))
    if test:
        if events is None:
            report.append("News: ERROR, calendar not reached")
        else:
            report.append(f"News: OK, {len(events)} high-impact events this week")
            report += [f"{w:%a %d %b %H:%M} {c} {t}" for w, c, t in events if w > now][:5]
        send("Bot connected.\n" + "\n".join(report))


if __name__ == "__main__":
    main()

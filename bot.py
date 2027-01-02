import json, os, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from btc_rule import replay
import smc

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
        start = datetime.fromisoformat(v["datetime"]).replace(tzinfo=timezone.utc)  # daily bars have no time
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


# ---- Gold: liquidity sweep, then change of character (smc.py), with the H1 trend ----
def gold_signal(h1, m15):
    """Return (side, entry, stop, target) if the last closed M15 candle confirms a sweep."""
    for i, side, entry, stop, target in smc.setups(m15, retest=False, reward=REWARD):
        if i == len(m15) - 1 and side == trend(h1) and abs(entry - stop) > 0.9:  # stop wider than 3x spread
            return side, entry, stop, target


# ---- EURUSD: first H1 close outside the 00:00-07:00 range, before 12:00 ----
def london_breakout(h1, today):
    """Return (candle_end, side, entry, stop, target) for today's first breakout, or None."""
    day = [(c["end"] - timedelta(hours=1), c) for c in h1]
    day = [(t.hour, c) for t, c in day if t.date() == today]
    asia = [c for hour, c in day if hour < 7]
    if not asia:
        return None
    high, low = max(c["high"] for c in asia), min(c["low"] for c in asia)
    for hour, c in day:
        if 7 <= hour < 12 and (c["close"] > high or c["close"] < low):
            d = 1 if c["close"] > high else -1
            entry, stop = c["close"], low if d == 1 else high
            if (entry - stop) * d <= 0.0003:
                return None  # stop too tight for the spread
            return c["end"], "BUY" if d == 1 else "SELL", entry, stop, entry + REWARD * (entry - stop)
    return None


# ---- BTC: 50-day momentum on daily candles (rule in btc_rule.py) ----
def word(d):
    return "BUY" if d == 1 else "SELL"


def price(symbol, value):
    return f"{value:.{DECIMALS[symbol]}f}"


def trade_text(title, symbol, side, entry, stop, target):
    return (f"{title}\n{symbol.replace('/', '')} {side}\nEntry {price(symbol, entry)}\n"
            f"Stop {price(symbol, stop)}\nTarget {price(symbol, target)}\n"
            "Demo only. Skip it if price has already moved far from the entry.")


def btc_line(pos):
    if not pos:
        return "BTC: no trade. Wait for a new daily signal."
    d, entry, stop, since = pos
    return (f"BTC: rule has been in a {word(d)} since {since:%d %b}, entry {price('BTC/USD', entry)}, "
            f"stop {price('BTC/USD', stop)}. Do not chase it late.")


def main():
    test = secret("TEST") == "1"
    now = datetime.now(timezone.utc)
    weekday = now.weekday() < 5
    events = news()
    hourly = not test and 7 <= now.hour < 21 and 25 <= now.minute < 30
    first_five = 5 <= now.minute < 10
    report = []

    def near_news(currencies):
        return any(c in currencies and abs(minutes_until(when, now)) <= PAUSE for when, c, _ in events or [])

    def warning(currencies):
        if events is None:
            return "\nNews check failed: check the calendar yourself."
        return "\nHIGH-IMPACT NEWS is close: consider skipping." if near_news(currencies) else ""

    # Gold
    start, end = PAIRS["XAU/USD"]
    in_hours = weekday and start <= now.hour < end
    if test or (in_hours and (now.minute % 15 < 5 or hourly)):
        try:
            h1, m15 = candles("XAU/USD", "1h", 60), candles("XAU/USD", "15min", 15)
            fresh = in_hours and now - m15[-1]["end"] < timedelta(minutes=5)
            s = gold_signal(h1, m15) if fresh and not near_news(("USD",)) else None
            if s:
                send(trade_text("GOLD liquidity sweep + CHoCH (M15). Skip if a gold trade is still open.", "XAU/USD", *s)
                     + ("\nNews check failed: check the calendar yourself." if events is None else ""))
            if test or hourly:
                report.append(status("XAU/USD", h1, m15[-1]["close"]))
            print("gold", s)
        except Exception as e:
            report.append(f"XAU/USD: ERROR {e}")
            print(report[-1])

    # EURUSD
    if test or (weekday and first_five and now.hour in (8, 9, 10, 11, 12, 17)) or (hourly and weekday and now.hour < 17):
        try:
            h1 = candles("EUR/USD", "1h", 60)
            found = london_breakout(h1, now.date())
            if first_five and not test and found:
                if now.hour == 17:
                    send("EURUSD: if today's breakout trade is still open, close it now.")
                elif now - found[0] < timedelta(minutes=15):
                    send(trade_text("EURUSD London breakout. Close by 17:00 if still open.", "EUR/USD", *found[1:])
                         + warning(("USD", "EUR")))
            if test or hourly:
                state = f"today's signal was {found[1]} at {found[0]:%H:%M}" if found else "no breakout signal yet today"
                report.append(f"EURUSD {price('EUR/USD', h1[-1]['close'])}: {state}")
        except Exception as e:
            report.append(f"EUR/USD: ERROR {e}")
            print(report[-1])

    # BTC
    daily_check = now.hour == 0 and first_five
    if test or daily_check or (hourly and now.hour in (7, 12, 18)):
        try:
            d1 = candles("BTC/USD", "1day", 1440)
            _, pos, event = replay(d1)
            if daily_check and not test and event:
                d, closed = event
                close = f"First CLOSE your {word(closed)} trade if it is still open.\n" if closed else ""
                send(f"BTC daily momentum\n{close}BTCUSD {word(d)}\nEntry {price('BTC/USD', pos[1])}\n"
                     f"Stop {price('BTC/USD', pos[2])}\nNo target: hold until the stop or my next BTC message.\n"
                     "Use a very small lot, demo only." + warning(("USD",)))
            if test or hourly:
                report.append(btc_line(pos))
        except Exception as e:
            report.append(f"BTC/USD: ERROR {e}")
            print(report[-1])

    if hourly and report:
        soon = [f"NEWS {w:%H:%M}: {c} {t}" for w, c, t in events or [] if 0 < minutes_until(w, now) <= 120]
        send("Hourly update\n\n" + "\n\n".join(report + soon))
    if test:
        report.append("News: ERROR, calendar not reached" if events is None else "News: OK")
        send("Bot connected. New rules are on.\n\n" + "\n\n".join(report))


if __name__ == "__main__":
    main()

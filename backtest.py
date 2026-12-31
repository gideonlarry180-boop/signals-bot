"""Replay the live bot's rules on past prices. Sends nothing and places no trades."""
import bisect, json, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
import bot

COST = {"XAU/USD": 0.30, "EUR/USD": 0.00010, "BTC/USD": 20.0}  # assumed spread


def history(symbol, interval, minutes, pages):
    rows, end = {}, None
    for _ in range(pages):
        q = {"symbol": symbol, "interval": interval, "outputsize": 5000,
             "timezone": "UTC", "apikey": bot.secret("TD_KEY")}
        if end:
            q["end_date"] = end
        url = "https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(q)
        for attempt in range(5):
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    body = json.load(r)
                break
            except urllib.error.HTTPError as e:
                message = e.read().decode()[:300]
                print("limit:", message)
                if e.code != 429 or "for the day" in message or attempt == 4:
                    raise
                time.sleep(70)  # the live bot shares the per-minute limit
        time.sleep(12)  # stay inside the free plan's per-minute limit
        if "values" not in body:
            print(symbol, interval, "stopped:", body.get("message"))
            break
        for v in body["values"]:
            start = datetime.fromisoformat(v["datetime"]).replace(tzinfo=timezone.utc)  # daily bars have no time
            rows[start] = {k: float(v[k]) for k in ("open", "high", "low", "close")} | {"end": start + timedelta(minutes=minutes)}
        end = body["values"][-1]["datetime"]
    return [rows[k] for k in sorted(rows)]


real_zones, cache = bot.zones, {}


def zones(h1):
    key = h1[-1]["end"]
    if key not in cache:
        cache[key] = real_zones(h1)
    return cache[key]


bot.zones = zones


def report(name, trades):
    if not trades:
        print(f"  {name:28} no trades")
        return
    half = len(trades) // 2
    wins = sum(r > 0 for r in trades)
    print(f"  {name:28} trades {len(trades):4}  win {100 * wins / len(trades):3.0f}%  "
          f"total {sum(trades):+7.1f}R  (1st half {sum(trades[:half]):+.1f}, 2nd half {sum(trades[half:]):+.1f})")


def main():
  for symbol, (first, last) in bot.PAIRS.items():
      cache.clear()
      h1 = history(symbol, "1h", 60, 1)
      m5 = history(symbol, "5min", 5, 4)
      ends = [c["end"] for c in h1]
      results, free = {}, {}
      for i in range(200, len(m5)):
          t = m5[i]["end"]
          if not (first <= t.hour < last and (t.weekday() < 5 or symbol == "BTC/USD")):
              continue
          j = bisect.bisect_right(ends, t)
          if j < 200:
              continue
          window = h1[j - 200:j]
          s = bot.signal(window, m5[i - 199:i + 1])
          if not s:
              continue
          kind, side, entry, sl, tp = s
          d, risk = (1 if side == "BUY" else -1), abs(entry - sl)
          names = [kind.split()[0]]
          if kind == "ZONE" and side == bot.trend(window):
              names.append("ZONE with H1 trend")
          for name in names:
              if i <= free.get(name, 0) or risk <= 0:
                  continue
              for k in range(i + 1, len(m5)):
                  c = m5[k]
                  if (c["low"] <= sl) if d == 1 else (c["high"] >= sl):  # stop counted first
                      r = -1.0
                  elif (c["high"] >= tp) if d == 1 else (c["low"] <= tp):
                      r = bot.REWARD
                  else:
                      continue
                  results.setdefault(name, []).append(r - COST[symbol] / risk)
                  free[name] = k
                  break
      print(f"{symbol}  {m5[0]['end']:%d %b} to {m5[-1]['end']:%d %b %Y}" if m5 else f"{symbol} no data")
      for name in ("ZONE", "ZONE with H1 trend", "TREND"):
          report(name, results.get(name, []))


if __name__ == "__main__":
    main()

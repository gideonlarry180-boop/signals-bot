"""Zone signals with M15 confirmation over 2026. Sends nothing, places no trades."""
import bisect, random
from datetime import datetime, timezone
import bot
import backtest  # caches bot.zones and provides history() and COST

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
PAGES = {"XAU/USD": 7, "EUR/USD": 7, "BTC/USD": 8}


def report(name, trades):
    if not trades:
        print(f"  {name:20} no trades")
        return
    rs = [r for _, r in trades]
    total = peak = worst = 0
    for r in rs:
        total += r
        peak = max(peak, total)
        worst = max(worst, peak - total)
    months = {}
    for t, r in trades:
        months[t.month] = months.get(t.month, 0) + r
    rng = random.Random(1)
    sims = sorted(sum(rng.choices(rs, k=len(rs))) for _ in range(1000))
    print(f"  {name:20} trades {len(rs):4} win {100 * sum(r > 0 for r in rs) / len(rs):3.0f}% total {total:+7.1f}R "
          f"worst drop {worst:5.1f}R good months {sum(v > 0 for v in months.values())}/{len(months)}")
    print(f"  {'':20} 1000 resamples: profitable {sum(s > 0 for s in sims) / 10:.0f}%, "
          f"90% range {sims[50]:+.0f}R to {sims[949]:+.0f}R")


for symbol, (first, last) in bot.PAIRS.items():
    backtest.cache.clear()
    h1 = backtest.history(symbol, "1h", 60, 2)
    m15 = backtest.history(symbol, "15min", 15, PAGES[symbol])
    ends = [c["end"] for c in h1]
    results, free = {}, {}
    for i in range(200, len(m15) - 1):
        t = m15[i]["end"]
        if t < START or not (first <= t.hour < last and (t.weekday() < 5 or symbol == "BTC/USD")):
            continue
        j = bisect.bisect_right(ends, t)
        if j < 200:
            continue
        window = h1[j - 200:j]
        s = bot.signal(window, m15[i - 199:i + 1])
        if not s or s[0] != "ZONE":
            continue
        _, side, entry, sl, tp = s
        d, risk = (1 if side == "BUY" else -1), abs(entry - sl)
        names = ["All zone signals"] + (["With H1 trend"] if side == bot.trend(window) else [])
        for name in names:
            if i <= free.get(name, 0) or risk <= 0:
                continue
            for k in range(i + 1, len(m15)):
                c = m15[k]
                if (c["low"] <= sl) if d == 1 else (c["high"] >= sl):  # stop counted first
                    r = -1.0
                elif (c["high"] >= tp) if d == 1 else (c["low"] <= tp):
                    r = bot.REWARD
                else:
                    continue
                results.setdefault(name, []).append((t, r - backtest.COST[symbol] / risk))
                free[name] = k
                break
    print(f"{symbol}  M15 from {max(m15[0]['end'], START):%d %b %Y} to {m15[-1]['end']:%d %b %Y}, H1 from {h1[0]['end']:%d %b %Y}")
    for name in ("All zone signals", "With H1 trend"):
        report(name, results.get(name, []))

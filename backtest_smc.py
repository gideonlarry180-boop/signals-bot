"""Test the SMC rules against the old zone rule. Sends nothing, places no trades.

In GitHub Actions it downloads prices with TD_KEY. With CSV files:
  python3 backtest_smc.py XAU/USD file.csv     (columns: UTC ISO time, open, high, low, close)
"""
import bisect, csv, random, sys
from datetime import datetime, timedelta, timezone
import bot, smc

COST = {"XAU/USD": 0.30, "EUR/USD": 0.00010, "BTC/USD": 20.0}  # assumed spread


def to_h1(m15):
    out, key = [], None
    for c in m15:
        start = c["end"] - timedelta(minutes=15)
        k = start.replace(minute=0, second=0, microsecond=0)
        if k != key:
            out.append(dict(c, end=k + timedelta(hours=1)))
            key = k
        else:
            b = out[-1]
            b.update(high=max(b["high"], c["high"]), low=min(b["low"], c["low"]), close=c["close"])
    return out


def simulate(m15, signals, hours, cost, weekends):
    """One trade at a time. Stop is counted first if both levels are in one candle."""
    trades, free = [], -1
    for i, side, entry, stop, target in signals:
        t = m15[i]["end"]
        risk, d = abs(entry - stop), 1 if side == "BUY" else -1
        if i <= free or risk <= 3 * cost or not (hours[0] <= t.hour < hours[1] and (weekends or t.weekday() < 5)):
            continue
        for k in range(i + 1, len(m15)):
            c = m15[k]
            if (c["low"] <= stop) if d == 1 else (c["high"] >= stop):
                r = -1.0
            elif (c["high"] >= target) if d == 1 else (c["low"] <= target):
                r = abs(target - entry) / risk
            else:
                continue
            trades.append((t, r - cost / risk))
            free = k
            break
    return trades


def live_gold(m15, h1, hours):
    """The bot's old supply and demand gold rule, replayed on the same candles."""
    ends, cache, out, real = [c["end"] for c in h1], {}, [], bot.zones

    def cached(window):
        key = window[-1]["end"]
        if key not in cache:
            cache[key] = real(window)
        return cache[key]

    bot.zones = cached
    for i in range(200, len(m15)):
        if not hours[0] <= m15[i]["end"].hour < hours[1]:
            continue
        j = bisect.bisect_right(ends, m15[i]["end"])
        if j >= 200:
            window = h1[j - 200:j]
            s = bot.signal(window, m15[i - 199:i + 1])
            if s and s[0] == "ZONE" and s[1] == bot.trend(window):
                out.append((i, *s[1:]))
    bot.zones = real
    return out


def with_trend(signals, m15, h1):
    ends = [c["end"] for c in h1]
    average, value = [], h1[0]["close"]
    for c in h1:
        value += (c["close"] - value) * 2 / 51
        average.append(value)
    keep = []
    for s in signals:
        j = bisect.bisect_right(ends, m15[s[0]]["end"]) - 1
        if j >= 50 and (h1[j]["close"] > average[j]) == (s[1] == "BUY"):
            keep.append(s)
    return keep


def report(name, trades):
    if not trades:
        print(f"  {name:30} no trades")
        return
    rs = [r for _, r in trades]
    total = peak = worst = 0
    for r in rs:
        total += r
        peak = max(peak, total)
        worst = max(worst, peak - total)
    half = len(rs) // 2
    rng = random.Random(1)
    sims = sorted(sum(rng.choices(rs, k=len(rs))) for _ in range(1000))
    print(f"  {name:30} trades {len(rs):5} win {100 * sum(r > 0 for r in rs) / len(rs):3.0f}% "
          f"total {total:+8.1f}R per trade {total / len(rs):+.3f}R worst drop {worst:6.1f}R "
          f"halves {sum(rs[:half]):+.0f}/{sum(rs[half:]):+.0f} 90% range {sims[50]:+.0f}..{sims[949]:+.0f}")


def run(symbol, m15, h1=None, spread=None):
    h1 = h1 or to_h1(m15)
    cost = COST[symbol] if spread is None else spread
    hours, weekends = bot.PAIRS[symbol], symbol == "BTC/USD"
    print(f"{symbol} M15 {m15[0]['end']:%b %Y} to {m15[-1]['end']:%b %Y}, {len(m15)} candles, cost {cost}")
    sweep = smc.setups(m15, retest=False)
    full = smc.setups(m15)
    po3 = smc.setups(m15, retest=False, po3=True)
    for name, signals in (
        ("Old bot rule (zones)", live_gold(m15, h1, hours)),
        ("Sweep + CHoCH", sweep),
        ("Sweep + CHoCH, H1 trend", with_trend(sweep, m15, h1)),
        ("Full SMC (OB retest)", full),
        ("Full SMC, H1 trend", with_trend(full, m15, h1)),
        ("Power of 3", po3),
        ("Power of 3, H1 trend", with_trend(po3, m15, h1)),
    ):
        report(name, simulate(m15, signals, hours, cost, weekends))


def load(path):
    with open(path) as f:
        rows = list(csv.reader(f))[1:]
    return [{"end": datetime.fromisoformat(r[0]).astimezone(timezone.utc) + timedelta(minutes=15),
             "open": float(r[1]), "high": float(r[2]), "low": float(r[3]), "close": float(r[4])} for r in rows]


if __name__ == "__main__":
    if len(sys.argv) > 2:
        run(sys.argv[1], load(sys.argv[2]))
    else:
        import backtest
        real = bot.zones  # backtest caches zones on import; run() does its own caching
        bot.zones = backtest.real_zones
        for symbol, pages in (("XAU/USD", 7), ("EUR/USD", 7), ("BTC/USD", 8)):
            run(symbol, backtest.history(symbol, "15min", 15, pages))

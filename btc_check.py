"""Test the BTC rule exactly as the bot runs it."""
import random
from backtest import history
from btc_rule import replay

d1 = history("BTC/USD", "1day", 1440, 1)
closed = replay(d1)[0]
trades = [(t, (d * (out - entry) - 30) / abs(entry - stop)) for t, d, entry, stop, out in closed if t.year >= 2022]
rs = [r for _, r in trades]
total = peak = worst = 0
for r in rs:
    total += r
    peak = max(peak, total)
    worst = max(worst, peak - total)
rng = random.Random(1)
sims = sorted(sum(rng.choices(rs, k=len(rs))) for _ in range(1000))
print(f"ROW trades {len(rs)} win {100 * sum(r > 0 for r in rs) / len(rs):.0f}% total {total:+.1f}R worst {worst:.1f}R "
      f"profitable {sum(s > 0 for s in sims) / 10:.0f}% range {sims[50]:+.0f}..{sims[949]:+.0f}")
print("ROW", " ".join(f"{y}:{sum(r for t, r in trades if t.year == y):+.1f}" for y in range(2022, 2027)))

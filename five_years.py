"""BTC and EURUSD, 2022-2026. Pick on 2022-2024, check on 2025-2026. Places no trades."""
import random
from datetime import datetime, timezone
from backtest import history
import research as r

START = datetime(2022, 1, 1, tzinfo=timezone.utc)
CHECK = datetime(2025, 1, 1, tzinfo=timezone.utc)

for symbol, pages in (("EUR/USD", 7), ("BTC/USD", 9)):
    cost = r.COST[symbol]
    h1 = history(symbol, "1h", 60, pages)
    d1 = history(symbol, "1day", 1440, 1)
    h4 = r.resample4(h1)
    print(f"{symbol} H1 from {h1[0]['end']:%d %b %Y}, daily from {d1[0]['end']:%d %b %Y}")
    for name, trades in (
        ("Breakout 20 H4", r.donchian(h4, cost)),
        ("Breakout 20 daily", r.donchian(d1, cost)),
        ("Breakout daily buy-only", r.donchian(d1, cost, True)),
        ("EMA 50/200 H4", r.ema_cross(h4, cost)),
        ("Momentum 50 daily", r.momentum(d1, cost)),
        ("Asia range to London", r.session(h1, cost, 0, 7, 12, 17)),
        ("New York opening range", r.session(h1, cost, 13, 14, 17, 20)),
        ("Bollinger reversion H1", r.bollinger(h1, cost)),
        ("RSI2 pullback daily", r.rsi_pullback(d1, cost)),
    ):
        trades = [(t, x) for t, x in trades if t >= START]
        if not trades:
            continue
        rs = [x for _, x in trades]
        early = sum(x for t, x in trades if t < CHECK)
        rng = random.Random(1)
        sims = sorted(sum(rng.choices(rs, k=len(rs))) for _ in range(1000))
        years = " ".join(f"{y % 100}:{sum(x for t, x in trades if t.year == y):+.0f}" for y in range(2022, 2027))
        print(f"  ROW {name:24} n {len(rs):4} win {100 * sum(x > 0 for x in rs) / len(rs):3.0f}% total {sum(rs):+6.1f} "
              f"pick {early:+6.1f} check {sum(rs) - early:+6.1f} prof {sum(s > 0 for s in sims) / 10:3.0f}% "
              f"range {sims[50]:+.0f}..{sims[949]:+.0f} | {years}")

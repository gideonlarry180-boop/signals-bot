"""Compare well-known strategies on past prices. Sends nothing, places no trades."""
from datetime import datetime, timezone
from backtest import history

COST = {"XAU/USD": 0.30, "EUR/USD": 0.00010, "BTC/USD": 30.0}  # assumed spread per trade


def start_hour(c):
    return datetime.fromtimestamp(c["end"].timestamp() - 3600, timezone.utc)


def resample4(h1):
    out, key = [], None
    for c in h1:
        t = start_hour(c)
        k = (t.date(), t.hour // 4)
        if k != key:
            out.append(dict(c))
            key = k
        else:
            b = out[-1]
            b.update(high=max(b["high"], c["high"]), low=min(b["low"], c["low"]), close=c["close"], end=c["end"])
    return out


def atr(c):
    out, a = [], c[0]["high"] - c[0]["low"]
    for i, x in enumerate(c):
        prev = c[i - 1]["close"] if i else x["close"]
        a += (max(x["high"], prev) - min(x["low"], prev) - a) / 14
        out.append(a)
    return out


def ema(c, n):
    out, v = [], c[0]["close"]
    for x in c:
        v += (x["close"] - v) * 2 / (n + 1)
        out.append(v)
    return out


def run(c, entry, leave, cost, warm=210):
    """entry(i) -> (dir, stop_price, reward_or_None); leave(i, dir) -> bool. Fills at next open."""
    trades, pos = [], None
    for i in range(warm, len(c) - 1):
        x = c[i]
        if pos:
            d, price, stop, target, risk = pos
            fill = None
            if (x["low"] <= stop) if d == 1 else (x["high"] >= stop):  # stop counted first
                fill = min(stop, x["open"]) if d == 1 else max(stop, x["open"])
            elif target and ((x["high"] >= target) if d == 1 else (x["low"] <= target)):
                fill = target
            elif leave(i, d):
                fill = c[i + 1]["open"]
            if fill is not None:
                trades.append((x["end"], ((fill - price) * d - cost) / risk))
                pos = None
            continue
        s = entry(i)
        if s:
            d, stop, reward = s
            price = c[i + 1]["open"]
            risk = (price - stop) * d
            if risk > cost * 3:  # skip stops too tight to survive the spread
                pos = (d, price, stop, price + d * reward * risk if reward else None, risk)
    return trades


def donchian(c, cost, long_only=False):
    a = atr(c)

    def entry(i):
        hi = max(x["high"] for x in c[i - 20:i])
        lo = min(x["low"] for x in c[i - 20:i])
        if c[i]["close"] > hi:
            return 1, c[i]["close"] - 2 * a[i], None
        if c[i]["close"] < lo and not long_only:
            return -1, c[i]["close"] + 2 * a[i], None

    def leave(i, d):
        window = c[i - 10:i]
        return (c[i]["close"] < min(x["low"] for x in window)) if d == 1 else (c[i]["close"] > max(x["high"] for x in window))

    return run(c, entry, leave, cost)


def ema_cross(c, cost):
    a, f, s = atr(c), ema(c, 50), ema(c, 200)

    def entry(i):
        now, before = f[i] - s[i], f[i - 1] - s[i - 1]
        if now * before < 0:
            d = 1 if now > 0 else -1
            return d, c[i]["close"] - d * 3 * a[i], None

    return run(c, entry, lambda i, d: (f[i] - s[i]) * d < 0, cost)


def momentum(c, cost):
    a = atr(c)

    def side(i):
        return 1 if c[i]["close"] > c[i - 50]["close"] else -1

    def entry(i):
        if side(i) != side(i - 1):
            return side(i), c[i]["close"] - side(i) * 2 * a[i], None

    return run(c, entry, lambda i, d: side(i) != d, cost)


def session(c, cost, range_from, range_to, trade_to, close_at):
    ranges, used = {}, set()
    for x in c:
        t = start_hour(x)
        if range_from <= t.hour < range_to:
            hi, lo = ranges.get(t.date(), (x["high"], x["low"]))
            ranges[t.date()] = (max(hi, x["high"]), min(lo, x["low"]))

    def entry(i):
        t = start_hour(c[i])
        if not (range_to <= t.hour < trade_to) or t.date() not in ranges or t.date() in used:
            return None
        hi, lo = ranges[t.date()]
        d = 1 if c[i]["close"] > hi else -1 if c[i]["close"] < lo else 0
        if d:
            used.add(t.date())
            return d, lo if d == 1 else hi, 2.0

    def leave(i, d):
        t = start_hour(c[i])
        return t.hour >= close_at - 1 or start_hour(c[i + 1]).date() != t.date()

    return run(c, entry, leave, cost)


def bollinger(c, cost):
    a = atr(c)

    def band(i):
        v = [x["close"] for x in c[i - 19:i + 1]]
        m = sum(v) / 20
        return m, (sum((p - m) ** 2 for p in v) / 20) ** 0.5

    def entry(i):
        m, sd = band(i)
        d = 1 if c[i]["close"] < m - 2 * sd else -1 if c[i]["close"] > m + 2 * sd else 0
        if d:
            return d, c[i]["close"] - d * 2 * a[i], None

    return run(c, entry, lambda i, d: (c[i]["close"] - band(i)[0]) * d >= 0, cost)


def rsi_pullback(c, cost):
    a = atr(c)

    def mean(i, n):
        return sum(x["close"] for x in c[i - n + 1:i + 1]) / n

    def rsi2(i):
        moves = [c[k]["close"] - c[k - 1]["close"] for k in (i - 1, i)]
        up, down = sum(m for m in moves if m > 0), -sum(m for m in moves if m < 0)
        return 100 * up / (up + down) if up + down else 50

    def entry(i):
        d = 1 if c[i]["close"] > mean(i, 200) else -1
        if (rsi2(i) < 10) if d == 1 else (rsi2(i) > 90):
            return d, c[i]["close"] - d * 3 * a[i], None

    return run(c, entry, lambda i, d: (c[i]["close"] - mean(i, 5)) * d > 0, cost)


def report(name, trades, first, last):
    if not trades:
        print(f"  {name:24} no trades")
        return
    mid = first + (last - first) / 2
    rs = [r for _, r in trades]
    peak = total = worst = 0
    for r in rs:
        total += r
        peak = max(peak, total)
        worst = max(worst, peak - total)
    gain, loss = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    h1 = sum(r for t, r in trades if t < mid)
    print(f"  {name:24} n {len(rs):4} win {100 * sum(r > 0 for r in rs) / len(rs):3.0f}% total {total:+7.1f}R "
          f"PF {gain / loss if loss else 99:4.2f} maxDD {worst:5.1f}R halves {h1:+.1f} / {total - h1:+.1f}")


def main():
    for symbol, cost in COST.items():
        h1 = history(symbol, "1h", 60, 4)
        d1 = history(symbol, "1day", 1440, 1)
        d1 = [c for c in d1 if c["end"].year >= 2015]
        h4 = resample4(h1)
        print(f"{symbol} H1 {h1[0]['end']:%b %Y}-{h1[-1]['end']:%b %Y} | D1 {d1[0]['end']:%b %Y}-{d1[-1]['end']:%b %Y}")
        for name, c, trades in (
            ("Breakout 20 H4", h4, donchian(h4, cost)),
            ("Breakout 20 daily", d1, donchian(d1, cost)),
            ("Breakout daily buy-only", d1, donchian(d1, cost, True)),
            ("EMA 50/200 H4", h4, ema_cross(h4, cost)),
            ("Momentum 50 daily", d1, momentum(d1, cost)),
            ("Asia range to London", h1, session(h1, cost, 0, 7, 12, 17)),
            ("New York opening range", h1, session(h1, cost, 13, 14, 17, 20)),
            ("Bollinger reversion H1", h1, bollinger(h1, cost)),
            ("RSI2 pullback daily", d1, rsi_pullback(d1, cost)),
        ):
            report(name, trades, c[0]["end"], c[-1]["end"])


if __name__ == "__main__":
    main()

"""Smart Money Concept rules: liquidity sweep, change of character (CHoCH), order block.

A buy (a sell is the mirror image):
  1. Liquidity: a swing low, where stop losses sit.
  2. Sweep: a candle dips below it and closes back above (the trap).
  3. CHoCH: within 12 candles, a close above the last swing high.
  4. Order block: the last bearish candle before that push.
  5. Confirmation: price returns to the order block and prints a bullish engulfing candle.
Only closed candles are used, so the backtest cannot see the future.
"""

SWING = 3        # candles on each side that make a swing point
LOOKBACK = 100   # how old a swept level may be
CHOCH_WAIT = 12  # candles allowed between sweep and CHoCH
RETEST_WAIT = 16 # candles allowed between CHoCH and confirmation
ASIA = (0, 7)    # Power of 3: accumulation range, Ghana time
LONDON = (7, 12) # Power of 3: manipulation window


def flip(c):
    """Mirror prices so sell setups reuse the buy logic."""
    return {"open": -c["open"], "close": -c["close"], "high": -c["low"], "low": -c["high"], "end": c["end"]}


def buys(c, retest=True, po3=False):
    """Yield (index, entry, stop) for every buy setup, oldest first."""
    atr = None
    lows, highs = [], []   # confirmed swings: (index, price)
    sweep = None           # [index, low, level to break]
    block = None           # [choch index, ob low, ob high, sweep low]
    asia = {}              # date -> [high, low]
    for i, x in enumerate(c):
        size = x["high"] - x["low"]
        atr = size if atr is None else atr + (size - atr) / 14
        start = x["end"] - (c[1]["end"] - c[0]["end"]) if len(c) > 1 else x["end"]
        if ASIA[0] <= start.hour < ASIA[1]:
            hi, lo = asia.get(start.date(), (x["high"], x["low"]))
            asia[start.date()] = (max(hi, x["high"]), min(lo, x["low"]))

        # step 5: wait for the return to the order block
        if block:
            at, ob_low, ob_high, floor = block
            p = c[i - 1]
            if i - at > RETEST_WAIT or x["low"] < floor:
                block = None
            elif (i > at and min(x["low"], p["low"]) <= ob_high and p["close"] < p["open"]
                  and x["close"] > x["open"] and x["close"] > p["open"]):
                stop = min(floor, x["low"]) - 0.2 * atr
                yield i, x["close"], stop
                block = None

        # step 3: change of character
        if sweep:
            at, floor, level = sweep
            if i - at > CHOCH_WAIT or x["low"] < floor:
                sweep = None
            elif x["close"] > level:
                ob = next((c[k] for k in range(i - 1, max(at - 6, 0), -1)
                           if c[k]["close"] < c[k]["open"]), None)
                if not retest:
                    yield i, x["close"], floor - 0.2 * atr
                elif ob:
                    block = [i, ob["low"], ob["high"], floor]
                sweep = None

        # step 2: sweep of a swing low (or of the Asia low for Power of 3)
        if po3:
            box = asia.get(start.date())
            level = box[1] if box and LONDON[0] <= start.hour < LONDON[1] else None
            swept = level is not None and x["low"] < level < x["close"]
        else:
            taken = [s for s in lows if i - s[0] <= LOOKBACK and x["low"] < s[1]]
            swept = any(x["close"] > s[1] for s in taken)
        if highs and swept:
            sweep = [i, x["low"], highs[-1][1]]
        lows = [s for s in lows if x["low"] >= s[1]]   # a level is spent once taken

        # step 1: confirm swing points SWING candles late
        k = i - SWING
        if k >= SWING:
            around = c[k - SWING:i + 1]
            if c[k]["low"] == min(y["low"] for y in around):
                lows.append((k, c[k]["low"]))
            if c[k]["high"] == max(y["high"] for y in around):
                highs.append((k, c[k]["high"]))


def setups(c, retest=True, po3=False, reward=2.0):
    """All setups as (index, side, entry, stop, target). Power of 3 uses London hours."""
    out = []
    for d, data in ((1, c), (-1, [flip(x) for x in c])):
        for i, entry, stop in buys(data, retest, po3):
            entry, stop = d * entry, d * stop
            out.append((i, "BUY" if d == 1 else "SELL", entry, stop, entry + reward * (entry - stop)))
    return sorted(out)

"""BTC same-day breakout (practice). One trade a day: first M15 close out of the
Asian range (07:00-16:00) or yesterday's high/low (07:00-20:00), with the H1 50 EMA trend."""
from datetime import timedelta

MIN_RISK = 0.001  # skip stops closer than 0.1% of price: the spread would eat them
M15 = timedelta(minutes=15)


def first_signal(today, above_ema, y_high, y_low, atr):
    """today: closed M15 candles since 00:00. above_ema(candle) -> bool.
    Return (candle_end, rule, side, entry, stop, target), or None."""
    asia = [c for c in today if (c["end"] - M15).hour < 7]
    if not asia:
        return None
    high, low = max(c["high"] for c in asia), min(c["low"] for c in asia)
    for c in today:
        hour, close = (c["end"] - M15).hour, c["close"]
        if not 7 <= hour < 20:
            continue
        up = above_ema(c)
        if hour < 16 and (close > high if up else close < low):
            rule, stop = "Asian range", (high + low) / 2
        elif close > y_high if up else close < y_low:
            rule, stop = "yesterday's high/low", close - (1 if up else -1) * 0.3 * atr
        else:
            continue
        d = 1 if up else -1
        if (close - stop) * d <= close * MIN_RISK:
            return None
        return c["end"], rule, "BUY" if up else "SELL", close, stop, close + 2 * (close - stop)
    return None

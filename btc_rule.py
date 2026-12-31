"""BTC 50-day momentum: the same code is used by the live bot and the test."""


def replay(d1):
    """Return (closed_trades, open_position, event_on_last_candle)."""
    wide, pos, trades, event, previous = d1[0]["high"] - d1[0]["low"], None, [], None, 0
    for i, x in enumerate(d1):
        before = d1[i - 1]["close"] if i else x["close"]
        wide += (max(x["high"], before) - min(x["low"], before) - wide) / 14
        if i < 50:
            continue
        side = 1 if x["close"] > d1[i - 50]["close"] else -1
        event = None
        if pos:  # stop first
            d, entry, stop, _ = pos
            if (x["low"] <= stop) if d == 1 else (x["high"] >= stop):
                fill = min(stop, x["open"]) if d == 1 else max(stop, x["open"])
                trades.append((x["end"], d, entry, stop, fill))
                pos = None
        if previous and side != previous:  # direction changed: close, then reverse
            closed = None
            if pos:
                d, entry, stop, _ = pos
                trades.append((x["end"], d, entry, stop, x["close"]))
                closed = d
            pos = (side, x["close"], x["close"] - side * 2 * wide, x["end"])
            event = (side, closed)
        previous = side
    return trades, pos, event

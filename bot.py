import json, os, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

# Trading hours in UTC (same as Ghana time). Edit if you like.
PAIRS = {"XAU/USD": (7, 17), "EUR/USD": (7, 16), "BTC/USD": (12, 21)}
DECIMALS = {"XAU/USD": 2, "EUR/USD": 5, "BTC/USD": 2}
REWARD = 2.0  # target = 2 x risk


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
        start = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=

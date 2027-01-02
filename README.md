# signals-bot

Sends trade signals to Telegram. It does not place trades.

## How it runs
A cron-job.org job starts the `signals` workflow every 5 minutes with `mode=auto`.
Pressing **Run workflow** by hand (mode `test`) sends a "Bot connected" check.

## Rules (Ghana time)
| Pair | Rule | When |
|---|---|---|
| XAUUSD | M15 liquidity sweep + change of character, with H1 trend (`smc.py`) | 07:00-17:00 Mon-Fri, paused around news |
| EURUSD | First H1 close outside the 00:00-07:00 range; stop other side, target 2R | signals 08:00-12:00, close by 17:00 |
| BTCUSD | 50-day momentum on daily candles, stop 2x ATR, exit on stop, reverse on direction change | checked 00:05 daily |

Hourly updates run 07:00-21:00 (BTC status at 07, 12 and 18). These rules are weak or unproven: demo only.

## Upkeep
- Secrets needed: `TELEGRAM_TOKEN`, `CHAT_ID`, `TD_KEY`.
- The GitHub key used by cron-job.org expires on 30 March 2027.
- Gold rule test (public M15 data, 0.30 cost): 2018-2025 +103R over 477 trades, but 2008-2017 -41R. Not proven: demo only.

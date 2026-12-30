# signals-bot

Sends supply and demand trade signals to Telegram. It does not place trades.

## How it runs
A cron-job.org job starts the `signals` workflow every 5 minutes with `mode=auto`.
Pressing **Run workflow** by hand (mode `test`) sends a "Bot connected" check.

## Pairs and hours (Ghana time)
| Pair | Hours | Days |
|---|---|---|
| XAUUSD | 07:00-17:00 | Mon-Fri |
| EURUSD | 07:00-16:00 | Mon-Fri |
| BTCUSD | 12:00-21:00 | Every day |

## Messages
- **ZONE signal:** M5 engulfing candle at an H1 supply or demand zone.
- **TREND signal (higher risk):** M5 pullback in the direction of the H1 trend.
- **Hourly update:** about :25 past each hour: price, trend, zones, news within 2 hours.
- Signals pause 30 minutes before and after high-impact news.

## Upkeep
- Secrets needed: `TELEGRAM_TOKEN`, `CHAT_ID`, `TD_KEY`.
- The GitHub key used by cron-job.org expires on 30 March 2027.
- Not backtested. Test on a demo account.

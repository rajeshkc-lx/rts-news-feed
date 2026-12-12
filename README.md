# rts-news-feed

A feed of high-impact market news for NIFTY50, MCX crude oil, gold and
silver, BTC, ETH, SOL, XRP, LINK, BNB and USDINR, as one JSON file that a
trading client can fetch with a plain GET. A GitHub Actions workflow runs every
10 minutes; it publishes only while publishing is switched on (see
"Pausing and resuming").

## How it works

Every 10 minutes `.github/workflows/update-feed.yml` runs `scripts/collect_news.py`:

1. It reads the public RSS feeds listed in `scripts/feeds.json` (Indian markets,
   RBI, the Fed, oil, forex, crypto and Google News searches) and keeps
   headlines from the last 70 minutes.
2. It skips headlines already in `news.json` or already looked at
   (`state/seen.json`, kept for 3 days), so each headline is classified once.
3. It sends only the new headlines to the Claude API (`claude-haiku-5-5`, with
   structured output), which rates each affected asset from -3 to +3. A
   headline is kept when at least one asset is rated -2, -3, +2 or +3; the
   rest is dropped. The cut-off is `KEEP_MIN_ABS_IMPACT` (default 2) at the
   top of `scripts/collect_news.py`: set it to 1 to also keep marginal news,
   or 3 for extreme news only.
4. `scripts/update_feed.py` merges them into `news.json`, removes expired items,
   validates the file against the schema and writes it.
5. The workflow commits `news.json` and `state/seen.json` when something
   changed, and at least once an hour while publishing is on, so `generated_at`
   stays fresh.

GitHub's scheduler often starts runs a few minutes late, and can skip runs at
busy times, so expect updates roughly every 10 to 15 minutes.

## Turning it on: the API key

The workflow needs a Claude API key, stored as a repository secret. Without it,
runs still fetch the feeds and log what they found, but change nothing.

1. Create a key in the Claude Console (https://platform.claude.com, API Keys).
   Setting a monthly spend limit there is a good idea.
2. In this repo on GitHub, open Settings, then Secrets and variables, then Actions.
3. Choose New repository secret. Name it `ANTHROPIC_API_KEY`, paste the key as
   the value, and save.
4. Open the Actions tab, pick "Update news feed", and choose Run workflow.
   Leave "Classify and publish news.json on this run" ticked and start it.
   This one run classifies and publishes even while scheduled publishing is
   paused.

## Pausing and resuming

The schedule always runs, but scheduled runs classify and publish only while
the repository variable `NEWS_PUBLISH` is `true`:

- Paused (the variable is missing or anything other than `true`): each run
  fetches the RSS feeds and logs the headline counts. It does not call the
  Claude API, so it costs nothing, and it does not change `news.json` or
  `state/seen.json`.
- On: in Settings, then Secrets and variables, then Actions, open the
  Variables tab, choose New repository variable, name it `NEWS_PUBLISH` and
  set it to `true`. To pause again, change it to `false` or delete it.

A manual Run workflow with the publish box ticked always classifies and
publishes, whatever the variable says.

Never put the key in a file in this repo: the repo is public.

To add or remove news sources, edit `scripts/feeds.json`.

## Fetching it

```
https://raw.githubusercontent.com/rajeshkc-lx/rts-news-feed/main/news.json
```

The repo is public, so no token is needed. GitHub's raw CDN can serve a copy
up to about 5 minutes old; `generated_at` tells you when the file was written.

```python
import requests
feed = requests.get(
    "https://raw.githubusercontent.com/rajeshkc-lx/rts-news-feed/main/news.json",
    timeout=10,
).json()
```

## Candles for chart reads

A second workflow, `.github/workflows/update-candles.yml`, runs every 15
minutes and runs `scripts/collect_candles.py`. It needs no API key. It saves
the last 200 candles for each market, with indicators worked out from closed
candles, under `candles/`:

| File | Market | Interval | Source |
|---|---|---|---|
| `candles/crypto/BTC_15m.json` (also ETH, SOL, XRP, LINK, BNB) | Crypto, USD | 15m | Delta Exchange India perpetuals; falls back to Binance.US spot, then Coinbase spot |
| `candles/nifty/NIFTY50_5m.json` | Nifty 50 index | 5m | Yahoo Finance (`^NSEI`) |
| `candles/commodities/CRUDE_15m.json` | NYMEX WTI crude, USD/bbl | 15m | Yahoo Finance (`CL=F`) |
| `candles/commodities/GOLD_15m.json` | COMEX gold, USD/oz | 15m | Yahoo Finance (`GC=F`) |
| `candles/commodities/SILVER_15m.json` | COMEX silver, USD/oz | 15m | Yahoo Finance (`SI=F`) |
| `candles/commodities/USDINR_15m.json` | USD/INR | 15m | Yahoo Finance (`INR=X`) |
| `candles/index.json` | Every file's source, newest candle and any fetch error | | |

The commodity files are international futures, not MCX contracts: there is no
free MCX intraday feed. MCX prices follow them closely through USD/INR, but
levels differ (duties, contract months), so label them as international.

Raw URLs (no token needed; GitHub's CDN can serve a copy up to about 5 minutes old):

```
https://raw.githubusercontent.com/rajeshkc-lx/rts-news-feed/main/candles/index.json
https://raw.githubusercontent.com/rajeshkc-lx/rts-news-feed/main/candles/crypto/BTC_15m.json
https://raw.githubusercontent.com/rajeshkc-lx/rts-news-feed/main/candles/nifty/NIFTY50_5m.json
https://raw.githubusercontent.com/rajeshkc-lx/rts-news-feed/main/candles/commodities/GOLD_15m.json
```

Each file:

| Field | Meaning |
|---|---|
| `generated_at` | UTC time the file was last rewritten. A file is rewritten only when its candles change, so Nifty and commodity files stay still while their markets are closed. |
| `source`, `description`, `interval` | Where the candles came from and what they are. |
| `last_candle_open`, `last_candle_is_forming` | Open time (UTC) of the newest candle, and whether it is still forming. |
| `indicators` | From closed candles: `close`, two EMAs (EMA20/EMA50; EMA9/EMA21 for Nifty), `rsi14` (Wilder), `trend` (`up`, `down`, `sideways`), `trend_strength_pct` and the rule used. |
| `indicators_1h` | Commodities only: the same on 1h candles built from the 15m ones, aligned to IST clock hours. |
| `session_today_ist` | Nifty only: today's open, high, low and last, and the previous session's close. |
| `candles` | Oldest first, rows of `[time (UTC open), open, high, low, close, volume]`. Nifty volume is 0 (Yahoo gives none for the index), so VWAP can't be worked out. |

If a fetch fails, the previous file stays and `candles/index.json` shows
`last_error` for it. Treat a crypto file whose `last_candle_open` is more than
about 45 minutes old as stale.

## Files

- `news.json`: the feed.
- `.github/workflows/update-feed.yml`: the 10-minute schedule and the `NEWS_PUBLISH` switch.
- `.github/workflows/update-candles.yml` and `scripts/collect_candles.py`: the 15-minute candle job.
- `candles/`: candle files for the chart reads.
- `scripts/collect_news.py`: fetches the RSS feeds and classifies new headlines with Claude.
- `scripts/feeds.json`: the list of news sources.
- `state/seen.json`: ids of headlines already looked at.
- `schema/news-feed.schema.json`: JSON Schema (draft 2020-12), `MarketNewsFeed` v2.0.
- `scripts/update_feed.py`: merges new items, drops expired ones, validates and writes `news.json`.

## Fields

Top level:

| Field | Meaning |
|---|---|
| `schema_version` | `"2.0"`: impact on the -3 to +3 scale. (`"1.0"` used high/medium/low and bullish/bearish.) |
| `generated_at` | UTC time the file was written. It is refreshed at least once an hour even when there is no news, so it doubles as a heartbeat. |
| `window_minutes` | How far back each run looks for headlines (70). |
| `items` | News items, newest first. Empty when nothing high-impact happened. |

Each item:

| Field | Meaning |
|---|---|
| `id` | Stable hash of source + headline. Use it to skip news you already acted on. |
| `published_at` | When the news was published (UTC). |
| `headline`, `summary`, `source` | What happened and who reported it. |
| `category` | `central_bank`, `macro_data`, `geopolitical`, `supply`, `regulation`, `corporate`, `crypto_event` or `other`. |
| `max_impact` | 0 to 3: the largest absolute asset `impact` in the item, for quick filtering. |
| `assets` | One entry per affected asset (see below). |
| `expires_at` | When the item should stop counting. Items past this are removed on the next run. |

Each asset entry:

| Field | Meaning |
|---|---|
| `symbol` | `NIFTY50`, `MCX_CRUDEOIL`, `MCX_GOLD`, `MCX_SILVER`, `BTC`, `ETH`, `SOL`, `XRP`, `LINK`, `BNB` or `USDINR`. |
| `impact` | Whole number for the asset's price: -3 extremely negative, -2 negative, -1 marginally negative, 0 neutral (relevant but no clear direction), +1 marginally positive, +2 positive, +3 extremely positive. For USDINR, positive means the dollar rises and the rupee weakens. |
| `impact_label` | The same in words: `extremely_negative`, `negative`, `marginally_negative`, `neutral`, `marginally_positive`, `positive`, `extremely_positive`. |
| `confidence` | 0 to 1, how sure the classification is. |
| `horizon` | `intraday`, `1-3d` or `1w+`. |

## Client tips

- Drop items whose `expires_at` has passed, and track `id` to avoid acting twice.
- If `generated_at` is more than about 2 hours old, treat the feed as stale.
- The impact scores are an automated reading of the news, not trading advice.

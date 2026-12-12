# rts-news-feed

A feed of high-impact market news for NIFTY50, MCX crude oil, gold and
silver, BTC, ETH, SOL, XRP, LINK, BNB and USDINR, as one JSON file that a
trading client can fetch with a plain GET. A GitHub Actions workflow refreshes
it every 10 minutes.

## How it works

Every 10 minutes `.github/workflows/update-feed.yml` runs `scripts/collect_news.py`:

1. It reads the public RSS feeds listed in `scripts/feeds.json` (Indian markets,
   RBI, the Fed, oil, forex, crypto and Google News searches) and keeps
   headlines from the last 70 minutes.
2. It skips headlines already in `news.json` or already looked at
   (`state/seen.json`, kept for 3 days), so each headline is classified once.
3. It sends only the new headlines to the Claude API (`claude-haiku-5-5`, with
   structured output) to rate impact and direction per asset. Headlines rated
   medium or high impact are kept; routine news is dropped.
4. `scripts/update_feed.py` merges them into `news.json`, removes expired items,
   validates the file against the schema and writes it.
5. The workflow commits `news.json` and `state/seen.json` when something
   changed, and at least once an hour so `generated_at` stays fresh.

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
4. Open the Actions tab, pick "Update news feed", and choose Run workflow to
   start the first run without waiting for the schedule.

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

## Files

- `news.json`: the feed.
- `.github/workflows/update-feed.yml`: the 10-minute schedule.
- `scripts/collect_news.py`: fetches the RSS feeds and classifies new headlines with Claude.
- `scripts/feeds.json`: the list of news sources.
- `state/seen.json`: ids of headlines already looked at.
- `schema/news-feed.schema.json`: JSON Schema (draft 2020-12), `MarketNewsFeed` v1.0.
- `scripts/update_feed.py`: merges new items, drops expired ones, validates and writes `news.json`.

## Fields

Top level:

| Field | Meaning |
|---|---|
| `schema_version` | Always `"1.0"` for this schema. |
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
| `impact` | `high`, `medium` or `low`. |
| `impact_score` | 1 (minor) to 5 (market-wide shock). |
| `assets` | One entry per affected asset (see below). |
| `expires_at` | When the item should stop counting. Items past this are removed on the next run. |

Each asset entry:

| Field | Meaning |
|---|---|
| `symbol` | `NIFTY50`, `MCX_CRUDEOIL`, `MCX_GOLD`, `MCX_SILVER`, `BTC`, `ETH`, `SOL`, `XRP`, `LINK`, `BNB` or `USDINR`. |
| `direction` | `bullish`, `bearish`, `neutral` or `uncertain`. |
| `direction_score` | -1 (strongly bearish) to +1 (strongly bullish), for numeric weighting. |
| `confidence` | 0 to 1, how sure the classification is. |
| `horizon` | `intraday`, `1-3d` or `1w+`. |

## Client tips

- Drop items whose `expires_at` has passed, and track `id` to avoid acting twice.
- If `generated_at` is more than about 2 hours old, treat the feed as stale.
- The direction and scores are an automated reading of the news, not trading advice.

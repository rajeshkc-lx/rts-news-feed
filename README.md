# rts-news-feed

An hourly feed of high-impact market news for NIFTY50, MCX crude oil, gold and
silver, BTC, ETH, SOL, XRP, LINK, BNB and USDINR, as one JSON file that a
trading client can fetch with a plain GET.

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

- `news.json`: the feed, rewritten every hour.
- `schema/news-feed.schema.json`: JSON Schema (draft 2020-12), `MarketNewsFeed` v1.0.
- `scripts/update_feed.py`: merges new items, drops expired ones, validates and writes `news.json`.

## Fields

Top level:

| Field | Meaning |
|---|---|
| `schema_version` | Always `"1.0"` for this schema. |
| `generated_at` | UTC time the file was written. It changes every hour even when there is no news, so it doubles as a heartbeat. |
| `window_minutes` | How far back that run searched for news (70). |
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

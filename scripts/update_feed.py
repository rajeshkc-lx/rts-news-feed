#!/usr/bin/env python3
"""Build or check news.json for the MarketNewsFeed v1.0 schema.

Usage:
  python3 scripts/update_feed.py --new new_items.json   # merge new items, write news.json
  python3 scripts/update_feed.py --check                # validate news.json only

new_items.json is a JSON array of items in the schema's item shape. An item
without an "id" gets one: the first 16 hex chars of sha1(source + "|" + headline).

On merge the script keeps unexpired items from the current news.json, adds the
new ones (a new item replaces an old one with the same id), drops items whose
expires_at has passed (items with no expires_at are dropped 24 h after
published_at), sorts newest first, sets generated_at to now, validates against
schema/news-feed.schema.json and only then writes news.json.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "news.json"
SCHEMA = ROOT / "schema" / "news-feed.schema.json"
WINDOW_MINUTES = 70
DEFAULT_TTL = timedelta(hours=24)


def parse_ts(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"timestamp without timezone: {value}")
    return dt


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_id(item):
    key = f"{item.get('source', '')}|{item['headline']}".strip().lower()
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def validate(feed):
    import jsonschema
    schema = json.loads(SCHEMA.read_text())
    jsonschema.Draft202012Validator(schema).validate(feed)
    # The schema marks these as date-time; check them strictly here.
    parse_ts(feed["generated_at"])
    for item in feed["items"]:
        for key in ("published_at", "expires_at"):
            if key in item:
                parse_ts(item[key])
        symbols = [a["symbol"] for a in item["assets"]]
        if len(symbols) != len(set(symbols)):
            raise ValueError(f"item {item['id']} lists a symbol twice")


def expired(item, now):
    if "expires_at" in item:
        return parse_ts(item["expires_at"]) <= now
    return parse_ts(item["published_at"]) + DEFAULT_TTL <= now


def load_items():
    if not FEED.exists():
        return []
    try:
        return json.loads(FEED.read_text()).get("items", [])
    except (json.JSONDecodeError, AttributeError):
        print("warning: existing news.json unreadable, starting fresh", file=sys.stderr)
        return []


def merge_and_write(new_items, now=None):
    """Merge new items into news.json, drop expired ones, validate and write.

    Returns (feed, changed) where changed is True when the item list differs
    from what was in news.json before (generated_at alone does not count).
    """
    now = now or datetime.now(timezone.utc)
    old_items = load_items()
    for item in new_items:
        item.setdefault("id", make_id(item))

    merged = {}
    for item in old_items + new_items:  # new ones win on equal id
        merged[item["id"]] = item
    items = [i for i in merged.values() if not expired(i, now)]
    items.sort(key=lambda i: parse_ts(i["published_at"]), reverse=True)

    feed = {
        "schema_version": "1.0",
        "generated_at": iso(now),
        "window_minutes": WINDOW_MINUTES,
        "items": items,
    }
    validate(feed)
    FEED.write_text(json.dumps(feed, indent=2, ensure_ascii=False) + "\n")
    changed = items != old_items
    print(f"wrote news.json: {len(items)} items "
          f"({len(new_items)} new, {len(old_items)} previous)")
    return feed, changed


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--new", type=Path, help="JSON array of new items")
    g.add_argument("--check", action="store_true", help="validate news.json only")
    args = ap.parse_args()

    if args.check:
        validate(json.loads(FEED.read_text()))
        print("news.json is valid")
        return

    new_items = json.loads(args.new.read_text())
    if not isinstance(new_items, list):
        sys.exit("new items file must hold a JSON array")
    merge_and_write(new_items)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Fetch a single public X/Twitter post via public syndication endpoints.

Usage:
  python3 scripts/fetch_tweet.py --url https://x.com/user/status/123 --pretty

Output shape matches the repo's existing expectation:
{
  "tweet": {
    "text": "...",
    "screen_name": "user",
    "author_name": "User Name",
    "likes": 123,
    "retweets": null,
    "views": null,
    "replies_count": 4,
    "created_at": "2026-01-01T00:00:00.000Z",
    "lang": "en",
    "media": [...],
    "links": [...]
  },
  "url": "https://x.com/user/status/123",
  "source": "x-syndication"
}
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "Mozilla/5.0 (compatible; x-post-playbook/1.0; +https://github.com/BlueBirdBack/x-post-playbook-skill)"


class FetchError(RuntimeError):
    pass


def _http_json(url: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json,text/plain,*/*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        raise FetchError(f"HTTP {exc.code} from {url}: {body}") from exc
    except urllib.error.URLError as exc:
        raise FetchError(f"Network error fetching {url}: {exc}") from exc

    try:
        parsed = json.loads(data)
    except json.JSONDecodeError as exc:
        raise FetchError(f"Invalid JSON from {url}: {data[:300]}") from exc
    if not isinstance(parsed, dict):
        raise FetchError(f"Unexpected payload from {url}: expected object")
    return parsed


def _extract_status_id(url: str) -> str:
    match = re.search(r"/(?:i/status|[A-Za-z0-9_]{1,20}/status)/(\d+)", url)
    if not match:
        raise FetchError(f"Could not find status ID in URL: {url}")
    return match.group(1)


def _canonical_url(screen_name: str | None, status_id: str) -> str:
    if screen_name:
        return f"https://x.com/{screen_name}/status/{status_id}"
    return f"https://x.com/i/status/{status_id}"


def _fetch_syndication(status_id: str) -> dict[str, Any]:
    return _http_json(f"https://cdn.syndication.twimg.com/tweet-result?id={status_id}&token=x")


def _fetch_oembed(url: str) -> dict[str, Any] | None:
    encoded = urllib.parse.quote(url, safe="")
    try:
        return _http_json(f"https://publish.twitter.com/oembed?url={encoded}")
    except FetchError:
        return None


def _replace_entities(text: str, entities: dict[str, Any]) -> str:
    cleaned = text

    for item in entities.get("urls", []) or []:
        short = item.get("url")
        expanded = item.get("expanded_url") or item.get("display_url") or short
        if short and expanded:
            cleaned = cleaned.replace(short, expanded)

    for item in entities.get("media", []) or []:
        short = item.get("url")
        if short:
            cleaned = cleaned.replace(short, "")

    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_media(payload: dict[str, Any]) -> list[dict[str, Any]]:
    media: list[dict[str, Any]] = []

    for photo in payload.get("photos", []) or []:
        url = photo.get("url")
        if not url:
            continue
        media.append(
            {
                "type": "photo",
                "url": url,
                "expanded_url": photo.get("expandedUrl"),
                "width": photo.get("width"),
                "height": photo.get("height"),
            }
        )

    seen = {item.get("url") for item in media}
    for detail in payload.get("mediaDetails", []) or []:
        direct = detail.get("media_url_https")
        if not direct or direct in seen:
            continue
        original = detail.get("original_info") or {}
        media.append(
            {
                "type": detail.get("type") or "media",
                "url": direct,
                "expanded_url": detail.get("expanded_url"),
                "width": original.get("width"),
                "height": original.get("height"),
            }
        )
        seen.add(direct)

    return media


def _extract_links(entities: dict[str, Any]) -> list[str]:
    links: list[str] = []
    for item in entities.get("urls", []) or []:
        expanded = item.get("expanded_url") or item.get("url")
        if expanded and expanded not in links:
            links.append(expanded)
    return links


def fetch_tweet(url: str) -> dict[str, Any]:
    status_id = _extract_status_id(url)
    syndication = _fetch_syndication(status_id)

    user = syndication.get("user") or {}
    entities = syndication.get("entities") or {}
    text = _replace_entities(str(syndication.get("text") or ""), entities)

    canonical = _canonical_url(user.get("screen_name"), status_id)
    oembed = _fetch_oembed(canonical)

    author_name = user.get("name")
    if not author_name and oembed:
        author_name = oembed.get("author_name")
        if isinstance(author_name, str):
            author_name = html.unescape(author_name)

    tweet = {
        "text": text,
        "screen_name": user.get("screen_name"),
        "author_name": author_name,
        "likes": syndication.get("favorite_count"),
        "retweets": syndication.get("retweet_count"),
        "views": syndication.get("view_count"),
        "replies_count": syndication.get("conversation_count"),
        "created_at": syndication.get("created_at"),
        "lang": syndication.get("lang"),
        "media": _extract_media(syndication),
        "links": _extract_links(entities),
    }

    return {
        "tweet": tweet,
        "url": canonical,
        "source": "x-syndication",
        "oembed_author_url": (oembed or {}).get("author_url"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch a public X post via syndication endpoints")
    parser.add_argument("--url", required=True, help="X/Twitter post URL")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    args = parser.parse_args()

    payload = fetch_tweet(args.url)
    if args.pretty:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FetchError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)

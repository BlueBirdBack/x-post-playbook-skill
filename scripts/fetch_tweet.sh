#!/usr/bin/env bash
# Fetch a single public X/Twitter post via public X syndication endpoints.
#
# Usage:
#   bash scripts/fetch_tweet.sh <url> [output.json]
#
# Output is compatible with post_to_playbook.py --input.
# No browser automation, X login, or Node dependency required.

set -euo pipefail

URL="${1:?Usage: bash scripts/fetch_tweet.sh <url> [output.json]}"
OUTPUT="${2:-}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

JSON=$(python3 "$SCRIPT_DIR/fetch_tweet.py" --url "$URL" --pretty)

if [[ -n "$OUTPUT" ]]; then
    printf '%s\n' "$JSON" > "$OUTPUT"
    echo "Saved: $OUTPUT" >&2
else
    printf '%s\n' "$JSON"
fi

"""Read public, newest-first channel videos. Search result order never proves recency."""

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from urllib.request import urlopen

UNITS = dict(
    second=1, minute=60, hour=3600, day=86400, week=604800, month=2592000, year=31536000
)


def publication(value):
    if not isinstance(value, str):
        return {}
    match = re.search(
        r"(\d{1,4})\s*(seconds?|minutes?|hours?|days?|weeks?|months?|years?|mo|[smhdwy]) ago",
        value,
    )
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if match:
        unit = {
            "s": "second",
            "m": "minute",
            "h": "hour",
            "d": "day",
            "w": "week",
            "mo": "month",
            "y": "year",
        }.get(match[2], match[2].rstrip("s"))
        seconds = int(match[1]) * UNITS[unit]
        if seconds > 100 * 365 * 86400:
            return {}
        when = now - timedelta(seconds=seconds)
        return {"published": when.isoformat(), "approximate": True}
    try:
        when = datetime.fromisoformat(value)
        if not when.tzinfo:
            when = when.replace(tzinfo=timezone.utc)
        if when <= now:
            return {"published": when.astimezone(timezone.utc).isoformat()}
    except (ValueError, OverflowError):
        pass
    return {}


def parse_channel(data, name):
    channel = data["metadata"]["channelMetadataRenderer"]["title"]
    if not name.startswith("@") and channel.casefold() != name.casefold():
        return []
    tabs = data["contents"]["twoColumnBrowseResultsRenderer"]["tabs"]
    grid = next(
        (
            t["tabRenderer"]["content"]["richGridRenderer"]
            for t in tabs
            if "richGridRenderer" in t.get("tabRenderer", {}).get("content", {})
        ),
        {},
    )
    chips = grid.get("header", {}).get("chipBarViewModel", {}).get("chips", [])
    if not any(
        c.get("chipViewModel", {}).get("text") == "Latest"
        and c["chipViewModel"].get("selected")
        for c in chips
    ):
        return []
    rows = []
    for position, item in enumerate(grid["contents"][:6]):
        lock = (
            item.get("richItemRenderer", {})
            .get("content", {})
            .get("lockupViewModel", {})
        )
        key = lock.get("contentId", "")
        if not re.fullmatch(r"[\w-]{11}", key, re.ASCII):
            continue
        meta = lock["metadata"]["lockupMetadataViewModel"]
        info = meta["metadata"]["contentMetadataViewModel"]["metadataRows"]
        age = next(
            (
                p["accessibilityLabel"]
                for row in info
                for p in row.get("metadataParts", [])
                if "ago" in p.get("accessibilityLabel", "")
            ),
            "",
        )
        overlays = lock["contentImage"]["thumbnailViewModel"].get("overlays", [])
        duration = next(
            (
                badge.get("thumbnailBadgeViewModel", {}).get("text", "")
                for overlay in overlays
                for badge in overlay.get("thumbnailBottomOverlayViewModel", {}).get(
                    "badges", []
                )
            ),
            "",
        )
        if not age or not re.fullmatch(r"\d+(?::[0-5]\d){1,2}", duration):
            continue
        rows.append(
            dict(
                id=key,
                title=meta["title"]["content"][:180],
                channel=channel,
                duration=duration,
                reason=name,
                creator=name,
                latest=position == 0,
                checked=datetime.now(timezone.utc).isoformat(),
                **publication(age),
            )
        )
    return rows


def uploads(name):
    handle = name.removeprefix("@").replace(" ", "")
    if not re.fullmatch(r"[\w.-]{3,30}", handle):
        return []
    try:
        with urlopen(
            "https://www.youtube.com/@" + quote(handle) + "/videos?hl=en", timeout=6
        ) as response:
            html = response.read(4_000_000).decode("utf-8", "replace")
        data, _ = json.JSONDecoder().raw_decode(
            html.partition("var ytInitialData = ")[2]
        )
        return parse_channel(data, name)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return []

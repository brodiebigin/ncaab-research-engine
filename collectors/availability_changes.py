"""Free public Tip-Off Status RSS monitor for conference availability changes.

This is an alert feed, not a complete D-I injury database. Entries retain the
publisher's text, link, timestamp and official/unofficial label. They are never
converted into player availability adjustments automatically.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from html import unescape
from xml.etree import ElementTree as ET
import re

from .http import get_text

URL = "https://tipoffstatus.com/changes.xml"


def _plain_text(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return " ".join(unescape(value).split())


def fetch_availability_changes():
    """Return recent RSS items with provenance; an empty feed is not all-clear."""
    raw = get_text(URL, headers={"Accept": "application/rss+xml, application/xml, text/xml"})
    root = ET.fromstring(raw)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Tip-Off Status RSS missing channel")
    rows = []
    for item in channel.findall("item"):
        title = _plain_text(item.findtext("title", default=""))
        description = _plain_text(item.findtext("description", default=""))
        identity = re.match(
            r"^\s*(?:#\s*\d+\s+)?(?P<player>.+?)\s+\((?P<team>[^)]+)\)\s*:\s*(?P<status>.+?)\s*$",
            title,
        )
        player_name = identity.group("player").strip() if identity else ""
        team_name = identity.group("team").strip() if identity else ""
        status_text = identity.group("status").strip() if identity else ""
        link = (item.findtext("link", default="") or "").strip()
        game_date_match = re.search(r"/games/(\d{4}-\d{2}-\d{2})-", link)
        source_game_date = game_date_match.group(1) if game_date_match else ""
        pub_date = (item.findtext("pubDate", default="") or "").strip()
        if not title and not description:
            continue
        parsed = None
        if pub_date:
            try:
                parsed = parsedate_to_datetime(pub_date)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                parsed = None
        # The publisher's RSS currently embeds "posted ... PT" in the
        # description rather than pubDate. Parse that explicit timestamp.
        if parsed is None:
            match = re.search(
                r"posted\s+(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+)?([A-Za-z]{3}\s+\d{1,2},\s+\d{1,2}:\d{2}\s+[AP]M)\s+PT",
                description,
                re.IGNORECASE,
            )
            if match:
                try:
                    local_time = datetime.strptime(match.group(1), "%b %d, %I:%M %p")
                    local_time = local_time.replace(
                        year=datetime.now(timezone.utc).year,
                        tzinfo=ZoneInfo("America/Los_Angeles"),
                    )
                    parsed = local_time.astimezone(timezone.utc)
                except (TypeError, ValueError, OverflowError):
                    parsed = None
        published = parsed.astimezone(timezone.utc).isoformat() if parsed else ""
        combined = " — ".join(part for part in (title, description) if part)
        unofficial = bool(re.search(r"\bunofficial\b", combined, re.IGNORECASE))
        rows.append({
            "source": "Tip-Off Status public availability-change RSS",
            "source_url": link or URL,
            "feed_url": URL,
            "published_at_utc": published,
            "title": title,
            "player": player_name,
            "team": team_name,
            "status": status_text,
            "source_game_date": source_game_date,
            "details": description,
            "raw_text": combined,
            "source_class": "unofficial_secondary_note" if unofficial else "conference_report_change_unverified",
            "model_adjustment_applied": False,
        })
    return rows, {
        "source": URL,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "items_returned": len(rows),
        "items_with_player_team_identity": sum(bool(row["player"] and row["team"]) for row in rows),
    }

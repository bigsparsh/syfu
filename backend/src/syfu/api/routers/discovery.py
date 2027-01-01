"""Opt-in video discovery. Only the explicitly selected terms leave the workspace."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Annotated
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

from ddgs import DDGS
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import JSON, delete, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column

import syfu.core.db as database
from syfu.uploads import publication, uploads
from syfu.models.base import Base
from syfu.models.task import Interest, Youtube
from syfu.models.project import Project
from syfu.models.agenda import Agenda

router = APIRouter(prefix="/discovery")
pool = ThreadPoolExecutor(max_workers=3)


class Feed(Base):
    __tablename__ = "video_feed"
    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    revision: Mapped[int] = mapped_column(default=0)
    offset: Mapped[int] = mapped_column(default=0)
    picks: Mapped[list] = mapped_column(JSON, default=list)
    saved: Mapped[list] = mapped_column(JSON, default=list)
    hidden: Mapped[list] = mapped_column(JSON, default=list)


class Learning(Base):
    __tablename__ = "video_learning"
    id: Mapped[int] = mapped_column(primary_key=True)
    goals: Mapped[list] = mapped_column(JSON)
    ratings: Mapped[list] = mapped_column(JSON)


def learning(session):
    record = session.get(Learning, 1)
    if record is None:
        record = Learning(id=1, goals=[], ratings=[])
        session.add(record)
    return record


def available_goals(session):
    return [f"{kind} · {title}" for model, kind in [(Project, "Project"), (Agenda, "Agenda")]
            for title in session.scalars(select(model.title).distinct().order_by(model.title))]


class Settings(BaseModel):
    enabled: bool
    interests: list[str] = Field(max_length=12)
    channels: list[str] = Field(max_length=12)
    goals: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("interests", "channels")
    @classmethod
    def clean(cls, values):
        unique = {}
        for value in values:
            value = " ".join(value.split())
            if not value:
                continue
            if len(value) > 30:
                raise ValueError("Use up to 30 characters per entry")
            unique.setdefault(value.casefold(), value)
        return list(unique.values())


def get_feed(session):
    feed = session.get(Feed, 1)
    if feed is None:
        feed = Feed(id=1, enabled=False, revision=0, offset=0, picks=[], saved=[], hidden=[])
    return feed


def snapshot(session, feed):
    session.flush()
    profile = session.get(Learning, 1)
    options = available_goals(session)
    return dict(
        options=options, goals=[g for g in profile.goals if g in options] if profile else [],
        ratedCount=len(profile.ratings) if profile else 0,
        enabled=feed.enabled, configured=feed.revision > 0,
        interests=list(session.scalars(select(Interest.interestName).order_by(Interest.interestName))),
        channels=list(session.scalars(select(Youtube.channelName).order_by(Youtube.channelName))),
        picks=feed.picks, saved=feed.saved, hiddenCount=len(feed.hidden),
    )


@router.get("")
def read():
    with Session(database.db) as session:
        return snapshot(session, get_feed(session))


def writable(session):
    session.execute(text("BEGIN IMMEDIATE"))
    feed = get_feed(session)
    session.add(feed)
    return feed


@router.put("")
def configure(settings: Settings):
    if settings.enabled and not (settings.interests or settings.channels or settings.goals):
        raise HTTPException(422, "Add an interest or channel first.")
    with Session(database.db) as session, session.begin():
        feed = writable(session)
        if not set(settings.goals).issubset(available_goals(session)):
            raise HTTPException(409, "A goal changed. Reload your settings.")
        learning(session).goals = list(dict.fromkeys(settings.goals))
        session.execute(delete(Interest))
        session.execute(delete(Youtube))
        session.add_all(Interest(interestName=x) for x in settings.interests)
        session.add_all(Youtube(channelName=x) for x in settings.channels)
        feed.enabled = settings.enabled
        feed.revision += 1
        feed.picks = []
        feed.offset = 0
        return snapshot(session, feed)


def video_id(url):
    parts = urlsplit(url)
    if parts.scheme != "https":
        return None
    if parts.hostname == "youtu.be":
        key = parts.path[1:]
    elif parts.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com"} and parts.path == "/watch":
        key = parse_qs(parts.query).get("v", [""])[0]
    else:
        return None
    return key if re.fullmatch(r"[\w-]{11}", key, re.ASCII) else None


def youtube_rows(query):
    url = "https://www.youtube.com/results?" + urlencode({"search_query": query, "hl": "en"})
    with urlopen(url, timeout=7) as response:
        html = response.read(4_000_000).decode("utf-8", "replace")
    # Public results can change format or return a consent page.
    payload = html.partition("var ytInitialData = ")[2]
    if not payload:
        return []
    data, _ = json.JSONDecoder().raw_decode(payload)
    primary = data["contents"]["twoColumnSearchResultsRenderer"]["primaryContents"]
    rows = []
    for section in primary["sectionListRenderer"]["contents"]:
        for item in section.get("itemSectionRenderer", {}).get("contents", []):
            video = item.get("videoRenderer")
            if not video:
                continue
            rows.append({
                "content": "https://youtu.be/" + video.get("videoId", ""),
                "title": "".join(r.get("text", "") for r in video.get("title", {}).get("runs", [])),
                "uploader": "".join(r.get("text", "") for r in video.get("ownerText", {}).get("runs", [])),
                "duration": video.get("lengthText", {}).get("simpleText"),
                "published": video.get("publishedTimeText", {}).get("simpleText"),
            })
    return rows


# Leave room for duplicates, hidden items and non-YouTube provider results.
LIBRARY_LIMIT = 18


def search(query):
    try:
        videos = normalize(DDGS(timeout=6).videos(query, max_results=LIBRARY_LIMIT + 6), query)
        if videos:
            return videos
    except Exception:
        pass
    try:
        return normalize(youtube_rows(query), query)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def normalize(rows, query):
    videos = []
    for row in rows:
        try:
            key = video_id(str(row.get("content")))
            title = unescape(str(row.get("title") or "")).strip()
            if key and title:
                videos.append(dict(id=key, title=title[:180], reason=query,
                                   channel=str(row.get("uploader") or "")[:80],
                                   duration=str(row.get("duration") or "")[:12],
                                   **publication(row.get("published"))))
        except (ValueError, AttributeError):
            continue
    return videos


def rank(videos, channels, ratings, previous):
    favorites = {c.casefold().lstrip("@") for c in channels}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()

    def score(video):
        channel = video["channel"].casefold().lstrip("@")
        affinity = sum(r["weight"] * (
            2 * bool(channel and channel == r["channel"]) + (r["reason"] == video["reason"])
        ) for r in ratings)
        preferred = channel in favorites or bool(video.get("creator"))
        fresh = video.get("published", "") >= cutoff
        points = 4 * fresh + 3 * preferred + max(-6, min(6, affinity))
        return (not video.get("interest"), not video.get("latest"), video["id"] in previous, -points)

    newest = sorted(videos, key=lambda v: v.get("published", ""), reverse=True)
    ordered = sorted(newest, key=score)
    # Leave room for topic matches alongside direct channel uploads.
    direct = [v for v in ordered if v.get("creator") and not v.get("latest") and not v.get("interest")]
    return ([v for v in ordered if v not in direct[2:]] + direct[2:])[:LIBRARY_LIMIT]


def search_batch(interests, goals, channels, offset):
    def rotate(values):
        if not values:
            return []
        start = offset % len(values)
        return values[start:] + values[:start]

    interests, goals, channels = map(rotate, (interests, goals, channels))
    topics = interests + goals
    if not topics:
        return channels[:3]
    # Always give a standalone interest query the first search slot.
    mixed = [f"{name} {topics[i % len(topics)]}" for i, name in enumerate(channels)]
    queries = interests[:1] + goals[:1] + interests[1:2] + mixed + topics
    return list(dict.fromkeys(queries))[:3]


def mark_interest(item, interests):
    title = item.get("title", "").casefold()
    for topic in interests:
        if item["reason"].casefold() == topic.casefold() or re.search(
            r"(?<!\w)" + re.escape(topic.casefold()) + r"(?!\w)", title
        ):
            item["interest"] = topic
            break


@router.post("/refresh")
def refresh(
    topic: Annotated[list[str] | None, Query(max_length=24)] = None,
    channel: Annotated[list[str] | None, Query(max_length=12)] = None,
):
    with Session(database.db) as session:
        feed = get_feed(session)
        if not feed.enabled:
            raise HTTPException(403, "Enable video suggestions in Settings first.")
        state = snapshot(session, feed)
        revision, offset = feed.revision, feed.offset
    goals = [g.split(" · ", 1)[1] for g in state["goals"]]
    channels = state["channels"]
    chosen = list(dict.fromkeys(topic or []))
    creators = list(dict.fromkeys(channel or []))
    if not set(chosen).issubset(state["interests"] + goals) or not set(creators).issubset(channels):
        raise HTTPException(422, "Choose saved interests, learning goals or channels.")
    custom = bool(chosen or creators)
    if custom:
        batch = list(dict.fromkeys(chosen + creators))
        selected = creators
    else:
        batch = search_batch(state["interests"], goals, channels, offset)
        selected = (channels * 2)[offset % len(channels):][:min(3, len(channels))] if channels else []
    if not batch:
        raise HTTPException(422, "Add an interest or channel first.")
    checks = [pool.submit(uploads, name) for name in selected]
    groups = list(pool.map(search, batch))
    channel_rows = [job.result() for job in checks]
    with Session(database.db) as session, session.begin():
        feed = writable(session)
        if revision != feed.revision or not feed.enabled:
            raise HTTPException(409, "Preferences changed. Reload the page.")
        ratings = learning(session).ratings
        excluded = set(feed.hidden) | {v["id"] for v in feed.saved} | {r["id"] for r in ratings}
        previous = {v["id"] for v in feed.picks}
        candidates = {}
        for position in range(max(map(len, groups))):
            for group in groups:
                if position < len(group) and group[position]["id"] not in excluded:
                    item = group[position]
                    mark_interest(item, state["interests"])
                    prior = candidates.get(item["id"])
                    if prior is None or (item.get("interest") and not prior.get("interest")):
                        candidates[item["id"]] = item
        for rows in channel_rows:
            for item in rows:
                if item["id"] not in excluded:
                    existing = candidates.get(item["id"], {})
                    if existing.get("interest"):
                        item = {**item, "interest": existing["interest"], "reason": existing["reason"]}
                    else:
                        mark_interest(item, state["interests"])
                    candidates[item["id"]] = item
        if not custom:
            feed.offset += 1
        feed.revision += 1
        if candidates:
            feed.picks = rank(candidates.values(), channels, ratings, previous)
        result = snapshot(session, feed)
        if not candidates:
            result["notice"] = "No new videos found. Try another search or edit your interests."
        elif not all(channel_rows):
            result["notice"] = "Some channel uploads couldn’t be verified. Try the creator’s exact @handle."
        elif not all(groups):
            result["notice"] = "Some searches returned no videos."
        return result


@router.get("/history")
def history():
    """Only explicit SYFU ratings, newest first. Old ratings may lack metadata."""
    with Session(database.db) as session:
        profile = session.get(Learning, 1)
        return [
            dict(video=r.get("video") or dict(id=r["id"], title="Video " + r["id"],
                 duration="", channel=r["channel"], reason=r["reason"]),
                 useful=r["weight"] > 0, ratedAt=r.get("ratedAt"))
            for r in (profile.ratings if profile else [])
        ]


@router.post("/watch/{key}")
def watch(key: str, weight: int):
    if weight not in (-1, 1):
        raise HTTPException(422, "Choose useful or less like this.")
    with Session(database.db) as session, session.begin():
        feed = writable(session)
        item = find_video(feed, key)
        profile = learning(session)
        profile.ratings = [dict(id=key, weight=weight, reason=item["reason"],
                                video=item, ratedAt=datetime.now(timezone.utc).isoformat(),
                                channel=item["channel"].casefold().lstrip("@")), *profile.ratings[:199]]
        feed.picks = [v for v in feed.picks if v["id"] != key]
        feed.saved = [v for v in feed.saved if v["id"] != key]
        feed.revision += 1
        session.flush()
        return snapshot(session, feed)


def find_video(feed, key):
    for item in feed.picks + feed.saved:
        if item["id"] == key and re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
            return item
    raise HTTPException(404, "Video unavailable. Refresh your list.")


@router.post("/reset/ratings")
def reset_ratings():
    with Session(database.db) as session, session.begin():
        feed = writable(session)
        learning(session).ratings = []
        feed.revision += 1
        session.flush()
        return snapshot(session, feed)


@router.post("/{action}/{key}")
def feedback(action: str, key: str):
    with Session(database.db) as session, session.begin():
        feed = writable(session)
        if action == "reset" and key == "hidden":
            feed.hidden = []
        elif action == "remove":
            feed.saved = [v for v in feed.saved if v["id"] != key]
        elif action in {"save", "hide"}:
            item = next((v for v in feed.picks if v["id"] == key), None)
            if not item:
                raise HTTPException(404, "Video unavailable. Reload the page.")
            feed.picks = [v for v in feed.picks if v["id"] != key]
            if action == "save":
                feed.saved = [item, *feed.saved]
            else:
                feed.hidden = [key, *feed.hidden[:499]]
        else:
            raise HTTPException(404, "Unknown action")
        feed.revision += 1
        return snapshot(session, feed)

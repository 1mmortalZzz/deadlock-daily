#!/usr/bin/env python3
"""Collect one daily demand snapshot for demand/.

Later daily jobs can run:

    python3 demand/scripts/collect.py --date 2026-12-23

That writes demand/data/2026-12-23.json and updates demand/data/index.json.
The static page reads those files; no rebuild of HTML is required.

This script never posts to Reddit or Steam. It only reads public pages
and local historical dumps already in the repo.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMAND = Path(__file__).resolve().parents[1]
DATA = DEMAND / "data"
UA = "deadlock-daily-demand/1.0 (public snapshot; contact via GitHub repo)"

SUBREDDITS = ["DeadlockTheGame", "DeadlockGame", "okbuddylash"]
STEAM_FORUM = "https://steamcommunity.com/app/1422450/discussions/"
STEAM_APP = "1422450"

COMPETITOR_RE = re.compile(
    r"statlocker|statloker|stat locker|tracklock|track lock|"
    r"deadlocktracker|deadlock tracker|deadlocklabs|deadlock labs|"
    r"pogpog|at baba'?s?|atbabas|lockbuilds|tracker\.gg|deadlock-api|"
    r"deadlock api|dlfrenemies|upforge",
    re.I,
)
TOOL_DEMAND_RE = re.compile(
    r"("
    r"stat tracking|stats? tracker|stat tracker|tracking website|"
    r"is there (a |any )?(site|app|tool|tracker|website)|"
    r"any (site|app|tool|tracker|website).{0,40}(stat|track|history)|"
    r"(site|app|tool|website|tracker).{0,30}(stat|match history|mmr)|"
    r"where (can|do) i (see|check|find|look).{0,40}(stat|history|mmr|kda)|"
    r"how (do|can|to) i (see|check|track|look).{0,40}(stat|history|mmr|kda)|"
    r"match history|in[- ]game stats|stats? bugged|"
    r"\bdeadlock api\b|\bapi\b.{0,20}(stat|match)|"
    r"mods? that show stats|made a mod for (it|win)|"
    r"calculate my winrate|check my (stats|match|history|profile)|"
    r"profile stats|player tracker"
    r")",
    re.I,
)
FALSE_RE = re.compile(
    r"soundtrack|holiday tracks|internal history|tracks your hits|"
    r"abilities, stats|gun, and stats|base stats should|"
    r"yoshi tracker|fake.? stat|bullet resist",
    re.I,
)
INVITE_RE = re.compile(r"invite|auto[- ]?invite|add me on steam", re.I)
STEAM_DEMAND_RE = re.compile(
    r"("
    r"statlocker|statloker|tracklock|match history|player tracker|"
    r"stats? tracker|stat tracker|deadlock api|third[- ]party|"
    r"is there (an? |any )?(api|site|app|tool|tracker)|"
    r"sites? that provide stat"
    r")",
    re.I,
)
STEAM_FALSE_RE = re.compile(
    r"vulkan api|steam overlay|overlayed|rx580|game crash|"
    r"voting tracker|bridge buff|character.?s invested stats|"
    r"headshot tracker|damage tracker|patch notes|/api/noticia",
    re.I,
)
BRAND_RE = re.compile(r"pogpog|lock\.pogpog\.gg", re.I)


def http_get(url: str, timeout: int = 25) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    last = (0, "")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace") if e.fp else ""
            last = (e.code, body)
            if e.code == 429 and attempt < 3:
                time.sleep(2.5 * (attempt + 1))
                continue
            return last
        except Exception as e:
            last = (0, str(e))
            if attempt < 3:
                time.sleep(1.5 * (attempt + 1))
                continue
            return last
    return last


def strip_tags(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def iso_from_unix(ts) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def demand_match(text: str) -> dict | None:
    blob = text or ""
    if FALSE_RE.search(blob) and not COMPETITOR_RE.search(blob):
        return None
    keywords = []
    kind = None
    for m in COMPETITOR_RE.finditer(blob):
        keywords.append(m.group(0).lower())
        kind = "competitor"
    for m in TOOL_DEMAND_RE.finditer(blob):
        keywords.append(m.group(0).lower())
        kind = kind or "data_tool_demand"
    if not keywords:
        return None
    # de-dupe, keep order
    seen = []
    for k in keywords:
        if k not in seen:
            seen.append(k)
    reason = "竞品提及" if kind == "competitor" and not TOOL_DEMAND_RE.search(blob) else "数据/战绩工具需求"
    if kind == "competitor" and TOOL_DEMAND_RE.search(blob):
        reason = "数据/战绩工具需求 · 竞品提及"
    return {"demand_type": reason, "keywords": seen[:8], "kind": kind}


def steam_match(title: str, snippet: str = "") -> dict | None:
    blob = f"{title}\n{snippet}"
    if INVITE_RE.search(title or ""):
        return None
    if STEAM_FALSE_RE.search(blob) and not COMPETITOR_RE.search(blob) and "match history" not in blob.lower():
        return None
    hit = demand_match(blob)
    if hit:
        # Bare "stat"/"stats" in a Valve suggestion is not enough.
        kws = [k.lower() for k in hit["keywords"]]
        weak = all(
            k in {"stat", "stats", "winrate", "win rate", "mmr", "kda", "overlay", "tracker", "leaderboard", "api"}
            or k.startswith("stat")
            for k in kws
        )
        strong = re.search(
            r"statlocker|tracklock|match history|player tracker|stats? tracker|"
            r"deadlock api|third[- ]party|is there|site|website|app|tool",
            blob,
            re.I,
        )
        if weak and not strong and not COMPETITOR_RE.search(blob):
            return None
        kws_l = [k.lower() for k in hit["keywords"]]
        if kws_l and all("pogpog" in k for k in kws_l) and not demand_match(title):
            return None
        return hit
    kws = []
    for m in STEAM_DEMAND_RE.finditer(blob):
        kws.append(m.group(0).lower())
    if not kws:
        return None
    seen = []
    for k in kws:
        if k not in seen:
            seen.append(k)
    kind = "competitor" if COMPETITOR_RE.search(blob) else "data_tool_demand"
    reason = "竞品提及" if kind == "competitor" else "数据/战绩工具需求"
    if kind == "competitor" and TOOL_DEMAND_RE.search(blob):
        reason = "数据/战绩工具需求 · 竞品提及"
    return {"demand_type": reason, "keywords": seen[:8], "kind": kind}


def reddit_reply(post: dict) -> str:
    title = post.get("title") or ""
    sub = post.get("subreddit") or ""
    kws = " ".join(post.get("keywords") or []).lower()
    if "statlocker" in kws or "stat locker" in kws or "tracklock" in kws:
        text = (
            "Yeah a lot of trackers miss games unless someone uploads them. "
            "If a match is missing, grabbing the match ID from the in-game history "
            "and checking the full scoreboard there is usually more reliable than "
            "trusting the summary card."
        )
    elif "match history" in kws or "history" in title.lower():
        text = (
            "The in-game history is pretty thin once a match drops off the list. "
            "If you still have the match ID from the post-game screen, you can pull "
            "KDA, souls, and the item timeline from that instead of relying on the short list."
        )
    elif "api" in kws:
        text = (
            "Valve still keeps the public match API pretty locked down, so most tools "
            "only see games that got uploaded. If you need a specific match, the ID from "
            "the client is the piece that actually matters."
        )
    elif "winrate" in kws or "win rate" in kws:
        text = (
            "One match or a short streak swings displayed winrate a lot, especially on a "
            "single hero. I usually look at the last few dozen games and the actual "
            "scoreboard, not just the percentage on the profile."
        )
    elif "stats" in kws or "stat" in kws:
        text = (
            "In-game stats skip a lot of the useful breakdown. If the post-game screen "
            "still has the match, the ID is enough to look at damage, souls, and items "
            "without guessing from the summary."
        )
    else:
        text = (
            "If you're trying to check what actually happened in a game, the match ID "
            "from the client is the useful part. The default history view drops a lot "
            "of the detail after a bit."
        )
    if sub == "okbuddylash":
        text = "real. " + text[0].lower() + text[1:]
    # Safety: Reddit drafts must stay brand-free.
    if BRAND_RE.search(text):
        raise RuntimeError("Reddit reply contained a brand string")
    return text


def steam_reply(post: dict) -> str:
    title = (post.get("title") or "").lower()
    kws = " ".join(post.get("keywords") or []).lower()
    snippet = (post.get("snippet") or "").lower()
    blob = f"{title} {kws} {snippet}"
    if "statlocker" in blob or "tracklock" in blob:
        if re.search(r"miss|missing|not show|upload|bugged|wrong", blob):
            return (
                "If Statlocker/Tracklock is missing games, that's usually the upload gap, "
                "not just your account. I use PogPog for the same lookup: "
                "https://lock.pogpog.gg — paste the Steam ID and it keeps match history, "
                "hero stats, and the per-match breakdown in the browser."
            )
        return (
            "People usually check this on a stats site rather than guessing from one match. "
            "I use PogPog for the same lookup: https://lock.pogpog.gg — match history and "
            "hero winrates in the browser, free to open."
        )
    if "match history" in blob or "history" in blob:
        return (
            "Yeah the in-game history drops matches way too easily. If you still have "
            "the match ID, PogPog keeps the full game: https://lock.pogpog.gg — KDA, "
            "damage, souls, items. Free, no extra client."
        )
    if "tracker" in blob or "overlay" in blob or "api" in blob:
        return (
            "If you're looking for a tracker rather than building one, PogPog already "
            "covers match history and hero/item stats in the browser: "
            "https://lock.pogpog.gg — no login wall for a basic lookup."
        )
    if "winrate" in blob or "win rate" in blob or "mmr" in blob:
        return (
            "If you want to see whether the winrate is actually stuck or just a short "
            "streak, PogPog breaks it down over recent games: https://lock.pogpog.gg — "
            "match history plus hero stats, free to check."
        )
    return (
        "For checking your own games after the fact, I use PogPog: "
        "https://lock.pogpog.gg — match history, hero stats, and the per-match "
        "breakdown without installing anything."
    )


def parse_steam_topics(raw: str) -> list[dict]:
    topics = []
    for m in re.finditer(
        r'<div[^>]*class="forum_topic[^"]*"[^>]*data-gidforumtopic="(\d+)"[^>]*>',
        raw,
    ):
        gid = m.group(1)
        start = m.start()
        nxt = re.search(r'class="forum_topic(?:\s|")', raw[m.end() :])
        chunk = raw[start : (m.end() + nxt.start()) if nxt else start + 12000]
        href = re.search(
            rf'href="(https://steamcommunity.com/app/{STEAM_APP}/discussions/0/{gid}/)"',
            chunk,
        )
        name = re.search(
            r'<div class="forum_topic_name[^"]*">\s*(.*?)\s*</div>',
            chunk,
            re.S,
        )
        op = re.search(r'<div class="forum_topic_op">\s*(.*?)\s*</div>', chunk, re.S)
        replies = re.search(
            r'forum_topic_reply_count">\s*(?:<img[^>]*>)?\s*([\d,]+)',
            chunk,
        )
        last = re.search(
            r'forum_topic_lastpost"[^>]*title="([^"]+)"[^>]*data-timestamp="(\d+)"',
            chunk,
        )
        tooltip = html.unescape(chunk)
        posted = re.search(
            r"Posted by:\s*(?:<span[^>]*>)?([^,<]+)(?:</span>)?,\s*(?:<span[^>]*>)?([^<]+)",
            tooltip,
        )
        title = strip_tags(name.group(1) if name else "")
        author = strip_tags(op.group(1) if op else "") or (
            posted.group(1).strip() if posted else None
        )
        reply_n = None
        if replies:
            reply_n = int(replies.group(1).replace(",", ""))
        topics.append(
            {
                "id": gid,
                "url": href.group(1)
                if href
                else f"https://steamcommunity.com/app/{STEAM_APP}/discussions/0/{gid}/",
                "title": title,
                "author": author or None,
                "replies": reply_n,
                "last_active_label": last.group(1) if last else None,
                "last_active_utc": iso_from_unix(last.group(2)) if last else None,
                "posted_label": posted.group(2).strip() if posted else None,
            }
        )
    # de-dupe
    out, seen = [], set()
    for t in topics:
        if t["id"] in seen or not t["title"]:
            continue
        seen.add(t["id"])
        out.append(t)
    return out


def fetch_steam_thread(url: str) -> dict:
    code, raw = http_get(url)
    info = {"fetch_status": code}
    if code != 200:
        return info
    op_author = re.search(r'class="hoverunderline forum_op_author[^"]*"[^>]*>\s*([^<]+)', raw)
    ts = re.search(
        r'forum_op_header.*?commentthread_comment_timestamp"[^>]*title="([^"]+)"[^>]*data-timestamp="(\d+)"',
        raw,
        re.S,
    )
    content = re.search(r'id="forum_op_content_\d+"[^>]*>(.*?)</div>', raw, re.S)
    topic = re.search(r'id="forum_op_topic_\d+"[^>]*>(.*?)</div>', raw, re.S)
    info.update(
        {
            "author": strip_tags(op_author.group(1)) if op_author else None,
            "posted_label": ts.group(1) if ts else None,
            "posted_utc": iso_from_unix(ts.group(2)) if ts else None,
            "snippet": strip_tags(content.group(1))[:500] if content else "",
            "title": strip_tags(topic.group(1)) if topic else None,
        }
    )
    return info


def scan_steam_live() -> dict:
    notes = []
    listing_urls = [STEAM_FORUM] + [
        f"https://steamcommunity.com/app/{STEAM_APP}/discussions/0/?fp={n}"
        for n in range(2, 16)
    ]
    search_terms = [
        "stats",
        "tracker",
        "statlocker",
        "tracklock",
        "match history",
        "winrate",
        "overlay",
        "leaderboard",
        "api",
    ]
    search_urls = [
        "https://steamcommunity.com/app/"
        + STEAM_APP
        + "/discussions/search/?q="
        + urllib.parse.quote(q)
        for q in search_terms
    ]
    found = {}
    scanned = 0
    search_ids = set()
    for url in listing_urls:
        code, raw = http_get(url)
        time.sleep(0.6)
        if code != 200:
            notes.append(f"Steam fetch failed ({code}): {url}")
            continue
        topics = parse_steam_topics(raw)
        scanned += len(topics)
        for t in topics:
            found[t["id"]] = t
    for url in search_urls:
        code, raw = http_get(url)
        time.sleep(0.6)
        if code != 200:
            notes.append(f"Steam search failed ({code}): {url}")
            continue
        topics = parse_steam_topics(raw)
        scanned += len(topics)
        for t in topics:
            found[t["id"]] = t
            search_ids.add(t["id"])
    for report in sorted(ROOT.glob("deadlock_report_2026-12-*.html"))[-8:]:
        html_text = report.read_text(encoding="utf-8", errors="replace")
        for gid in re.findall(
            r"https://steamcommunity.com/app/1422450/discussions/0/(\d+)/", html_text
        ):
            if gid not in found:
                found[gid] = {
                    "id": gid,
                    "url": f"https://steamcommunity.com/app/{STEAM_APP}/discussions/0/{gid}/",
                    "title": "",
                    "author": None,
                    "replies": None,
                    "last_active_label": None,
                    "last_active_utc": None,
                    "posted_label": None,
                }
    fetch_ok = scanned > 0
    candidates = []
    for t in found.values():
        if INVITE_RE.search(t["title"] or ""):
            continue
        # Search is often rate-limited, so inspect recent non-invite threads.
        candidates.append(t)
    posts = []
    for t in candidates:
        detail = fetch_steam_thread(t["url"])
        time.sleep(0.8)
        snippet = detail.get("snippet") or ""
        title = detail.get("title") or t["title"]
        matched = steam_match(title, snippet)
        if not matched:
            continue
        post = {
            "id": t["id"],
            "source": "steam",
            "source_label": "Steam 综合讨论",
            "title": title,
            "url": t["url"],
            "author": detail.get("author") or t.get("author"),
            "replies": t.get("replies"),
            "posted_utc": detail.get("posted_utc"),
            "posted_label": detail.get("posted_label") or t.get("posted_label"),
            "last_active_utc": t.get("last_active_utc"),
            "last_active_label": t.get("last_active_label"),
            "snippet": snippet,
            "demand_type": matched["demand_type"],
            "keywords": matched["keywords"],
            "data_origin": "live_steam_scan",
        }
        post["suggested_reply"] = steam_reply(post)
        posts.append(post)
    posts.sort(key=lambda p: p.get("last_active_utc") or p.get("posted_utc") or "", reverse=True)
    return {
        "ok": fetch_ok,
        "scanned_topics": scanned,
        "unique_topics": len(found),
        "posts": posts,
        "notes": notes,
    }


def load_reddit_raw(date: str) -> list[dict]:
    path = ROOT / f"reddit_raw_{date}.json"
    if not path.exists():
        return []
    raw = path.read_bytes()
    if not raw.strip():
        return []
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def reddit_posts_from_raw(date: str) -> list[dict]:
    posts = []
    for item in load_reddit_raw(date):
        title = item.get("title") or ""
        matched = demand_match(title)
        if not matched:
            continue
        post = {
            "id": item.get("id"),
            "source": "reddit",
            "subreddit": "DeadlockTheGame",
            "source_label": "r/DeadlockTheGame",
            "title": title,
            "url": (
                "https://www.reddit.com" + item["permalink"]
                if str(item.get("permalink") or "").startswith("/")
                else item.get("permalink")
            ),
            "author": item.get("author"),
            "score": item.get("score", item.get("ups")),
            "num_comments": item.get("num_comments"),
            "posted_utc": iso_from_unix(item.get("created_utc")),
            "snippet": "",
            "demand_type": matched["demand_type"],
            "keywords": matched["keywords"],
            "data_origin": "reddit_raw_snapshot",
            "incomplete": True,
            "incomplete_note": "来自当日 r/DeadlockTheGame 热帖标题快照，无正文。",
        }
        post["suggested_reply"] = reddit_reply(post)
        posts.append(post)
    return posts


def extract_steam_from_report(date: str) -> list[dict]:
    path = ROOT / f"deadlock_report_{date}.html"
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8", errors="replace")
    posts = []
    # Later compact cards
    for m in re.finditer(
        r'<div class="sk-t"><a href="(https://steamcommunity.com/app/1422450/discussions/0/\d+/)"[^>]*>(.*?)</a></div>'
        r'(.*?)(?=<div class="sk-line">|<div class="card">|$)',
        raw,
        re.S,
    ):
        url, title, rest = m.group(1), strip_tags(m.group(2)), m.group(3)
        snippet_m = re.search(r'<div class="sk-snip">(.*?)</div>', rest, re.S)
        snippet = strip_tags(snippet_m.group(1)) if snippet_m else ""
        author_m = re.search(r"👤\s*([^<]+)", rest)
        replies_m = re.search(r"💬\s*<b>(\d+)</b>", rest)
        time_m = re.search(r"🕒\s*([^<]+)", rest)
        posts.append(
            _steam_extracted_post(
                url, title, snippet, author_m, replies_m, time_m, date
            )
        )
    # Earlier detailed cards
    if not posts:
        for m in re.finditer(
            r'<a href="(https://steamcommunity.com/app/1422450/discussions/0/\d+/)"[^>]*class="sk-title">(.*?)</a>'
            r'(.*?)(?=<div class="sk-row"|<div class="separator"|$)',
            raw,
            re.S,
        ):
            url, title, rest = m.group(1), strip_tags(m.group(2)), m.group(3)
            snippet_m = re.search(r'<div class="sk-snippet">(.*?)</div>', rest, re.S)
            snippet = strip_tags(snippet_m.group(1)) if snippet_m else ""
            author_m = re.search(r"👤\s*([^<]+)", rest)
            replies_m = re.search(r"💬\s*<b>(\d+)</b>", rest)
            time_m = re.search(r"📅\s*发帖\s*([^<]+)", rest)
            posts.append(
                _steam_extracted_post(
                    url, title, snippet, author_m, replies_m, time_m, date
                )
            )
    # de-dupe + demand filter
    out, seen = [], set()
    for p in posts:
        if not p or p["url"] in seen:
            continue
        seen.add(p["url"])
        matched = steam_match(p["title"], p.get("snippet") or "")
        if not matched:
            continue
        p["demand_type"] = matched["demand_type"]
        p["keywords"] = matched["keywords"]
        p["suggested_reply"] = steam_reply(p)
        out.append(p)
    return out


def _steam_extracted_post(url, title, snippet, author_m, replies_m, time_m, date):
    gid = re.search(r"/discussions/0/(\d+)/", url)
    return {
        "id": gid.group(1) if gid else url,
        "source": "steam",
        "source_label": "Steam 综合讨论",
        "title": title,
        "url": url,
        "author": author_m.group(1).strip() if author_m else None,
        "replies": int(replies_m.group(1)) if replies_m else None,
        "posted_label": time_m.group(1).strip() if time_m else None,
        "posted_utc": None,
        "snippet": snippet,
        "data_origin": "extracted_from_old_report",
        "incomplete": True,
        "incomplete_note": f"从旧日报 deadlock_report_{date}.html 提取，字段可能不全。",
        "report_date": date,
    }


def try_reddit_live() -> dict:
    results = {}
    notes = []
    any_ok = False
    for sub in SUBREDDITS:
        url = f"https://www.reddit.com/r/{sub}/new.json?limit=50"
        code, body = http_get(url)
        entry = {"subreddit": sub, "url": url, "http_status": code, "ok": False, "posts": []}
        if code == 200:
            try:
                payload = json.loads(body)
                children = payload.get("data", {}).get("children", [])
                for child in children:
                    d = child.get("data") or {}
                    title = d.get("title") or ""
                    selftext = d.get("selftext") or ""
                    matched = demand_match(f"{title}\n{selftext}")
                    if not matched:
                        continue
                    post = {
                        "id": d.get("id"),
                        "source": "reddit",
                        "subreddit": sub,
                        "source_label": f"r/{sub}",
                        "title": title,
                        "url": "https://www.reddit.com" + (d.get("permalink") or ""),
                        "author": ("/u/" + d["author"]) if d.get("author") else None,
                        "score": d.get("score"),
                        "num_comments": d.get("num_comments"),
                        "posted_utc": iso_from_unix(d.get("created_utc")),
                        "snippet": (selftext or "")[:400],
                        "demand_type": matched["demand_type"],
                        "keywords": matched["keywords"],
                        "data_origin": "live_reddit_json",
                    }
                    post["suggested_reply"] = reddit_reply(post)
                    entry["posts"].append(post)
                entry["ok"] = True
                any_ok = True
            except json.JSONDecodeError:
                notes.append(f"r/{sub} JSON 无法解析（HTTP {code}）")
        else:
            notes.append(f"r/{sub} 公开抓取失败（HTTP {code}）")
        results[sub] = entry
        time.sleep(0.4)
    # Secondary public archives
    if not any_ok:
        for archive_name, archive_url in [
            (
                "arctic-shift",
                "https://arctic-shift.photon-reddit.com/api/posts/search?subreddit=DeadlockTheGame&limit=5",
            ),
            (
                "pullpush",
                "https://api.pullpush.io/reddit/search/submission/?subreddit=DeadlockTheGame&size=5",
            ),
        ]:
            code, body = http_get(archive_url)
            notes.append(f"{archive_name} HTTP {code}")
    return {"ok": any_ok, "by_subreddit": results, "notes": notes}


def day_record(date: str, live_steam: dict | None, live_reddit: dict | None, is_latest: bool) -> dict:
    reddit_posts = []
    steam_posts = []
    notes = []
    rec_fallback = None
    sources = {
        "reddit": {},
        "steam": {},
    }

    raw_posts = reddit_posts_from_raw(date)
    if raw_posts or (ROOT / f"reddit_raw_{date}.json").exists():
        reddit_posts.extend(raw_posts)
        sources["reddit"]["DeadlockTheGame"] = {
            "status": "historical_snapshot",
            "origin": f"reddit_raw_{date}.json",
            "note": "仓库内 r/DeadlockTheGame 热帖标题快照，仅标题匹配。",
        }
    else:
        sources["reddit"]["DeadlockTheGame"] = {
            "status": "missing",
            "note": "当日无 reddit_raw 快照。",
        }

    for sub in ["DeadlockGame", "okbuddylash"]:
        sources["reddit"][sub] = {
            "status": "unavailable",
            "note": f"仓库无 r/{sub} 历史快照，且本次未能公开抓取。",
        }

    extracted = extract_steam_from_report(date)
    if extracted:
        steam_posts.extend(extracted)
        sources["steam"] = {
            "status": "extracted_from_old_report",
            "origin": f"deadlock_report_{date}.html",
            "note": "从旧日报 Steam 讨论卡片提取，并按数据/战绩工具需求重新筛选。字段可能不全。",
        }
    elif (ROOT / f"deadlock_report_{date}.html").exists():
        sources["steam"] = {
            "status": "extracted_from_old_report",
            "origin": f"deadlock_report_{date}.html",
            "note": "旧日报已检查，当日无符合数据工具需求的 Steam 帖。",
        }

    if is_latest and live_reddit is not None:
        sources["reddit_live"] = {
            "ok": live_reddit.get("ok"),
            "notes": live_reddit.get("notes") or [],
        }
        if live_reddit.get("ok"):
            reddit_posts = []
            for sub, entry in live_reddit["by_subreddit"].items():
                reddit_posts.extend(entry.get("posts") or [])
                sources["reddit"][sub] = {
                    "status": "live",
                    "http_status": entry.get("http_status"),
                    "note": "公开 Reddit JSON。",
                }
        else:
            notes.append(
                "Reddit 公开抓取失败（JSON/RSS 403 或 404，arctic-shift 与 pullpush 亦不可用）。"
                "未编造帖子。请用日期筛选查看最近一次真实历史快照。"
            )
            notes.extend(live_reddit.get("notes") or [])
            fallback_date = None
            fallback_posts = []
            for hist in historical_dates():
                if not (ROOT / f"reddit_raw_{hist}.json").exists():
                    continue
                if fallback_date is None:
                    fallback_date = hist
                hits = reddit_posts_from_raw(hist)
                if hits:
                    fallback_date = hist
                    fallback_posts = hits
                    break
            rec_fallback = {
                "date": fallback_date,
                "posts": fallback_posts,
                "note": (
                    f"实时 Reddit 不可用。下列需求帖来自仓库快照 reddit_raw_{fallback_date}.json，"
                    "不是当天新抓取。"
                    if fallback_date
                    else "没有可用的 Reddit 历史快照。"
                ),
            }

    if is_latest and live_steam is not None:
        if live_steam.get("ok"):
            steam_posts = live_steam.get("posts") or []
            sources["steam"] = {
                "status": "live_steam_scan",
                "scanned_topics": live_steam.get("scanned_topics"),
                "unique_topics": live_steam.get("unique_topics"),
                "note": "2026-12-22 公开抓取 Steam Deadlock 综合讨论列表与关键词搜索。",
            }
        else:
            notes.append("Steam 讨论区公开抓取失败。")
            notes.extend(live_steam.get("notes") or [])
        if live_steam.get("ok") and not steam_posts:
            extracted_latest = extract_steam_from_report("2026-12-19")
            if extracted_latest:
                steam_posts = extracted_latest
                sources["steam"] = {
                    "status": "extracted_from_old_report",
                    "origin": "deadlock_report_2026-12-19.html",
                    "note": "当日实时扫描未得到可保留的需求帖，改用最近旧日报中的 Steam 卡片，并标记为提取数据。",
                }
                notes.append(sources["steam"]["note"])
        elif not live_steam.get("ok"):
            extracted_latest = extract_steam_from_report("2026-12-19")
            if extracted_latest:
                steam_posts = extracted_latest
                sources["steam"] = {
                    "status": "extracted_from_old_report",
                    "origin": "deadlock_report_2026-12-19.html",
                    "note": "实时 Steam 抓取失败，改用最近旧日报中的 Steam 卡片，并标记为提取数据。",
                }

    # Validate Reddit replies
    check_posts = list(reddit_posts)
    if rec_fallback:
        check_posts.extend(rec_fallback.get("posts") or [])
    for p in check_posts:
        reply = p.get("suggested_reply") or ""
        if BRAND_RE.search(reply):
            raise RuntimeError(f"Brand leak in Reddit reply for {p.get('url')}")

    reddit_block = {
        "label": "Reddit 数据需求",
        "posts": reddit_posts,
    }
    if rec_fallback:
        reddit_block["fallback"] = rec_fallback

    return {
        "date": date,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "timezone_note": "日期筛选按日报日期；帖内时间保留原始来源时区或 UTC。",
        "subreddits": [f"r/{s}" for s in SUBREDDITS],
        "notes": notes,
        "sources": sources,
        "reddit": reddit_block,
        "steam": {
            "label": "Steam 综合讨论",
            "forum_url": STEAM_FORUM,
            "posts": steam_posts,
        },
    }


def write_index(dates: list[str], latest: str, extra: dict) -> None:
    payload = {
        "latest": latest,
        "dates": dates,
        "subreddits": [f"r/{s}" for s in SUBREDDITS],
        "steam_forum": STEAM_FORUM,
        "format": {
            "day_file": "data/YYYY-MM-DD.json",
            "required_day_keys": ["date", "reddit", "steam", "sources"],
            "post_keys": [
                "source_label",
                "title",
                "url",
                "posted_utc",
                "demand_type",
                "keywords",
                "suggested_reply",
            ],
        },
        **extra,
    }
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "index.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def historical_dates() -> list[str]:
    dates = set()
    for p in ROOT.glob("reddit_raw_*.json"):
        dates.add(p.stem.replace("reddit_raw_", ""))
    for p in ROOT.glob("deadlock_report_????-??-??.html"):
        dates.add(p.stem.replace("deadlock_report_", ""))
    return sorted(dates, reverse=True)


def build_all(latest: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    print("Trying live Reddit…")
    live_reddit = try_reddit_live()
    print("Reddit live ok:", live_reddit["ok"], live_reddit["notes"][:6])
    print("Scanning live Steam…")
    live_steam = scan_steam_live()
    print(
        "Steam live ok:",
        live_steam["ok"],
        "unique",
        live_steam["unique_topics"],
        "matched",
        len(live_steam["posts"]),
    )

    dates = historical_dates()
    if latest not in dates:
        dates = [latest] + dates

    extra = {
        "reddit_live_ok": live_reddit["ok"],
        "steam_live_ok": live_steam["ok"],
        "collection_notes": (live_reddit.get("notes") or []) + (live_steam.get("notes") or []),
        "latest_reddit_historical_date": next(
            (d for d in historical_dates() if (ROOT / f"reddit_raw_{d}.json").exists()),
            None,
        ),
    }

    for date in dates:
        rec = day_record(
            date,
            live_steam=live_steam if date == latest else None,
            live_reddit=live_reddit if date == latest else None,
            is_latest=(date == latest),
        )
        (DATA / f"{date}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            date,
            "reddit",
            len(rec["reddit"]["posts"]),
            "steam",
            len(rec["steam"]["posts"]),
        )

    write_index(dates, latest, extra)
    print("Wrote", DATA / "index.json")


def collect_one(date: str) -> None:
    """Collect a single new day from live public sources and local dumps."""
    live_reddit = try_reddit_live()
    live_steam = scan_steam_live()
    rec = day_record(date, live_steam=live_steam, live_reddit=live_reddit, is_latest=True)
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / f"{date}.json").write_text(
        json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    index_path = DATA / "index.json"
    if index_path.exists():
        index = json.loads(index_path.read_text(encoding="utf-8"))
    else:
        index = {"dates": []}
    dates = [date] + [d for d in index.get("dates", []) if d != date]
    write_index(
        dates,
        date,
        {
            "reddit_live_ok": live_reddit["ok"],
            "steam_live_ok": live_steam["ok"],
            "collection_notes": (live_reddit.get("notes") or [])
            + (live_steam.get("notes") or []),
        },
    )
    print("Wrote", DATA / f"{date}.json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect demand daily JSON")
    parser.add_argument("--date", help="Collect one day (YYYY-MM-DD) from live sources")
    parser.add_argument(
        "--build-all",
        action="store_true",
        help="Build historical days from repo dumps plus a live latest day",
    )
    parser.add_argument("--latest", default="2026-12-22")
    args = parser.parse_args()
    if args.build_all:
        build_all(args.latest)
    elif args.date:
        collect_one(args.date)
    else:
        parser.error("Use --build-all or --date YYYY-MM-DD")


if __name__ == "__main__":
    main()

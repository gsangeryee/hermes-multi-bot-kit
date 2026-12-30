#!/usr/bin/env python3
"""Fetch the configured X list and bilingual search signals via OpenCLI."""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import math
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from brief_web import DROP, write

DEFAULT_LIST_ID = os.getenv("AI_BRIEF_X_LIST_ID", "")
DEFAULT_LIST_NAME = os.getenv("AI_BRIEF_X_LIST_NAME", "Watchlist")
DEFAULT_OUT_DIR = DROP

DEFAULT_QUERIES = [
    "Hermes Agent",
    "OpenClaw",
    "Grok Bot",
    '"open source" AI model release',
    '"AI Agent" launch OR release',
    "Codex OR Gemini update",
    "local AI OR 本機模型",
    '"API" aggregator OR 聚合器 OR 免费额度',
    "AI 工具 开源",
    "DeepSeek OR Qwen OR Ling 开源 OR release",
]

DEADLINE = None
OPENCLI_BIN = shutil.which("opencli") or "opencli"
TWITTER_BIN = shutil.which("twitter")

def parse_x_datetime(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    try:
        try:
            parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            parsed = email.utils.parsedate_to_datetime(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def parse_int(val: Any) -> int:
    if val is None or val == "":
        return 0
    if isinstance(val, (int, float)):
        return int(val)
    try:
        return int(str(val).replace(",", "").strip())
    except ValueError:
        return 0


def compute_engagement(likes: int, retweets: int, replies: int, views: int) -> float:
    return round(likes * 1.0 + retweets * 3.0 + replies * 2.0 + math.log10(max(views, 0) + 1) * 2.0, 2)


def extract_json_payload(stdout: str) -> list[dict[str, Any]]:
    text = stdout.strip()
    if not text:
        return []
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"No JSON array found in output: {text[:240]!r}")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, list):
        raise ValueError("Expected JSON list of tweets")
    return [item for item in data if isinstance(item, dict)]


def run_json_cmd(cmd: list[str], timeout: int = 120) -> tuple[list[dict[str, Any]], str | None]:
    if DEADLINE is not None:
        timeout = min(timeout, DEADLINE - time.monotonic())
        if timeout < 1:
            return [], "collection budget exhausted"
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        return [], f"binary not found: {exc}"
    except subprocess.TimeoutExpired:
        return [], f"timeout after {timeout:.1f}s"

    if proc.returncode != 0:
        return [], f"OpenCLI exit {proc.returncode}"  # never persist command output

    try:
        return extract_json_payload(proc.stdout), None
    except (ValueError, TypeError):
        return [], "invalid OpenCLI JSON"


def normalize_post(item: dict[str, Any], source: str, cutoff_utc: dt.datetime) -> dict[str, Any]:
    created_raw = item.get("created_at")
    created_dt = parse_x_datetime(created_raw)
    in_window = (created_dt >= cutoff_utc) if created_dt else None
    post_id = str(item.get("id") or "")
    author = item.get("author") or item.get("username") or ""
    url = item.get("url") or (f"https://x.com/{author}/status/{post_id}" if author and post_id else "")

    likes = parse_int(item.get("likes"))
    retweets = parse_int(item.get("retweets"))
    replies = parse_int(item.get("replies"))
    views = parse_int(item.get("views"))

    return {
        "id": post_id,
        "author": author,
        "name": item.get("name") or "",
        "text": item.get("text") or "",
        "created_at": created_raw or "",
        "created_at_iso": created_dt.isoformat() if created_dt else None,
        "in_window": in_window,
        "likes": likes,
        "retweets": retweets,
        "replies": replies,
        "views": views,
        "engagement_score": compute_engagement(likes, retweets, replies, views),
        "url": url,
        "has_media": bool(item.get("has_media")),
        "quoted_tweet": item.get("quoted_tweet"),
        "sources": [source],
    }


def merge_post(index: dict[str, dict[str, Any]], post: dict[str, Any]) -> None:
    key = post["id"] or post["url"]
    if not key:
        return
    if key in index:
        existing = index[key]
        for src in post["sources"]:
            if src not in existing["sources"]:
                existing["sources"].append(src)
        for field in ("likes", "retweets", "replies", "views"):
            if post.get(field, 0) > existing.get(field, 0):
                existing[field] = post[field]
        existing["engagement_score"] = compute_engagement(
            existing["likes"], existing["retweets"], existing["replies"], existing["views"]
        )
    else:
        index[key] = post


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch X List & search posts via OpenCLI into dropfile JSON.")
    parser.add_argument("--list-id", default=DEFAULT_LIST_ID, help="X List numeric ID")
    parser.add_argument("--list-name", default=DEFAULT_LIST_NAME, help="X List label")
    parser.add_argument("--list-limit", type=int, default=200, help="Max tweets from list (paginated)")
    parser.add_argument("--search-limit", type=int, default=20, help="Max tweets per search query")
    parser.add_argument("--top-n", type=int, default=40, help="Number of top-by-engagement highlights")
    parser.add_argument("--hours", type=int, default=28, help="Lookback window in hours (with buffer)")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="Output dropfile directory")
    parser.add_argument("--query", action="append", help="Override search queries (repeatable)")
    parser.add_argument("--skip-search", action="store_true", help="Only fetch X List")
    parser.add_argument("--fallback-twitter-cli", action="store_true", help="Fallback to twitter-cli on opencli failure")
    parser.add_argument("--snapshot-at", type=dt.datetime.fromisoformat)
    parser.add_argument("--budget", type=int, default=0)
    args = parser.parse_args()
    if not (args.list_id.isascii() and args.list_id.isdigit()):
        parser.error("Set AI_BRIEF_X_LIST_ID or pass --list-id with a numeric X list ID.")
    global DEADLINE
    if args.budget:
        DEADLINE = time.monotonic() + args.budget

    now_shanghai = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    if args.snapshot_at:
        if args.snapshot_at.tzinfo is None or abs((now_shanghai-args.snapshot_at).total_seconds()) > 30:
            parser.error("snapshot timestamp must be current and timezone-aware")
        now_shanghai = args.snapshot_at.astimezone(now_shanghai.tzinfo)
    cutoff_utc = now_shanghai.astimezone(dt.timezone.utc) - dt.timedelta(hours=args.hours)
    queries = args.query if args.query else DEFAULT_QUERIES

    posts_index: dict[str, dict[str, Any]] = {}
    status: dict[str, Any] = {
        "list": {
            "id": args.list_id,
            "name": args.list_name,
            "requested_limit": args.list_limit,
            "backend": None,
            "count": 0,
            "in_window_count": 0,
            "oldest_at": None,
            "error": None,
        },
        "searches": [],
    }

    # 1. Fetch X List (paginated up to --list-limit)
    items, err = run_json_cmd(
        [OPENCLI_BIN, "twitter", "list-tweets", args.list_id, "--limit", str(args.list_limit), "-f", "json"],
        timeout=150,
    )
    if err is None:
        status["list"]["backend"] = "opencli"
    elif args.fallback_twitter_cli and TWITTER_BIN:
        items, err2 = run_json_cmd(
            [TWITTER_BIN, "list", args.list_id, "-n", str(args.list_limit), "--json"],
            timeout=150,
        )
        if err2 is None:
            status["list"]["backend"] = "twitter-cli"
            err = None
        else:
            err = f"opencli: {err} | twitter-cli: {err2}"

    if err is None:
        status["list"]["count"] = len(items)
        list_dates: list[str] = []
        in_win = 0
        for item in items:
            norm = normalize_post(item, f"list:{args.list_name}", cutoff_utc)
            if norm.get("created_at_iso"):
                list_dates.append(norm["created_at_iso"])
            if norm.get("in_window") is not False:
                in_win += 1
            merge_post(posts_index, norm)
        status["list"]["in_window_count"] = in_win
        if list_dates:
            status["list"]["oldest_at"] = min(list_dates)
    else:
        status["list"]["error"] = err

    # 2. Fetch bilingual keyword searches
    if not args.skip_search:
        for idx, q in enumerate(queries):
            if idx > 0 and (DEADLINE is None or time.monotonic() + 1 < DEADLINE):
                time.sleep(0.5)
            s_items, s_err = run_json_cmd(
                [OPENCLI_BIN, "twitter", "search", q, "--limit", str(args.search_limit), "-f", "json"],
                timeout=90,
            )
            backend = "opencli" if s_err is None else None
            if s_err and args.fallback_twitter_cli and TWITTER_BIN:
                s_items, s_err2 = run_json_cmd(
                    [TWITTER_BIN, "search", q, "-n", str(args.search_limit), "--json"],
                    timeout=90,
                )
                if s_err2 is None:
                    backend = "twitter-cli"
                    s_err = None
                else:
                    s_err = f"opencli: {s_err} | twitter-cli: {s_err2}"

            s_in_win = 0
            if s_err is None:
                for item in s_items:
                    norm = normalize_post(item, f"search:{q}", cutoff_utc)
                    if norm.get("in_window") is not False:
                        s_in_win += 1
                    merge_post(posts_index, norm)

            status["searches"].append(
                {
                    "query": q,
                    "backend": backend,
                    "count": len(s_items) if s_err is None else 0,
                    "in_window_count": s_in_win,
                    "error": s_err,
                }
            )

    all_posts = list(posts_index.values())
    all_posts.sort(key=lambda p: p.get("created_at_iso") or "", reverse=True)
    recent_posts = [p for p in all_posts if p.get("in_window") is not False]
    top_posts = sorted(recent_posts, key=lambda p: p.get("engagement_score", 0), reverse=True)[: args.top_n]

    out_dir = Path(os.path.expanduser(args.out_dir))
    out_dir.mkdir(parents=True, exist_ok=True)
    date_str = now_shanghai.strftime("%Y-%m-%d")
    out_path = out_dir / f"{date_str}.json"
    latest_path = out_dir / "latest.json"

    payload = {
        "collector": "opencli-v2",
        "collected_at": now_shanghai.isoformat(),
        "timezone": "Asia/Shanghai",
        "window_hours": args.hours,
        "cutoff_utc": cutoff_utc.isoformat(),
        "total_unique_posts": len(all_posts),
        "in_window_posts": len(recent_posts),
        "status": status,
        "top_by_engagement": top_posts,
        "posts": recent_posts,
    }

    write(out_path, payload)
    write(latest_path, payload)

    summary = {
        "status": "ok" if (status["list"]["error"] is None or any(s["error"] is None for s in status["searches"])) else "failed",
        "file": str(out_path),
        "collected_at": payload["collected_at"],
        "list_count": status["list"]["count"],
        "list_in_window": status["list"]["in_window_count"],
        "list_oldest_at": status["list"]["oldest_at"],
        "list_error": status["list"]["error"],
        "search_ok": sum(1 for s in status["searches"] if s["error"] is None),
        "search_total": len(status["searches"]),
        "search_in_window_sum": sum(s["in_window_count"] for s in status["searches"]),
        "total_unique_posts": payload["total_unique_posts"],
        "in_window_posts": payload["in_window_posts"],
        "top_count": len(top_posts),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())

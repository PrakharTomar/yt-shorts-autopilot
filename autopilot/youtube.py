"""YouTube upload and analytics."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",  # lets the bot post the first comment
]
CATEGORY = {"psychology": "27", "business": "27", "money": "27", "story": "24"}


def clients(token_path: str = "token.json"):
    creds = Credentials.from_authorized_user_file(token_path)
    if not creds.valid:
        creds.refresh(Request())
    granted = set(creds.scopes or [])
    return build("youtube", "v3", credentials=creds), build("youtubeAnalytics", "v2", credentials=creds), granted


def refresh_metrics(yt, yta, history: dict, max_videos: int = 60) -> None:
    """Update metrics on recent videos in place (stored under 'metrics', refreshed every run)."""
    vids = [v for v in history.get("videos", []) if v.get("video_id")][-max_videos:]
    if not vids:
        return
    by_id = {v["video_id"]: v for v in vids}
    ids = list(by_id)
    for i in range(0, len(ids), 50):
        resp = yt.videos().list(part="statistics,status", id=",".join(ids[i:i + 50])).execute()
        for item in resp.get("items", []):
            s = item.get("statistics", {})
            m = by_id[item["id"]].setdefault("metrics", {})
            m.update({"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                      "comments": int(s.get("commentCount", 0))})
            by_id[item["id"]]["privacy"] = item.get("status", {}).get("privacyStatus")
    start = min(v.get("date", "2026-01-01") for v in vids)
    try:
        resp = yta.reports().query(
            ids="channel==MINE", startDate=start, endDate=dt.date.today().isoformat(),
            metrics="views,averageViewDuration,averageViewPercentage,likes,shares,subscribersGained",
            dimensions="video", filters="video==" + ",".join(ids[:200]), maxResults=200,
        ).execute()
        for row in resp.get("rows", []):
            m = by_id[row[0]].setdefault("metrics", {})
            m.update({"views": max(m.get("views", 0), int(row[1])), "avg_view_duration": float(row[2]),
                      "avg_view_percentage": float(row[3]), "likes": int(row[4]), "shares": int(row[5]),
                      "subscribers_gained": int(row[6])})
    except Exception as e:
        print("Analytics API note:", e)
    for v in vids:
        if (v.get("metrics") or {}).get("comments"):
            try:
                r = yt.commentThreads().list(part="snippet", videoId=v["video_id"], maxResults=5, order="relevance").execute()
                v["top_comments"] = [c["snippet"]["topLevelComment"]["snippet"]["textOriginal"][:300] for c in r.get("items", [])]
            except Exception:
                pass
        v["metrics_updated"] = dt.date.today().isoformat()


def upload(yt, video: Path, plan: dict) -> str:
    body = {
        "snippet": {
            "title": plan["title"][:100],
            "description": plan["description"][:4900],
            "tags": plan.get("tags", [])[:15],
            "categoryId": CATEGORY.get(plan.get("category", ""), "27"),
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": os.environ.get("UPLOAD_PRIVACY", "public"),
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": False,  # stylised animation, nothing realistic
        },
    }
    media = MediaFileUpload(str(video), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk(num_retries=5)
    return resp["id"]


def set_thumbnail(yt, video_id: str, image: Path) -> None:
    try:
        yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(image), mimetype="image/jpeg")).execute()
        print("Thumbnail set")
    except Exception as e:  # needs a phone-verified channel and the video to finish processing
        print("Thumbnail skipped:", str(e)[:200])


def post_comment(yt, video_id: str, text: str, granted: set) -> None:
    if not text or "https://www.googleapis.com/auth/youtube.force-ssl" not in granted:
        return
    try:
        yt.commentThreads().insert(part="snippet", body={
            "snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": text}}}
        }).execute()
        print("First comment posted")
    except Exception as e:
        print("Comment skipped:", str(e)[:200])

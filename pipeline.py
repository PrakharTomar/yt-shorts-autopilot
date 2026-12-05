import datetime
import json
import os
import subprocess
import requests
from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
import edge_tts
import asyncio

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

HISTORY_FILE = "history.json"
OUT_DIR = "output"
os.makedirs(OUT_DIR, exist_ok=True)


def get_youtube_clients():
    creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        with open("token.json", "w", encoding="utf-8") as f:
            f.write(creds.to_json())
    yt_data = build("youtube", "v3", credentials=creds)
    yt_analytics = build("youtubeAnalytics", "v2", credentials=creds)
    return yt_data, yt_analytics


def fetch_past_performance(yt_data, yt_analytics, history):
    videos = history.get("videos", [])
    if not videos:
        return []

    recent = videos[-10:]
    ids = ",".join(v["video_id"] for v in recent if v.get("video_id"))
    if not ids:
        return recent

    # 1. Public stats & engagement from YouTube Data API
    stats_resp = yt_data.videos().list(part="statistics,snippet", id=ids).execute()
    stats_map = {item["id"]: item["statistics"] for item in stats_resp.get("items", [])}

    # 2. Retention metrics from YouTube Analytics API
    start_date = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    end_date = datetime.date.today().isoformat()
    try:
        analytics_resp = yt_analytics.reports().query(
            ids="channel==MINE",
            startDate=start_date,
            endDate=end_date,
            metrics="views,averageViewDuration,averageViewPercentage,likes,subscribersGained",
            dimensions="video",
            filters=f"video=={ids}",
        ).execute()
        analytics_rows = {row[0]: row[1:] for row in analytics_resp.get("rows", [])}
    except Exception as e:
        print("Analytics API note:", e)
        analytics_rows = {}

    # 3. Sample recent comments for audience questions/themes
    for v in recent:
        vid = v.get("video_id")
        if vid in stats_map:
            v["stats"] = stats_map[vid]
        if vid in analytics_rows:
            r = analytics_rows[vid]
            v["analytics"] = {
                "views": r[0],
                "avg_view_duration_sec": r[1],
                "avg_view_percentage": r[2],
                "likes": r[3],
                "subs_gained": r[4],
            }
        try:
            c_resp = yt_data.commentThreads().list(
                part="snippet", videoId=vid, maxResults=5, order="relevance"
            ).execute()
            v["top_comments"] = [
                c["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
                for c in c_resp.get("items", [])
            ]
        except Exception:
            v["top_comments"] = []

    return recent


def generate_plan_with_gemini(history, performance_summary):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    past_topics = [v.get("topic") for v in history.get("videos", [])]

    prompt = f"""
You are a YouTube Shorts growth strategist and scriptwriter.
Channel Niche: {history.get("niche")}

Past Videos Performance (analyze views, avg_view_percentage, likes, and top_comments):
{json.dumps(performance_summary, indent=2)}

Already Used Topics (DO NOT repeat these):
{json.dumps(past_topics)}

Task:
1. Identify what angle, hook style, or sub-topic got the strongest reach/retention (or pick a high-curiosity starter topic if history is empty).
2. Create today's 35-45 second YouTube Short plan.
3. Return ONLY valid JSON with these exact keys:
{{
  "topic": "specific topic name",
  "reason_chosen": "1 sentence explaining why this should get high reach based on past data or niche demand",
  "hook_overlay": "3-5 WORD PUNCHY HOOK FOR SCREEN",
  "script": "Full spoken voiceover script, 85-110 words, fast-paced, no stage directions, strong hook in first sentence, clear payoff at end.",
  "pexels_query": "2-3 word visual search query for vertical stock video",
  "seo_title": "Catchy Shorts title under 60 chars + #Shorts",
  "seo_description": "2-3 keyword-rich sentences summarizing the value + 3 relevant hashtags",
  "seo_tags": ["tag1", "tag2", "tag3", "tag4", "tag5"]
}}
"""
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return json.loads(resp.text)


async def build_voiceover(script_text, audio_path):
    communicate = edge_tts.Communicate(script_text, voice="en-US-AndrewNeural", rate="+6%")
    await communicate.save(audio_path)


def fetch_stock_video(query, video_path):
    headers = {"Authorization": os.environ["PEXELS_API_KEY"]}
    url = f"https://api.pexels.com/videos/search?query={requests.utils.quote(query)}&orientation=portrait&per_page=5"
    r = requests.get(url, headers=headers, timeout=30).json()
    videos = r.get("videos", [])
    if not videos:
        fallback = "https://api.pexels.com/videos/search?query=technology+abstract&orientation=portrait&per_page=3"
        videos = requests.get(fallback, headers=headers, timeout=30).json().get("videos", [])

    # Pick an HD vertical file
    chosen_link = None
    for v in videos:
        for vf in v.get("video_files", []):
            if vf.get("width", 0) >= 720 and vf.get("file_type") == "video/mp4":
                chosen_link = vf["link"]
                break
        if chosen_link:
            break

    if not chosen_link:
        raise RuntimeError("No downloadable Pexels MP4 found.")

    vid_bytes = requests.get(chosen_link, timeout=60).content
    with open(video_path, "wb") as f:
        f.write(vid_bytes)


def render_short_ffmpeg(bg_video, voice_audio, hook_text, final_video):
    safe_hook = hook_text.replace(":", "").replace("'", "").upper()
    # Loop background video to match audio length, crop to 1080x1920, add bold top hook banner
    vf_filter = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"
        f"drawtext=text='{safe_hook}':fontcolor=white:fontsize=58:"
        "box=1:boxcolor=black@0.75:boxborderw=24:"
        "x=(w-text_w)/2:y=220"
    )
    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1",
        "-i", bg_video,
        "-i", voice_audio,
        "-vf", vf_filter,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        final_video,
    ]
    subprocess.run(cmd, check=True)


def upload_short(yt_data, video_path, plan):
    body = {
        "snippet": {
            "title": plan["seo_title"][:95],
            "description": plan["seo_description"],
            "tags": plan["seo_tags"],
            "categoryId": "28",  # 28 = Science & Technology; 22 = People & Blogs
        },
        "status": {
            # Start as "unlisted" for your first 2-3 test runs, then change to "public"
            "privacyStatus": os.environ.get("UPLOAD_PRIVACY", "unlisted"),
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
    request = yt_data.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()
    return response["id"]


def main():
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        history = json.load(f)

    yt_data, yt_analytics = get_youtube_clients()
    perf = fetch_past_performance(yt_data, yt_analytics, history)
    plan = generate_plan_with_gemini(history, perf)
    print("Generated Plan:", json.dumps(plan, indent=2))

    audio_path = os.path.join(OUT_DIR, "voice.mp3")
    bg_path = os.path.join(OUT_DIR, "bg.mp4")
    final_path = os.path.join(OUT_DIR, "short.mp4")

    asyncio.run(build_voiceover(plan["script"], audio_path))
    fetch_stock_video(plan["pexels_query"], bg_path)
    render_short_ffmpeg(bg_path, audio_path, plan["hook_overlay"], final_path)

    video_id = upload_short(yt_data, final_path, plan)
    print("Uploaded Video ID:", video_id)

    history["videos"].append({
        "date": datetime.date.today().isoformat(),
        "video_id": video_id,
        "topic": plan["topic"],
        "seo_title": plan["seo_title"],
        "reason_chosen": plan["reason_chosen"],
    })
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)


if __name__ == "__main__":
    main()

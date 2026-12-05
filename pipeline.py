import asyncio
import datetime
import time
import json
import os
import subprocess
import edge_tts
from google import genai
from google.genai import types
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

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

    stats_resp = yt_data.videos().list(part="statistics,snippet", id=ids).execute()
    stats_map = {item["id"]: item["statistics"] for item in stats_resp.get("items", [])}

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
  "seo_title": "Catchy Shorts title under 60 chars + #Shorts",
  "seo_description": "2-3 keyword-rich sentences summarizing the value + 3 relevant hashtags",
  "seo_tags": ["tag1", "tag2", "tag3", "tag4", "tag5"]
}}
"""
    models_to_try = ["gemini-3.8-flash", "gemini-3.8-flash-lite", "gemini-2.5-flash"]
    last_err = None

    for model_name in models_to_try:
        for attempt in range(2):
            try:
                print(f"Trying Gemini model: {model_name} (attempt {attempt + 1})...")
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json"),
                )
                return json.loads(resp.text)
            except Exception as e:
                last_err = e
                print(f"Model {model_name} failed: {e}")
                time.sleep(5)

    raise RuntimeError(f"All Gemini models failed: {last_err}")

async def build_voiceover(script_text, audio_path):
    communicate = edge_tts.Communicate(script_text, voice="en-US-AndrewNeural", rate="+6%")
    await communicate.save(audio_path)


def render_short_ffmpeg(voice_audio, hook_text, final_video):
    safe_hook = hook_text.replace(":", "").replace("'", "").upper()
    # Dark navy/charcoal animated gradient background (1080x1920) with bold hook banner
    vf_filter = (
        "geq="
        "r='clip(18+10*sin(2*PI*X/1080+T)+8*cos(2*PI*Y/1920-T),0,255)':"
        "g='clip(24+12*sin(2*PI*Y/1920+T),0,255)':"
        "b='clip(42+18*cos(2*PI*X/1080-T),0,255)',"
        "format=yuv420p,"
        f"drawtext=text='{safe_hook}':fontcolor=white:fontsize=56:"
        "box=1:boxcolor=black@0.75:boxborderw=24:"
        "x=(w-text_w)/2:y=240"
    )
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=#12182a:s=1080x1920:r=30",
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
            "categoryId": "28",
        },
        "status": {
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
    final_path = os.path.join(OUT_DIR, "short.mp4")

    asyncio.run(build_voiceover(plan["script"], audio_path))
    render_short_ffmpeg(audio_path, plan["hook_overlay"], final_path)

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

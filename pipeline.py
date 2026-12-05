import asyncio
import urllib.parse
import requests
import datetime
import io
import json
import math
import os
import subprocess
import time
import edge_tts
from google import genai
from google.genai import types
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFont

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


def generate_plan_with_gemini(client, history, performance_summary):
    past_topics = [v.get("topic") for v in history.get("videos", [])]

    prompt = f"""
You are a viral YouTube Shorts director specializing in 3D Pixar/Blender-style animated storytelling, mind-blowing psychology facts, and gripping business stories.
Channel Niche: {history.get("niche")}

Past Videos Performance (analyze views, avg_view_percentage, likes, and top_comments):
{json.dumps(performance_summary, indent=2)}

Already Used Topics (DO NOT repeat these):
{json.dumps(past_topics)}

Task:
1. Pick a high-retention topic (psychological paradox, untold business origin/trick, or gripping micro-story) based on what performs best or high-curiosity evergreen hooks.
2. Write a fast-paced 35-45 second script (90-115 words) that opens with an immediate pattern-interrupt hook in sentence 1 and ends with a sharp twist or takeaway.
3. Break the visual flow into 5 distinct 3D Pixar/Blender-style scenes matching the story beats.
4. Return ONLY valid JSON with these exact keys:
{{
  "topic": "specific topic name",
  "category": "psychology OR business OR story",
  "reason_chosen": "1 sentence on why this topic will hook viewers",
  "script": "Full spoken voiceover narration, 90-115 words, punchy short sentences, no stage directions or asterisks.",
  "scenes": [
    {{
      "scene_number": 1,
      "visual_prompt": "Detailed 3D Pixar and Blender Cycles style render prompt: expressive stylized 3D characters, dramatic volumetric rim lighting, shallow depth of field, rich textures, vertical 9:16 framing, no text in image."
    }}
  ],
  "seo_title": "Curiosity-gap Shorts title under 58 chars + #Shorts",
  "seo_description": "2-3 engaging sentences summarizing the story/fact + 4 relevant hashtags",
  "seo_tags": ["psychology facts", "business stories", "3d animation", "shorts", "mindset"]
}}
Ensure "scenes" has exactly 5 items.
"""
    models_to_try = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.5-flash",
        "gemini-3-flash",
    ]
    last_err = None

    for model_name in models_to_try:
        for attempt in range(2):
            try:
                print(f"Generating script with {model_name} (attempt {attempt + 1})...")
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json"),
                )
                return json.loads(resp.text)
            except Exception as e:
                last_err = e
                print(f"{model_name} failed: {e}")
                time.sleep(5)

    raise RuntimeError(f"All text models failed: {last_err}")


def create_fallback_3d_card(path, scene_idx):
    # Sleek dark navy/gold/electric-blue geometric backdrop if image quota hits 0
    w, h = 1080, 1920
    img = Image.new("RGB", (w, h), (14, 18, 32))
    draw = ImageDraw.Draw(img)
    accents = [(0, 168, 255), (245, 185, 66), (120, 95, 255), (0, 210, 170), (255, 110, 80)]
    c = accents[scene_idx % len(accents)]
    for i in range(12):
        r = 140 + i * 75
        shade = tuple(max(12, int(ch * (0.22 - i * 0.015))) for ch in c)
        draw.ellipse([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], outline=shade, width=6)
    img.save(path, "PNG")

def generate_scene_images(client, scenes):
    image_paths = []
    image_models = ["gemini-3.1-flash-lite-image", "gemini-3-flash-image"]

    for idx, scene in enumerate(scenes[:5]):
        out_img = os.path.join(OUT_DIR, f"scene_{idx}.png")
        prompt = (
            f"3D Pixar and Blender Cycles animated movie still, vertical 9:16 portrait composition, "
            f"cinematic volumetric lighting, expressive 3D stylized characters, rich textures, "
            f"shallow depth of field, NO text, NO letters, NO watermarks: {scene['visual_prompt']}"
        )
        saved = False

        # 1. Try Nano Banana (works if AI Studio billing is enabled)
        for img_model in image_models:
            try:
                resp = client.models.generate_content(
                    model=img_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE"],
                        image_config=types.ImageConfig(aspect_ratio="9:16"),
                    ),
                )
                for candidate in resp.candidates or []:
                    for part in candidate.content.parts or []:
                        if getattr(part, "inline_data", None) and part.inline_data.data:
                            img = Image.open(io.BytesIO(part.inline_data.data)).convert("RGB")
                            img = img.resize((1080, 1920), Image.Resampling.LANCZOS)
                            img.save(out_img, "PNG")
                            saved = True
                            break
                    if saved:
                        break
            except Exception as e:
                print(f"Nano Banana ({img_model}) skipped: {e}")
            if saved:
                break

        # 2. Free 3D Pixar-style render fallback (no API key or billing needed)
        if not saved:
            try:
                print(f"Generating free 3D Pixar render for scene {idx + 1}/5...")
                encoded = urllib.parse.quote(prompt)
                seed = int(time.time()) + idx * 17
                url = (
                    f"https://image.pollinations.ai/prompt/{encoded}"
                    f"?width=1080&height=1920&model=flux&nologo=true&seed={seed}"
                )
                r = requests.get(url, timeout=90)
                if r.status_code == 200 and len(r.content) > 10_000:
                    img = Image.open(io.BytesIO(r.content)).convert("RGB")
                    img = img.resize((1080, 1920), Image.Resampling.LANCZOS)
                    img.save(out_img, "PNG")
                    saved = True
            except Exception as e:
                print(f"Free 3D render fallback failed on scene {idx + 1}: {e}")

        if not saved:
            create_fallback_3d_card(out_img, idx)

        image_paths.append(out_img)
        time.sleep(2)

    return image_paths


def format_ass_time(seconds):
    cs = int(round(seconds * 100))
    h = cs // 360000
    m = (cs % 360000) // 6000
    s = (cs % 6000) // 100
    rem = cs % 100
    return f"{h}:{m:02d}:{s:02d}.{rem:02d}"


async def build_voice_and_karaoke_ass(script_text, audio_path, ass_path):
    communicate = edge_tts.Communicate(
        script_text,
        voice="en-US-AndrewNeural",
        rate="+8%",
        boundary="WordBoundary",
    )
    words = []
    audio_chunks = bytearray()

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_chunks.extend(chunk["data"])
        elif chunk["type"] == "WordBoundary":
            # offset and duration are in 100-nanosecond ticks
            start_sec = chunk["offset"] / 10_000_000
            dur_sec = chunk["duration"] / 10_000_000
            words.append({
                "text": chunk["text"].strip(),
                "start": start_sec,
                "end": max(start_sec + dur_sec, start_sec + 0.12),
            })

    with open(audio_path, "wb") as f:
        f.write(audio_chunks)

    # Build bold viral-style 3-word karaoke ASS subtitles
    ass_header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,78,&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,5,60,60,120,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    group_size = 3
    for i in range(0, len(words), group_size):
        group = words[i : i + group_size]
        for active_idx, active_word in enumerate(group):
            seg_start = active_word["start"]
            if active_idx + 1 < len(group):
                seg_end = group[active_idx + 1]["start"]
            elif i + group_size < len(words):
                seg_end = words[i + group_size]["start"]
            else:
                seg_end = active_word["end"] + 0.25

            if seg_end <= seg_start:
                seg_end = seg_start + 0.12

            line_parts = []
            for j, w in enumerate(group):
                clean_w = w["text"].upper().replace("{", "").replace("}", "")
                if j == active_idx:
                    # Bright Gold highlight + slight pop scale for active word
                    line_parts.append(r"{\c&H0018D4FF&\fscx112\fscy112}" + clean_w + r"{\c&H00FFFFFF&\fscx100\fscy100}")
                else:
                    line_parts.append(clean_w)

            text_line = " ".join(line_parts)
            events.append(
                f"Dialogue: 0,{format_ass_time(seg_start)},{format_ass_time(seg_end)},Default,,0,0,0,,{text_line}"
            )

    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(ass_header + "\n".join(events) + "\n")

    total_dur = (words[-1]["end"] + 0.5) if words else 35.0
    return total_dur


def render_animated_3d_short(image_paths, total_duration, ass_path, audio_path, final_video):
    n = len(image_paths)
    fade_dur = 0.45
    scene_dur = (total_duration + fade_dur * (n - 1)) / n
    fps = 30
    frames_per_scene = max(int(math.ceil(scene_dur * fps)), 30)

    inputs = []
    for img in image_paths:
        inputs.extend(["-loop", "1", "-t", f"{scene_dur:.2f}", "-i", img])
    inputs.extend(["-i", audio_path])

    filter_parts = []
    for i in range(n):
        # Alternate smooth zoom-in and zoom-out (3D camera push/pull)
        if i % 2 == 0:
            z_expr = f"min(zoom+0.0014,1.18)"
        else:
            z_expr = f"if(eq(on,1),1.18,max(zoom-0.0014,1.0))"

        filter_parts.append(
            f"[{i}:v]scale=1296:2304,"
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames_per_scene}:s=1080x1920:fps={fps},"
            f"setsar=1,format=yuv420p[v{i}]"
        )

    # Chain crossfades between the 5 animated scenes
    prev = "[v0]"
    for i in range(1, n):
        offset = i * (scene_dur - fade_dur)
        out_label = f"[xf{i}]"
        filter_parts.append(
            f"{prev}[v{i}]xfade=transition=fade:duration={fade_dur}:offset={offset:.2f}{out_label}"
        )
        prev = out_label

    # Burn word-by-word karaoke ASS captions on top
    escaped_ass = ass_path.replace("\\", "/").replace(":", "\\:")
    filter_parts.append(f"{prev}ass='{escaped_ass}'[vfinal]")

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vfinal]",
        "-map", f"{n}:a",
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        final_video,
    ]
    subprocess.run(cmd, check=True)


def upload_short(yt_data, video_path, plan):
    cat_map = {"psychology": "27", "business": "28", "story": "24"}
    category_id = cat_map.get(plan.get("category", "").lower(), "27")

    body = {
        "snippet": {
            "title": plan["seo_title"][:95],
            "description": plan["seo_description"],
            "tags": plan["seo_tags"],
            "categoryId": category_id,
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

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    yt_data, yt_analytics = get_youtube_clients()

    perf = fetch_past_performance(yt_data, yt_analytics, history)
    plan = generate_plan_with_gemini(client, history, perf)
    print("Generated 3D Story Plan:", json.dumps(plan, indent=2))

    audio_path = os.path.join(OUT_DIR, "voice.mp3")
    ass_path = os.path.join(OUT_DIR, "captions.ass")
    final_path = os.path.join(OUT_DIR, "short.mp4")

    total_dur = asyncio.run(build_voice_and_karaoke_ass(plan["script"], audio_path, ass_path))
    image_paths = generate_scene_images(client, plan["scenes"])
    render_animated_3d_short(image_paths, total_dur, ass_path, audio_path, final_path)

    video_id = upload_short(yt_data, final_path, plan)
    print("Uploaded Video ID:", video_id)

    history["videos"].append({
        "date": datetime.date.today().isoformat(),
        "video_id": video_id,
        "topic": plan["topic"],
        "category": plan.get("category", "story"),
        "seo_title": plan["seo_title"],
        "reason_chosen": plan["reason_chosen"],
    })
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)


if __name__ == "__main__":
    main()

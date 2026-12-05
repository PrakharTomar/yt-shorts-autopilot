"""Run once on your own computer to create token.json for the ByteShift channel.

1. Google Cloud console > APIs & Services: enable "YouTube Data API v3" and "YouTube Analytics API".
2. Google Auth Platform > Audience: set Publishing status to "In production"
   (in "Testing" the token dies after 7 days and the daily job starts failing).
3. Clients > Create client > Desktop app > download the JSON as client_secrets.json next to this repo.
4. pip install google-auth-oauthlib && python scripts/auth_setup.py
   Sign in with the ByteShift Media Google account and pick the ByteShift channel.
5. Copy the whole content of token.json into the GitHub secret YOUTUBE_TOKEN_JSON.
"""
import json
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]

root = Path(__file__).resolve().parent.parent
flow = InstalledAppFlow.from_client_secrets_file(str(root / "client_secrets.json"), SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
(root / "token.json").write_text(creds.to_json(), encoding="utf-8")
print("Saved token.json. Scopes:", json.loads(creds.to_json()).get("scopes"))
print("Now paste the contents of token.json into the GitHub secret YOUTUBE_TOKEN_JSON.")

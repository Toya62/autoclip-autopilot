#!/usr/bin/env python3
"""Upload AutoClip rendered Shorts to YouTube via YouTube Data API v3."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
APP_DIR = Path(os.getenv("AUTOCLIP_DATA_DIR") or (Path.home() / "Library" / "Application Support" / "AutoClip"))
CLIENT_SECRET_PATH = APP_DIR / "youtube_client_secret.json"
TOKEN_PATH = APP_DIR / "youtube_token.json"
UPLOADED_LOG_PATH = APP_DIR / "youtube_uploaded.json"


def get_service():
    """Authenticate with OAuth2 and return a YouTube Data API v3 client."""
    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRET_PATH.exists():
                raise FileNotFoundError(f"Missing {CLIENT_SECRET_PATH}")
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_PATH), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        TOKEN_PATH.chmod(0o600)
    return build("youtube", "v3", credentials=creds)


def load_clip_metadata(mp4_path: Path) -> dict[str, Any]:
    """Read title/description/tags from upload_manifest.json or sibling AutoClip kit JSON."""
    manifest_path = mp4_path.parent / "upload_manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            entry = manifest.get(mp4_path.name)
            if isinstance(entry, dict) and entry.get("title"):
                return {
                    "title": entry["title"][:95],
                    "description": entry.get("description", ""),
                    "tags": entry.get("tags") or [],
                }
        except Exception:
            pass
    project_dir = mp4_path.parent.parent.parent
    stem = mp4_path.stem
    covers_dir = project_dir / "output" / "covers" / f"studio-{stem}"
    if covers_dir.is_dir():
        for kit_file in sorted(covers_dir.glob("kit-*.json")):
            try:
                data = json.loads(kit_file.read_text(encoding="utf-8"))
                post = data.get("post") or {}
                title = (post.get("title") or data.get("title") or "").strip()
                desc = (post.get("description") or "").strip()
                tags = post.get("tags") or []
                if title:
                    return {"title": title[:95], "description": desc, "tags": tags}
            except Exception:
                pass
    studio_json = project_dir / "metadata" / "studio.json"
    if studio_json.is_file():
        try:
            studio = json.loads(studio_json.read_text(encoding="utf-8"))
            for v in studio.get("output_variants") or []:
                if v.get("render_job_id") == stem or v.get("id") == stem:
                    post = v.get("post") or {}
                    title = (post.get("title") or "").strip()
                    desc = (post.get("description") or "").strip()
                    tags = post.get("tags") or []
                    if title:
                        return {"title": title[:95], "description": desc, "tags": tags}
            for item in studio.get("drafts") or []:
                if item.get("id") == stem or stem in str(item):
                    title = (item.get("title") or "").strip()
                    if title:
                        return {"title": title[:95], "description": "", "tags": []}
        except Exception:
            pass
    return {"title": stem, "description": "", "tags": []}


def upload_video(
    youtube,
    video_path: Path,
    *,
    title: str,
    description: str,
    tags: list[str],
    privacy: str,
    publish_at: str | None = None,
) -> dict[str, Any]:
    """Upload a single MP4 to YouTube and return API response."""
    if "#Shorts" not in title and "#Shorts" not in description:
        description = f"{description}\n\n#Shorts".strip()
    status: dict[str, Any] = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if publish_at:
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags[:15],
            "categoryId": "22",
        },
        "status": status,
    }
    media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True, chunksize=8 * 1024 * 1024)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()
    return response


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload AutoClip Shorts to YouTube")
    parser.add_argument("--auth-only", action="store_true", help="Authenticate and save token only")
    parser.add_argument("--file", type=Path, help="Single MP4 file to upload")
    parser.add_argument("--batch", type=Path, help="AutoClip output/studio directory to upload")
    parser.add_argument("--title", default="", help="Override video title")
    parser.add_argument("--description", default="", help="Override description")
    parser.add_argument("--tags", default="Shorts,AI,Tech,Podcast", help="Comma-separated tags")
    parser.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    parser.add_argument("--publish-at", help="ISO-8601 UTC timestamp e.g. 2026-11-30T17:00:00Z")
    parser.add_argument("--per-day", type=int, default=2, help="Batch clips per day when scheduling")
    parser.add_argument("--limit", type=int, default=0, help="Max clips to upload in batch (0 = all)")
    args = parser.parse_args()

    youtube = get_service()
    if args.auth_only:
        print(f"OAuth token saved to {TOKEN_PATH}")
        return 0

    default_tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    if args.file:
        meta = load_clip_metadata(args.file)
        resp = upload_video(
            youtube,
            args.file,
            title=args.title or meta["title"],
            description=args.description or meta["description"],
            tags=meta["tags"] or default_tags,
            privacy=args.privacy,
            publish_at=args.publish_at,
        )
        print(json.dumps({"id": resp.get("id"), "url": f"https://youtube.com/shorts/{resp.get('id')}"}, indent=2))
        return 0

    if args.batch:
        uploaded = {}
        if UPLOADED_LOG_PATH.exists():
            uploaded = json.loads(UPLOADED_LOG_PATH.read_text(encoding="utf-8"))
        manifest_path = args.batch / "upload_manifest.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            order = [args.batch / name for name in manifest.keys() if (args.batch / name).is_file()]
            mp4s = order + [p for p in sorted(args.batch.glob("*.mp4")) if p not in order]
        else:
            mp4s = sorted(args.batch.glob("*.mp4"))
        if args.limit > 0:
            mp4s = mp4s[: args.limit]
        peak_hours_utc = [11, 15, 19] if args.per_day == 3 else [11, 14, 17, 20]  # CET peak slots
        per_day = max(1, args.per_day)
        hours = peak_hours_utc[:per_day]
        now_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        slots: list[datetime] = []
        last_dt = None
        for v in uploaded.values():
            pa = v.get("publish_at") if isinstance(v, dict) else None
            if pa:
                dt = datetime.fromisoformat(pa.replace("Z", "+00:00"))
                if last_dt is None or dt > last_dt:
                    last_dt = dt
        cursor_day = (last_dt.replace(hour=0, minute=0, second=0, microsecond=0) if last_dt else now_day)
        while len(slots) < len(mp4s):
            for h in hours:
                cand = cursor_day + timedelta(hours=h)
                if last_dt is None or cand > last_dt:
                    slots.append(cand)
                    if len(slots) >= len(mp4s):
                        break
            cursor_day += timedelta(days=1)

        for idx, mp4 in enumerate(mp4s):
            if str(mp4) in uploaded:
                print(f"Skipping already uploaded: {mp4.name}")
                continue
            meta = load_clip_metadata(mp4)
            sched = slots[idx].strftime("%Y-%m-%dT%H:%M:%SZ")
            try:
                resp = upload_video(
                    youtube,
                    mp4,
                    title=meta["title"],
                    description=meta["description"],
                    tags=meta["tags"] or default_tags,
                    privacy=args.privacy,
                    publish_at=sched if args.privacy == "private" else None,
                )
            except HttpError as err:
                if "uploadLimitExceeded" in str(err) or "quotaExceeded" in str(err):
                    print(f"Stopped at rate/daily limit ({mp4.name}): {err}")
                    return 0
                raise
            vid = resp.get("id")
            uploaded[str(mp4)] = {"id": vid, "url": f"https://youtube.com/shorts/{vid}", "publish_at": sched}
            UPLOADED_LOG_PATH.write_text(json.dumps(uploaded, indent=2), encoding="utf-8")
            print(f"Uploaded {mp4.name} -> https://youtube.com/shorts/{vid} (scheduled {sched})")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())

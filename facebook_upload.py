#!/usr/bin/env python3
"""Upload AutoClip Reels/Videos to a Facebook Page via Meta Graph API."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import requests

from instagram_upload import (
    APP_DIR,
    CONFIG_PATH,
    GRAPH_BASE,
    _start_temp_tunnel,
    format_caption,
    load_clip_metadata,
)

UPLOADED_LOG_PATH = APP_DIR / "facebook_uploaded.json"


def get_page_token(cfg: dict[str, Any]) -> tuple[str, str]:
    """Exchange user token for the linked Facebook Page access token."""
    page_id = cfg["page_id"]
    resp = requests.get(
        f"{GRAPH_BASE}/{page_id}",
        params={"fields": "access_token", "access_token": cfg["access_token"]},
        timeout=30,
    )
    if not resp.ok or not resp.json().get("access_token"):
        raise RuntimeError(f"Failed to get Page token ({resp.status_code}): {resp.text}")
    return page_id, resp.json()["access_token"]


def upload_page_reel(cfg: dict[str, Any], mp4_path: Path, description: str) -> dict[str, Any]:
    """Publish a Reel to the Facebook Page using Meta Page Reels API (direct binary upload)."""
    page_id, page_token = get_page_token(cfg)
    init_resp = requests.post(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        data={"upload_phase": "start", "access_token": page_token},
        timeout=30,
    )
    if not init_resp.ok:
        raise RuntimeError(f"FB Reel init failed ({init_resp.status_code}): {init_resp.text}")
    video_id = init_resp.json()["video_id"]

    file_size = mp4_path.stat().st_size
    up_resp = requests.post(
        f"https://rupload.facebook.com/video-upload/v21.0/{video_id}",
        headers={
            "Authorization": f"OAuth {page_token}",
            "offset": "0",
            "file_size": str(file_size),
        },
        data=mp4_path.read_bytes(),
        timeout=300,
    )
    if not up_resp.ok:
        raise RuntimeError(f"FB Reel upload failed ({up_resp.status_code}): {up_resp.text}")

    fin_resp = requests.post(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": description,
            "access_token": page_token,
        },
        timeout=60,
    )
    if not fin_resp.ok:
        raise RuntimeError(f"FB Reel publish failed ({fin_resp.status_code}): {fin_resp.text}")
    return {"video_id": video_id, "success": fin_resp.json().get("success", True)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload AutoClip Reels to Facebook Page")
    parser.add_argument("--file", type=Path, help="Single MP4 to upload as Page Reel")
    parser.add_argument("--batch", type=Path, help="AutoClip output/studio directory to upload")
    parser.add_argument("--tags", default="ai,tech,podcast,nvidia,reels", help="Comma-separated hashtags")
    parser.add_argument("--limit", type=int, default=0, help="Max clips to upload (0 = all)")
    args = parser.parse_args()

    if not CONFIG_PATH.is_file():
        print(f"Missing {CONFIG_PATH}. Run instagram_upload.py --setup-token first.", file=sys.stderr)
        return 1
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    extra_tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    if args.file:
        meta = load_clip_metadata(args.file)
        res = upload_page_reel(cfg, args.file, format_caption(meta, extra_tags))
        print(json.dumps(res, indent=2))
        return 0

    if args.batch:
        uploaded = json.loads(UPLOADED_LOG_PATH.read_text(encoding="utf-8")) if UPLOADED_LOG_PATH.exists() else {}
        mp4s = sorted(args.batch.glob("*.mp4"))
        if args.limit > 0:
            mp4s = mp4s[: args.limit]
        for mp4 in mp4s:
            if str(mp4) in uploaded:
                print(f"Skipping already uploaded: {mp4.name}")
                continue
            meta = load_clip_metadata(mp4)
            res = upload_page_reel(cfg, mp4, format_caption(meta, extra_tags))
            uploaded[str(mp4)] = res
            UPLOADED_LOG_PATH.write_text(json.dumps(uploaded, indent=2), encoding="utf-8")
            print(f"Uploaded FB Reel {mp4.name} -> {res}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())

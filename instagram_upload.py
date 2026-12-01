#!/usr/bin/env python3
"""Upload AutoClip Reels to Instagram via Meta Graph API + temporary cloudflared HTTPS tunnel."""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import requests

APP_DIR = Path(os.getenv("AUTOCLIP_DATA_DIR") or (Path.home() / "Library" / "Application Support" / "AutoClip"))
CONFIG_PATH = APP_DIR / "instagram_client.json"
UPLOADED_LOG_PATH = APP_DIR / "instagram_uploaded.json"
GRAPH_BASE = "https://graph.facebook.com/v21.0"
DEFAULT_HASHTAGS = ["#ai", "#tech", "#podcast", "#nvidia", "#reels"]


def load_clip_metadata(mp4_path: Path) -> dict[str, Any]:
    """Read title/caption/hashtags from upload_manifest.json, kit JSON, or studio.json."""
    manifest_path = mp4_path.parent / "upload_manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            entry = manifest.get(mp4_path.name)
            if isinstance(entry, dict) and entry.get("title"):
                return {
                    "title": entry["title"][:150],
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
                copy_text = (data.get("copy") or {}).get("exact_text") or ""
                title = (post.get("title") or data.get("title") or copy_text).strip()
                desc = (post.get("description") or "").strip()
                tags = post.get("tags") or []
                if title:
                    return {"title": title[:150], "description": desc, "tags": tags}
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
                        return {"title": title[:150], "description": desc, "tags": tags}
        except Exception:
            pass
    return {"title": stem, "description": "", "tags": []}


def format_caption(meta: dict[str, Any], extra_tags: list[str]) -> str:
    """Build an Instagram Reels caption under 2200 chars."""
    title = (meta.get("title") or "").strip()
    desc = re.sub(r"\s*#Shorts\b", "", (meta.get("description") or "").strip(), flags=re.IGNORECASE).strip()
    raw_tags = meta.get("tags") or extra_tags or DEFAULT_HASHTAGS
    hashtags = []
    for t in raw_tags:
        clean = re.sub(r"[^A-Za-z0-9_]", "", t.lstrip("#"))
        if clean and clean.lower() != "shorts":
            hashtags.append(f"#{clean.lower()}")
    if "#reels" not in hashtags:
        hashtags.append("#reels")
    parts = [p for p in (title, desc, " ".join(dict.fromkeys(hashtags))) if p]
    return "\n\n".join(parts)[:2200]


def setup_from_token(token: str, app_id: str = "", app_secret: str = "") -> dict[str, Any]:
    """Discover linked IG Business/Creator User ID from a Facebook User Access Token and save config."""
    if app_id and app_secret:
        ex = requests.get(
            f"{GRAPH_BASE}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": app_id,
                "client_secret": app_secret,
                "fb_exchange_token": token,
            },
            timeout=30,
        )
        if ex.ok and ex.json().get("access_token"):
            token = ex.json()["access_token"]

    pages = requests.get(
        f"{GRAPH_BASE}/me/accounts",
        params={"fields": "id,name,instagram_business_account,connected_instagram_account", "access_token": token},
        timeout=30,
    )
    if not pages.ok:
        raise RuntimeError(f"Failed to list Facebook Pages ({pages.status_code}): {pages.text}")

    for page in pages.json().get("data") or []:
        ig = page.get("instagram_business_account") or page.get("connected_instagram_account")
        if not (ig and ig.get("id")):
            detail = requests.get(
                f"{GRAPH_BASE}/{page['id']}",
                params={"fields": "instagram_business_account,connected_instagram_account", "access_token": token},
                timeout=30,
            )
            if detail.ok:
                d = detail.json()
                ig = d.get("instagram_business_account") or d.get("connected_instagram_account")
        if ig and ig.get("id"):
            cfg = {
                "ig_user_id": ig["id"],
                "page_id": page["id"],
                "page_name": page.get("name", ""),
                "access_token": token,
            }
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            CONFIG_PATH.chmod(0o600)
            return cfg
    raise RuntimeError("No linked Instagram Professional account found on your Facebook Pages.")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def _start_temp_tunnel(directory: Path) -> tuple[str, Any, subprocess.Popen]:
    """Serve `directory` locally and expose it via cloudflared quick tunnel."""
    if not shutil.which("cloudflared"):
        raise FileNotFoundError("cloudflared not found. Run: brew install cloudflared")

    handler = functools.partial(_QuietHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    proc = subprocess.Popen(
        ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    public_url = ""
    deadline = time.time() + 25
    while time.time() < deadline and proc.stdout:
        line = proc.stdout.readline()
        if not line:
            break
        m = re.search(r"https://[a-zA-Z0-9.-]+\.trycloudflare\.com", line)
        if m:
            public_url = m.group(0)
            break
    if not public_url:
        proc.terminate()
        httpd.shutdown()
        raise RuntimeError("Timed out waiting for cloudflared tunnel URL")
    return public_url, httpd, proc


def upload_reel(cfg: dict[str, Any], mp4_path: Path, caption: str) -> dict[str, Any]:
    """Create IG Reel container from verified cloudflared HTTPS URL, wait for processing, and publish."""
    ig_user_id = cfg["ig_user_id"]
    token = cfg["access_token"]
    public_url, httpd, proc = _start_temp_tunnel(mp4_path.parent)
    try:
        video_url = f"{public_url}/{mp4_path.name}"
        for _ in range(15):
            try:
                chk = requests.head(video_url, timeout=3)
                if chk.status_code == 200:
                    break
            except Exception:
                pass
            time.sleep(1)
        time.sleep(2)

        create = requests.post(
            f"{GRAPH_BASE}/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token,
            },
            timeout=30,
        )
        if not create.ok:
            raise RuntimeError(f"IG media create failed ({create.status_code}): {create.text}")
        creation_id = create.json()["id"]

        for _ in range(60):
            st = requests.get(
                f"{GRAPH_BASE}/{creation_id}",
                params={"fields": "status_code,status", "access_token": token},
                timeout=20,
            )
            st.raise_for_status()
            code = st.json().get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"IG media processing failed: {st.json()}")
            time.sleep(5)
        else:
            raise TimeoutError("IG media processing timed out")

        pub = requests.post(
            f"{GRAPH_BASE}/{ig_user_id}/media_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=30,
        )
        if not pub.ok:
            raise RuntimeError(f"IG publish failed ({pub.status_code}): {pub.text}")
        return {"id": pub.json().get("id"), "creation_id": creation_id}
    finally:
        proc.terminate()
        httpd.shutdown()
        httpd.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload AutoClip Reels to Instagram")
    parser.add_argument("--setup-token", help="Facebook User Access Token to auto-detect IG User ID and save config")
    parser.add_argument("--app-id", default="", help="Optional Meta App ID for 60-day token exchange")
    parser.add_argument("--app-secret", default="", help="Optional Meta App Secret for 60-day token exchange")
    parser.add_argument("--file", type=Path, help="Single MP4 to upload as Reel")
    parser.add_argument("--batch", type=Path, help="AutoClip output/studio directory to upload")
    parser.add_argument("--tags", default="ai,tech,podcast,nvidia,reels", help="Comma-separated hashtags")
    parser.add_argument("--limit", type=int, default=0, help="Max clips to upload (0 = all)")
    args = parser.parse_args()

    if args.setup_token:
        cfg = setup_from_token(args.setup_token, app_id=args.app_id, app_secret=args.app_secret)
        print(f"Saved IG config for @{cfg.get('ig_username')} (id={cfg['ig_user_id']}) to {CONFIG_PATH}")
        return 0

    if not CONFIG_PATH.is_file():
        print(f"Missing {CONFIG_PATH}. Run --setup-token <FB_USER_TOKEN> first.", file=sys.stderr)
        return 1
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    extra_tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    if args.file:
        meta = load_clip_metadata(args.file)
        res = upload_reel(cfg, args.file, format_caption(meta, extra_tags))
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
            res = upload_reel(cfg, mp4, format_caption(meta, extra_tags))
            uploaded[str(mp4)] = res
            UPLOADED_LOG_PATH.write_text(json.dumps(uploaded, indent=2), encoding="utf-8")
            print(f"Uploaded Reel {mp4.name} -> {res}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Stage or upload AutoClip clips to TikTok (TikTok Studio Web pack or Content Posting API v2)."""
from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import re
import secrets
import shutil
import sys
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

import requests

APP_DIR = Path(os.getenv("AUTOCLIP_DATA_DIR") or (Path.home() / "Library" / "Application Support" / "AutoClip"))
CLIENT_CONFIG_PATH = APP_DIR / "tiktok_client.json"
TOKEN_PATH = APP_DIR / "tiktok_token.json"
UPLOADED_LOG_PATH = APP_DIR / "tiktok_uploaded.json"

TIKTOK_AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_INBOX_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
TIKTOK_DIRECT_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
DEFAULT_HASHTAGS = ["#ai", "#tech", "#podcast", "#nvidia", "#fyp"]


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
            for item in studio.get("drafts") or []:
                if item.get("id") == stem or stem in str(item):
                    title = (item.get("title") or "").strip()
                    if title:
                        return {"title": title[:150], "description": "", "tags": []}
        except Exception:
            pass

    return {"title": stem, "description": "", "tags": []}


def format_caption(meta: dict[str, Any], extra_tags: list[str]) -> str:
    """Build a TikTok caption with hashtags under 2200 chars."""
    title = (meta.get("title") or "").strip()
    desc = (meta.get("description") or "").strip()
    desc = re.sub(r"\s*#Shorts\b", "", desc, flags=re.IGNORECASE).strip()
    raw_tags = meta.get("tags") or extra_tags or DEFAULT_HASHTAGS
    hashtags = []
    for t in raw_tags:
        clean = re.sub(r"[^A-Za-z0-9_]", "", t.lstrip("#"))
        if clean and clean.lower() != "shorts":
            hashtags.append(f"#{clean.lower()}")
    if "#fyp" not in hashtags:
        hashtags.append("#fyp")
    parts = [p for p in (title, desc, " ".join(dict.fromkeys(hashtags))) if p]
    return "\n\n".join(parts)[:2200]


def clean_filename(text: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|]+', "", text).strip()
    clean = re.sub(r"\s+", " ", clean)
    return clean[:80] or "Clip"


def stage_for_web(studio_dir: Path, out_dir: Path, extra_tags: list[str], limit: int = 0) -> list[Path]:
    """Create readable Title-named MP4 symlinks + .txt caption files for TikTok Studio Web."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.iterdir():
        if old.is_symlink() or old.suffix in (".mp4", ".txt"):
            old.unlink()
    mp4s = sorted(studio_dir.glob("*.mp4"))
    if limit > 0:
        mp4s = mp4s[:limit]

    staged: list[Path] = []
    for idx, mp4 in enumerate(mp4s, start=1):
        meta = load_clip_metadata(mp4)
        caption = format_caption(meta, extra_tags)
        name = f"{idx:02d} - {clean_filename(meta['title'])}"
        dst_mp4 = out_dir / f"{name}.mp4"
        dst_txt = out_dir / f"{name}.txt"
        if dst_mp4.exists() or dst_mp4.is_symlink():
            dst_mp4.unlink()
        try:
            os.link(mp4.resolve(), dst_mp4)
        except OSError:
            shutil.copy2(mp4.resolve(), dst_mp4)
        dst_txt.write_text(caption + "\n", encoding="utf-8")
        staged.append(dst_mp4)
        size_mb = mp4.stat().st_size / (1024 * 1024)
        print(f"[{idx:02d}] {dst_mp4.name} ({size_mb:.1f} MB)")
    return staged


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).hexdigest()
    return verifier, digest


def get_access_token() -> str:
    """Authenticate via TikTok OAuth2 and return a valid access_token."""
    if not CLIENT_CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"Missing {CLIENT_CONFIG_PATH}. Create a TikTok Developer app and save "
            '{"client_key": "...", "client_secret": "...", "redirect_uri": "http://localhost:8765/callback"}'
        )
    cfg = json.loads(CLIENT_CONFIG_PATH.read_text(encoding="utf-8"))
    if TOKEN_PATH.exists():
        tok = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
        if tok.get("refresh_token"):
            ref = requests.post(
                TIKTOK_TOKEN_URL,
                data={
                    "client_key": cfg["client_key"],
                    "client_secret": cfg["client_secret"],
                    "grant_type": "refresh_token",
                    "refresh_token": tok["refresh_token"],
                },
                timeout=30,
            )
            if ref.ok and ref.json().get("access_token"):
                new_tok = ref.json()
                TOKEN_PATH.write_text(json.dumps(new_tok, indent=2), encoding="utf-8")
                TOKEN_PATH.chmod(0o600)
                return new_tok["access_token"]
        if tok.get("access_token"):
            return tok["access_token"]

    redirect_uri = cfg.get("redirect_uri", "https://example.com/callback")
    parsed = urllib.parse.urlparse(redirect_uri)
    state = secrets.token_urlsafe(16)
    verifier, challenge = _pkce_pair()

    params = urllib.parse.urlencode({
        "client_key": cfg["client_key"],
        "scope": "user.info.basic,video.upload,video.publish",
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    auth_url = f"{TIKTOK_AUTH_URL}?{params}"
    code_holder: dict[str, str] = {}

    if parsed.hostname in ("localhost", "127.0.0.1") and parsed.scheme == "http":
        port = parsed.port or 8765

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if "code" in q:
                    code_holder["code"] = q["code"][0]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"TikTok auth complete. You can close this tab.")

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", port), Handler)
        webbrowser.open(auth_url)
        print(f"Authorize TikTok in browser: {auth_url}")
        server.handle_request()
        server.server_close()
    else:
        webbrowser.open(auth_url)
        print(f"Authorize TikTok in browser:\n{auth_url}\n")
        pasted = input("Paste the full redirected URL (or ?code= value): ").strip()
        if pasted.startswith("http"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
            code_holder["code"] = q["code"][0]
        else:
            code_holder["code"] = pasted

    resp = requests.post(
        TIKTOK_TOKEN_URL,
        data={
            "client_key": cfg["client_key"],
            "client_secret": cfg["client_secret"],
            "code": code_holder["code"],
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
        timeout=30,
    )
    resp.raise_for_status()
    tok = resp.json()
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(json.dumps(tok, indent=2), encoding="utf-8")
    TOKEN_PATH.chmod(0o600)
    return tok["access_token"]


def upload_to_tiktok(
    access_token: str,
    mp4_path: Path,
    *,
    caption: str,
    mode: str = "inbox",
    privacy: str = "SELF_ONLY",
) -> dict[str, Any]:
    """Upload MP4 to TikTok Inbox (drafts) or Direct Post via Content Posting API v2."""
    file_size = mp4_path.stat().st_size
    if file_size <= 64 * 1024 * 1024:
        chunk_size = file_size
        total_chunks = 1
    else:
        chunk_size = 10 * 1024 * 1024
        total_chunks = file_size // chunk_size
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json; charset=UTF-8"}

    source_info = {
        "source": "FILE_UPLOAD",
        "video_size": file_size,
        "chunk_size": chunk_size,
        "total_chunk_count": total_chunks,
    }
    if mode == "direct":
        url = TIKTOK_DIRECT_INIT_URL
        payload: dict[str, Any] = {
            "post_info": {"title": caption, "privacy_level": privacy, "disable_duet": False, "disable_comment": False, "disable_stitch": False},
            "source_info": source_info,
        }
    else:
        url = TIKTOK_INBOX_INIT_URL
        payload = {"source_info": source_info}

    init_resp = requests.post(url, headers=headers, json=payload, timeout=30)
    if not init_resp.ok:
        raise RuntimeError(f"TikTok init failed ({init_resp.status_code}): {init_resp.text}")
    data = init_resp.json().get("data") or {}
    upload_url = data["upload_url"]

    with mp4_path.open("rb") as f:
        for i in range(total_chunks):
            start = i * chunk_size
            read_len = (file_size - start) if i == total_chunks - 1 else chunk_size
            chunk = f.read(read_len)
            end = start + len(chunk) - 1
            put_resp = requests.put(
                upload_url,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Content-Length": str(len(chunk)),
                },
                data=chunk,
                timeout=120,
            )
            if not put_resp.ok:
                raise RuntimeError(f"TikTok chunk {i+1}/{total_chunks} failed ({put_resp.status_code}): {put_resp.text}")

    return {"publish_id": data.get("publish_id"), "mode": mode}


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage or upload AutoClip clips to TikTok")
    parser.add_argument("--stage", type=Path, help="AutoClip output/studio dir to stage for TikTok Studio Web")
    parser.add_argument("--out", type=Path, default=Path.home() / "Desktop" / "tiktok-ready", help="Staging output folder")
    parser.add_argument("--open", action="store_true", help="Open TikTok Studio upload page in browser after staging")
    parser.add_argument("--auth-only", action="store_true", help="Authenticate TikTok OAuth2 and save token")
    parser.add_argument("--file", type=Path, help="Single MP4 to upload via TikTok API")
    parser.add_argument("--batch", type=Path, help="AutoClip output/studio dir to upload via TikTok API")
    parser.add_argument("--mode", default="inbox", choices=["inbox", "direct"], help="inbox=Drafts (no audit needed), direct=Post")
    parser.add_argument("--privacy", default="SELF_ONLY", choices=["SELF_ONLY", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "PUBLIC_TO_EVERYONE"])
    parser.add_argument("--tags", default="ai,tech,podcast,nvidia,fyp", help="Comma-separated hashtags")
    parser.add_argument("--limit", type=int, default=0, help="Max clips to process (0 = all)")
    args = parser.parse_args()

    extra_tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    if args.stage:
        staged = stage_for_web(args.stage, args.out, extra_tags, limit=args.limit)
        print(f"\nStaged {len(staged)} clips in {args.out}")
        if args.open:
            webbrowser.open("https://www.tiktok.com/tiktokstudio/upload")
        return 0

    token = get_access_token()
    if args.auth_only:
        print(f"TikTok token saved to {TOKEN_PATH}")
        return 0

    if args.file:
        meta = load_clip_metadata(args.file)
        res = upload_to_tiktok(token, args.file, caption=format_caption(meta, extra_tags), mode=args.mode, privacy=args.privacy)
        print(json.dumps(res, indent=2))
        return 0

    if args.batch:
        uploaded = json.loads(UPLOADED_LOG_PATH.read_text(encoding="utf-8")) if UPLOADED_LOG_PATH.exists() else {}
        mp4s = sorted(args.batch.glob("*.mp4"))
        if args.limit > 0:
            mp4s = mp4s[:args.limit]
        for mp4 in mp4s:
            if str(mp4) in uploaded:
                print(f"Skipping already uploaded: {mp4.name}")
                continue
            meta = load_clip_metadata(mp4)
            res = upload_to_tiktok(token, mp4, caption=format_caption(meta, extra_tags), mode=args.mode, privacy=args.privacy)
            uploaded[str(mp4)] = res
            UPLOADED_LOG_PATH.write_text(json.dumps(uploaded, indent=2), encoding="utf-8")
            print(f"Uploaded {mp4.name} -> {res}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())

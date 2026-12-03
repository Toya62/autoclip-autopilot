#!/usr/bin/env python3
"""End-to-end AutoClip automation: ingest URL/file -> clip -> upload to YouTube Shorts + TikTok."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AUTOCLIP_REPO = ROOT.parent / "autoclip"
VENV_PYTHON = AUTOCLIP_REPO / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
PYTHON_BIN = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable


def _resolve_clip_cmd() -> str:
    candidates = [
        ROOT / "clip.sh",
        AUTOCLIP_REPO / "clip.sh",
        Path(sys.executable).parent / ("autoclip.exe" if os.name == "nt" else "autoclip"),
        AUTOCLIP_REPO / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("autoclip.exe" if os.name == "nt" else "autoclip"),
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return shutil.which("autoclip") or "autoclip"


CLIP_CMD = _resolve_clip_cmd()
YOUTUBE_UPLOAD = ROOT / "youtube_upload.py"
TIKTOK_UPLOAD = ROOT / "tiktok_upload.py"
INSTAGRAM_UPLOAD = ROOT / "instagram_upload.py"
FACEBOOK_UPLOAD = ROOT / "facebook_upload.py"

_DEFAULT_APP_DIR = (
    Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "AutoClip"
    if os.name == "nt"
    else Path.home() / "Library" / "Application Support" / "AutoClip"
)
APP_DIR = Path(os.getenv("AUTOCLIP_DATA_DIR") or _DEFAULT_APP_DIR)
DONE_LOG = APP_DIR / "autopilot_done.json"


def load_done() -> dict[str, dict]:
    if DONE_LOG.is_file():
        return json.loads(DONE_LOG.read_text(encoding="utf-8"))
    return {}


def save_done(data: dict[str, dict]) -> None:
    DONE_LOG.parent.mkdir(parents=True, exist_ok=True)
    DONE_LOG.write_text(json.dumps(data, indent=2), encoding="utf-8")


def run_produce(source: str, template: str, timeout: int) -> Path:
    cmd = [
        CLIP_CMD,
        "produce",
        source,
        "--platform",
        "tiktok",
        "--template",
        template,
        "--timeout",
        str(timeout),
        "--json",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=None, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"produce failed ({proc.returncode}): {proc.stdout}")
    result = json.loads(proc.stdout)
    project_dir = Path(result["project_dir"])
    return project_dir / "output" / "studio"


def _run_uploader(label: str, cmd: list[str], dry_run: bool) -> None:
    print(f"-> {label}:", " ".join(cmd))
    if not dry_run:
        try:
            subprocess.run(cmd, check=True)
        except subprocess.CalledProcessError as e:
            print(f"!! {label} failed (exit {e.returncode}), continuing...", file=sys.stderr)


def upload_project(
    studio_dir: Path,
    *,
    youtube: bool,
    tiktok: bool,
    instagram: bool,
    facebook: bool,
    tiktok_mode: str,
    tiktok_privacy: str,
    per_day: int,
    limit: int,
    dry_run: bool,
) -> None:
    if not studio_dir.is_dir():
        raise FileNotFoundError(f"Missing studio output dir: {studio_dir}")
    mp4_count = len(list(studio_dir.glob("*.mp4")))
    print(f"Studio dir: {studio_dir} ({mp4_count} clips)")

    if youtube:
        if (APP_DIR / "youtube_client_secret.json").exists() or (APP_DIR / "youtube_token.json").exists():
            cmd = [
                PYTHON_BIN,
                str(YOUTUBE_UPLOAD),
                "--batch",
                str(studio_dir),
                "--per-day",
                str(per_day),
            ]
            if limit > 0:
                cmd += ["--limit", str(limit)]
            _run_uploader("YouTube", cmd, dry_run)
        else:
            print("-> YouTube skipped: missing youtube_client_secret.json")

    if tiktok:
        if (APP_DIR / "tiktok_client.json").exists():
            cmd = [
                PYTHON_BIN,
                str(TIKTOK_UPLOAD),
                "--batch",
                str(studio_dir),
                "--mode",
                tiktok_mode,
                "--privacy",
                tiktok_privacy,
            ]
            if limit > 0:
                cmd += ["--limit", str(limit)]
            _run_uploader("TikTok API", cmd, dry_run)
        else:
            stage_out = ROOT / "tiktok-ready"
            cmd = [
                PYTHON_BIN,
                str(TIKTOK_UPLOAD),
                "--stage",
                str(studio_dir),
                "--out",
                str(stage_out),
            ]
            if limit > 0:
                cmd += ["--limit", str(limit)]
            _run_uploader("TikTok staging", cmd, dry_run)

    if instagram:
        if (APP_DIR / "instagram_client.json").exists():
            cmd = [
                PYTHON_BIN,
                str(INSTAGRAM_UPLOAD),
                "--batch",
                str(studio_dir),
            ]
            if limit > 0:
                cmd += ["--limit", str(limit)]
            _run_uploader("Instagram API", cmd, dry_run)
        else:
            print("-> Instagram skipped: missing instagram_client.json")

    if facebook:
        if (APP_DIR / "instagram_client.json").exists():
            cmd = [
                PYTHON_BIN,
                str(FACEBOOK_UPLOAD),
                "--batch",
                str(studio_dir),
            ]
            if limit > 0:
                cmd += ["--limit", str(limit)]
            _run_uploader("Facebook Page API", cmd, dry_run)
        else:
            print("-> Facebook skipped: missing instagram_client.json")


def main() -> int:
    parser = argparse.ArgumentParser(description="AutoClip full automation pipeline")
    parser.add_argument("--source", help="Video URL or local MP4 path to clip and upload")
    parser.add_argument("--sources-file", type=Path, help="Text file with one URL/path per line")
    parser.add_argument("--project-dir", type=Path, help="Existing AutoClip project dir to upload without re-clipping")
    parser.add_argument("--template", default="classic", help="AutoClip template name")
    parser.add_argument("--timeout", type=int, default=1800, help="Clip produce timeout seconds")
    parser.add_argument("--per-day", type=int, default=2, help="YouTube scheduled clips per day")
    parser.add_argument("--limit", type=int, default=0, help="Max clips per project (0 = all)")
    parser.add_argument("--no-youtube", action="store_true", help="Skip YouTube upload")
    parser.add_argument("--no-tiktok", action="store_true", help="Skip TikTok upload")
    parser.add_argument("--no-instagram", action="store_true", help="Skip Instagram upload")
    parser.add_argument("--no-facebook", action="store_true", help="Skip Facebook Page upload")
    parser.add_argument("--tiktok-mode", default="inbox", choices=["inbox", "direct"])
    parser.add_argument("--tiktok-privacy", default="SELF_ONLY", choices=["SELF_ONLY", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "PUBLIC_TO_EVERYONE"])
    parser.add_argument("--dry-run", action="store_true", help="Print actions without running uploads")
    args = parser.parse_args()

    if args.project_dir:
        upload_project(
            args.project_dir / "output" / "studio",
            youtube=not args.no_youtube,
            tiktok=not args.no_tiktok,
            instagram=not args.no_instagram,
            facebook=not args.no_facebook,
            tiktok_mode=args.tiktok_mode,
            tiktok_privacy=args.tiktok_privacy,
            per_day=args.per_day,
            limit=args.limit,
            dry_run=args.dry_run,
        )
        return 0

    sources: list[str] = []
    if args.source:
        sources.append(args.source)
    if args.sources_file and args.sources_file.is_file():
        sources.extend(
            line.strip()
            for line in args.sources_file.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        )

    if not sources:
        parser.print_help()
        return 1

    done = load_done()
    for src in sources:
        if src in done:
            print(f"Skipping already processed source: {src}")
            continue
        print(f"Processing: {src}")
        if args.dry_run:
            print(f"-> Would run clip.sh produce {src}")
            continue
        studio_dir = run_produce(src, args.template, args.timeout)
        upload_project(
            studio_dir,
            youtube=not args.no_youtube,
            tiktok=not args.no_tiktok,
            instagram=not args.no_instagram,
            facebook=not args.no_facebook,
            tiktok_mode=args.tiktok_mode,
            tiktok_privacy=args.tiktok_privacy,
            per_day=args.per_day,
            limit=args.limit,
            dry_run=False,
        )
        done[src] = {"studio_dir": str(studio_dir)}
        save_done(done)
    return 0


if __name__ == "__main__":
    sys.exit(main())

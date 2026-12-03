#!/usr/bin/env python3
"""Unified Streamlit Control Center for AutoClip, AI Shorts, and Multi-Platform Uploaders."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
AUTOCLIP_DIR = BASE_DIR.parent / "autoclip"
AUTOCLIP_PYTHON = AUTOCLIP_DIR / ".venv" / "bin" / "python"
APP_SUPPORT = Path.home() / "Library" / "Application Support" / "AutoClip"
URLS_FILE = BASE_DIR / "urls.txt"
MPT_TASKS_DIR = BASE_DIR.parent / "MoneyPrinterTurbo" / "storage" / "tasks"
GENERATED_DIR = BASE_DIR / "generated"

st.set_page_config(
    page_title="AutoClip Control Center",
    page_icon="🎬",
    layout="wide",
)


def _python_bin() -> str:
    return str(AUTOCLIP_PYTHON) if AUTOCLIP_PYTHON.exists() else "python3"


def _run_streamed(cmd: list[str], cwd: Path = BASE_DIR) -> int:
    """Run subprocess and stream stdout/stderr live into Streamlit."""
    st.caption(f"Running: `{' '.join(cmd)}`")
    log_box = st.empty()
    lines: list[str] = []
    env = os.environ.copy()
    ffmpeg_dir = "/Applications/AutoClip Desktop.app/Contents/Resources/resources/ffmpeg"
    if os.path.isdir(ffmpeg_dir):
        env["PATH"] = f"{ffmpeg_dir}:{env.get('PATH', '')}"

    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        lines.append(line.rstrip("\n"))
        log_box.code("\n".join(lines[-80:]), language="text")
    rc = proc.wait()
    if rc == 0:
        st.success(f"Finished (exit {rc})")
    else:
        st.error(f"Failed (exit {rc})")
    return rc


def _list_autoclip_projects() -> list[Path]:
    proj_root = APP_SUPPORT / "projects"
    if not proj_root.exists():
        return []
    return sorted(
        [p for p in proj_root.iterdir() if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def _list_library_videos(limit: int = 40) -> list[Path]:
    candidates: list[Path] = []
    if GENERATED_DIR.exists():
        candidates.extend(GENERATED_DIR.glob("*.mp4"))
    if MPT_TASKS_DIR.exists():
        candidates.extend(MPT_TASKS_DIR.glob("*/final-*.mp4"))
    proj_root = APP_SUPPORT / "projects"
    if proj_root.exists():
        candidates.extend(proj_root.glob("*/output/**/*.mp4"))
        candidates.extend(proj_root.glob("*/studio/**/*.mp4"))
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in candidates:
        if p.is_file() and p not in seen:
            seen.add(p)
            unique.append(p)
    unique.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return unique[:limit]


st.title("AutoClip & Shorts Control Center")
st.caption("Unified GUI for AutoClip clipping, AI Shorts, and YouTube / TikTok / IG / FB uploads")
with st.sidebar:
    st.markdown("### Studio Links")
    st.link_button("Open MoneyPrinterTurbo (:8501)", "http://localhost:8501")
    st.caption("Use MoneyPrinterTurbo for full 60s+ AI video rendering, then upload from Video Library here.")

tab_clip, tab_ai, tab_library, tab_health = st.tabs(
    ["Clip & Auto-Post", "AI Shorts", "Video Library & Upload", "Health & Auth"]
)

with tab_clip:
    st.subheader("AutoClip Pipeline (`autopilot.py`)")
    col_src, col_opts = st.columns([3, 2])

    with col_src:
        source_mode = st.radio(
            "Input Mode",
            ["Single URL / Local MP4", "Batch Queue (urls.txt)", "Existing Project Dir"],
            horizontal=True,
        )
        single_source = ""
        selected_project = ""
        if source_mode == "Single URL / Local MP4":
            single_source = st.text_input(
                "YouTube / Video URL or local MP4 path",
                placeholder="https://www.youtube.com/watch?v=...",
            )
        elif source_mode == "Batch Queue (urls.txt)":
            current_urls = URLS_FILE.read_text(encoding="utf-8") if URLS_FILE.exists() else ""
            edited_urls = st.text_area("urls.txt (one URL per line, # for comments)", value=current_urls, height=160)
            if st.button("Save urls.txt"):
                URLS_FILE.write_text(edited_urls, encoding="utf-8")
                st.success(f"Saved {URLS_FILE}")
        else:
            projects = _list_autoclip_projects()
            proj_options = [str(p) for p in projects]
            if proj_options:
                selected_project = st.selectbox("AutoClip Project Directory", proj_options)
            else:
                selected_project = st.text_input("Project Directory Path")

    with col_opts:
        template = st.text_input("Template (--template)", value="viral_shorts")
        c1, c2, c3 = st.columns(3)
        limit = c1.number_input("Max Clips (--limit, 0=all)", min_value=0, value=0, step=1)
        per_day = c2.number_input("YT / Day (--per-day)", min_value=1, value=2, step=1)
        timeout = c3.number_input("Timeout (s)", min_value=60, value=1800, step=60)

        st.markdown("**Platforms**")
        p1, p2, p3, p4 = st.columns(4)
        use_yt = p1.checkbox("YouTube", value=True)
        use_tt = p2.checkbox("TikTok", value=True)
        use_ig = p3.checkbox("Instagram", value=False)
        use_fb = p4.checkbox("Facebook", value=False)

        t1, t2, t3 = st.columns(3)
        tt_mode = t1.selectbox("TikTok Mode", ["inbox", "direct"])
        tt_privacy = t2.selectbox(
            "TikTok Privacy",
            ["SELF_ONLY", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "PUBLIC_TO_EVERYONE"],
        )
        dry_run = t3.checkbox("Dry Run", value=False)

    if st.button("Run Autopilot", type="primary"):
        cmd = [_python_bin(), str(BASE_DIR / "autopilot.py")]
        if source_mode == "Single URL / Local MP4":
            if not single_source.strip():
                st.warning("Enter a URL or file path.")
                st.stop()
            cmd.extend(["--source", single_source.strip()])
        elif source_mode == "Batch Queue (urls.txt)":
            cmd.extend(["--sources-file", str(URLS_FILE)])
        else:
            if not selected_project.strip():
                st.warning("Select a project directory.")
                st.stop()
            cmd.extend(["--project-dir", selected_project.strip()])

        cmd.extend(["--template", template.strip() or "viral_shorts"])
        cmd.extend(["--limit", str(int(limit))])
        cmd.extend(["--per-day", str(int(per_day))])
        cmd.extend(["--timeout", str(int(timeout))])
        cmd.extend(["--tiktok-mode", tt_mode, "--tiktok-privacy", tt_privacy])
        if not use_yt:
            cmd.append("--no-youtube")
        if not use_tt:
            cmd.append("--no-tiktok")
        if not use_ig:
            cmd.append("--no-instagram")
        if not use_fb:
            cmd.append("--no-facebook")
        if dry_run:
            cmd.append("--dry-run")

        _run_streamed(cmd)

with tab_ai:
    st.subheader("60s+ AI Shorts (`ai_short.py`)")
    st.caption("Note: For full visual MoneyPrinterTurbo WebUI (Pollinations + Pixabay + 3-word yellow ASS), open http://localhost:8501")
    topic = st.text_input(
        "Topic / Prompt (--topic)",
        placeholder="Why Saturn in the 7th House Delays Marriage (Vedic Astrology)",
    )
    a1, a2, a3 = st.columns(3)
    voice = a1.selectbox("Gemini Voice (--voice)", ["Charon", "Kore", "Aoede", "Puck"])
    out_dir = a2.text_input("Output Dir (--out-dir)", value=str(GENERATED_DIR))
    auto_upload = a3.checkbox("Auto-upload to YouTube + TikTok Inbox (--upload)", value=False)

    if st.button("Generate 60s+ AI Short", type="primary"):
        if not topic.strip():
            st.warning("Enter a topic.")
        else:
            cmd = [
                _python_bin(),
                str(BASE_DIR / "ai_short.py"),
                "--topic",
                topic.strip(),
                "--voice",
                voice,
                "--out-dir",
                out_dir.strip() or str(GENERATED_DIR),
            ]
            if auto_upload:
                cmd.append("--upload")
            _run_streamed(cmd)

with tab_library:
    st.subheader("Video Library & 1-Click Upload")
    videos = _list_library_videos()
    if not videos:
        st.info("No generated MP4 files found yet.")
    else:
        labels = {str(p): f"{p.parent.name}/{p.name} ({p.stat().st_size / (1024*1024):.1f} MB)" for p in videos}
        chosen = st.selectbox("Select Video", list(labels.keys()), format_func=lambda k: labels[k])
        v_col, m_col = st.columns([1, 2])
        with v_col:
            st.video(chosen)
        with m_col:
            title = st.text_input("Title (YouTube)", value=f"{Path(chosen).stem.replace('-', ' ').title()} #shorts")
            description = st.text_area(
                "Description (YouTube)",
                value="Watch till the end!\n\n#shorts #viral",
                height=100,
            )
            tags = st.text_input("Tags / Hashtags (comma-separated)", value="shorts,viral,facts")
            u1, u2 = st.columns(2)
            yt_privacy = u1.selectbox("YouTube Privacy", ["public", "unlisted", "private"])
            tt_up_mode = u2.selectbox("TikTok Upload Mode", ["inbox", "direct"], key="lib_tt_mode")

            b1, b2, b3, b4 = st.columns(4)
            if b1.button("Upload YouTube", type="primary"):
                _run_streamed(
                    [
                        _python_bin(),
                        str(BASE_DIR / "youtube_upload.py"),
                        "--file",
                        chosen,
                        "--title",
                        title,
                        "--description",
                        description,
                        "--tags",
                        tags,
                        "--privacy",
                        yt_privacy,
                    ]
                )
            if b2.button("Upload TikTok"):
                _run_streamed(
                    [
                        _python_bin(),
                        str(BASE_DIR / "tiktok_upload.py"),
                        "--file",
                        chosen,
                        "--mode",
                        tt_up_mode,
                        "--tags",
                        tags,
                    ]
                )
            if b3.button("Upload Instagram"):
                _run_streamed(
                    [
                        _python_bin(),
                        str(BASE_DIR / "instagram_upload.py"),
                        "--file",
                        chosen,
                        "--tags",
                        tags,
                    ]
                )
            if b4.button("Upload Facebook"):
                _run_streamed(
                    [
                        _python_bin(),
                        str(BASE_DIR / "facebook_upload.py"),
                        "--file",
                        chosen,
                        "--tags",
                        tags,
                    ]
                )

with tab_health:
    st.subheader("Auth Tokens, Upload History & Diagnostics")
    creds = [
        ("YouTube OAuth Token", APP_SUPPORT / "youtube_token.json"),
        ("TikTok OAuth Token", APP_SUPPORT / "tiktok_token.json"),
        ("Instagram / Meta Client", APP_SUPPORT / "instagram_client.json"),
    ]
    cols = st.columns(len(creds))
    for col, (label, path) in zip(cols, creds):
        if path.exists():
            col.success(f"{label}: Ready")
        else:
            col.error(f"{label}: Missing")

    hist_files = [
        ("YouTube", APP_SUPPORT / "youtube_uploaded.json"),
        ("TikTok", APP_SUPPORT / "tiktok_uploaded.json"),
        ("Instagram", APP_SUPPORT / "instagram_uploaded.json"),
        ("Facebook", APP_SUPPORT / "facebook_uploaded.json"),
    ]
    hcols = st.columns(len(hist_files))
    for col, (name, path) in zip(hcols, hist_files):
        count = 0
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                count = len(data) if isinstance(data, (list, dict)) else 0
            except Exception:
                count = 0
        col.metric(f"{name} Uploaded", count)

    if st.button("Run AutoClip Doctor (./clip.sh doctor)"):
        _run_streamed(["./clip.sh", "doctor"], cwd=AUTOCLIP_DIR)

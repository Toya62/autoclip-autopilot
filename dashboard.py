#!/usr/bin/env python3
"""Creator Studio Dashboard for Clipping, AI Shorts, and Multi-Platform Publishing."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from pathlib import Path

import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
AUTOCLIP_DIR = BASE_DIR.parent / "autoclip"
MPT_DIR = BASE_DIR.parent / "MoneyPrinterTurbo"
IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    AUTOCLIP_PYTHON = AUTOCLIP_DIR / ".venv" / "Scripts" / "python.exe"
    _DEFAULT_APP_SUPPORT = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "AutoClip"
elif platform.system() == "Darwin":
    AUTOCLIP_PYTHON = AUTOCLIP_DIR / ".venv" / "bin" / "python"
    _DEFAULT_APP_SUPPORT = Path.home() / "Library" / "Application Support" / "AutoClip"
else:
    AUTOCLIP_PYTHON = AUTOCLIP_DIR / ".venv" / "bin" / "python"
    _DEFAULT_APP_SUPPORT = Path.home() / ".local" / "share" / "AutoClip"

APP_SUPPORT = Path(os.environ.get("AUTOCLIP_DATA_DIR") or _DEFAULT_APP_SUPPORT)
URLS_FILE = BASE_DIR / "urls.txt"
MPT_TASKS_DIR = MPT_DIR / "storage" / "tasks"
MPT_CONFIG = MPT_DIR / "config.toml"
GENERATED_DIR = BASE_DIR / "generated"

st.set_page_config(
    page_title="Creator Studio — Shorts & Clips",
    page_icon="🎬",
    layout="wide",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1200px; }
    div[data-testid="stMetric"] {
        background: rgba(128, 128, 128, 0.08);
        border: 1px solid rgba(128, 128, 128, 0.18);
        padding: 0.75rem 1rem;
        border-radius: 10px;
    }
    .stTabs [data-baseweb="tab-list"] { gap: 0.4rem; }
    .stTabs [data-baseweb="tab"] {
        padding: 0.5rem 1rem;
        border-radius: 8px;
        font-weight: 600;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _python_bin() -> str:
    return str(AUTOCLIP_PYTHON) if AUTOCLIP_PYTHON.exists() else "python"


def _run_streamed(cmd: list[str], cwd: Path = BASE_DIR, label: str = "Processing") -> int:
    """Run task and stream clean progress logs into UI."""
    env = os.environ.copy()
    if not IS_WINDOWS:
        ffmpeg_dir = "/Applications/AutoClip Desktop.app/Contents/Resources/resources/ffmpeg"
        if os.path.isdir(ffmpeg_dir):
            env["PATH"] = f"{ffmpeg_dir}{os.pathsep}{env.get('PATH', '')}"

    status_bar = st.info(f"{label} started — please keep this tab open.")
    log_expander = st.expander("Live Activity Log", expanded=True)
    log_box = log_expander.empty()
    lines: list[str] = []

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
        log_box.code("\n".join(lines[-50:]), language="text")
    rc = proc.wait()
    status_bar.empty()
    if rc == 0:
        st.success(f"{label} completed.")
    else:
        st.error(f"{label} failed (code {rc}). Check Live Activity Log above.")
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


def _project_label(p: Path) -> str:
    title = ""
    info_json = p / "raw" / "input.info.json"
    if info_json.is_file():
        try:
            title = str(json.loads(info_json.read_text(encoding="utf-8")).get("title") or "").strip()
        except Exception:
            pass
    if not title:
        origin_json = p / "metadata" / "input_origin.json"
        if origin_json.is_file():
            try:
                data = json.loads(origin_json.read_text(encoding="utf-8"))
                title = str(data.get("title") or data.get("source_url") or data.get("source") or data.get("url") or "").strip()
            except Exception:
                pass
    studio_clips = list((p / "output" / "studio").glob("*.mp4")) if (p / "output" / "studio").is_dir() else []
    raw_mp4 = p / "raw" / "input.mp4"
    if studio_clips:
        status_str = f"Ready · {len(studio_clips)} clips"
    elif raw_mp4.is_file():
        status_str = f"Downloaded · {raw_mp4.stat().st_size / (1024*1024):.0f} MB"
    else:
        status_str = "Incomplete"
    short_id = p.name[:8]
    return f"{title[:50]} [{short_id} · {status_str}]" if title else f"Project {short_id} [{status_str}]"


def _video_label(p: Path) -> str:
    mb = f"{p.stat().st_size / (1024*1024):.1f} MB"
    script_json = p.parent / "script.json"
    if script_json.is_file():
        try:
            subj = str(json.loads(script_json.read_text(encoding="utf-8")).get("params", {}).get("video_subject") or "").strip()
            if subj:
                return f"{subj[:50]} ({mb})"
        except Exception:
            pass
    if p.parent.name == "studio":
        proj = p.parent.parent.parent
        return f"{_project_label(proj)} — {p.stem[:8]} ({mb})"
    pretty = p.stem.replace("-", " ").strip().title()
    return f"{pretty} ({mb})"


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


def _read_toml_str(txt: str, key: str, default: str = "") -> str:
    m = re.search(rf'(?m)^{re.escape(key)}\s*=\s*"([^"]*)"', txt)
    return m.group(1) if m else default


def _read_toml_list_first(txt: str, key: str) -> str:
    m = re.search(rf'(?m)^{re.escape(key)}\s*=\s*\[(.*?)\]', txt)
    if not m:
        return ""
    items = re.findall(r'"([^"]+)"', m.group(1))
    return items[0] if items else ""


def _set_toml_str(txt: str, key: str, value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    pat = rf'(?m)^{re.escape(key)}\s*=\s*"[^"]*"'
    if re.search(pat, txt):
        return re.sub(pat, f'{key} = "{escaped}"', txt, count=1)
    return txt + f'\n{key} = "{escaped}"\n'


def _set_toml_list(txt: str, key: str, value: str) -> str:
    escaped = value.strip().replace("\\", "\\\\").replace('"', '\\"')
    arr = f'["{escaped}"]' if escaped else "[]"
    pat = rf'(?m)^{re.escape(key)}\s*=\s*\[.*?\]'
    if re.search(pat, txt):
        return re.sub(pat, f"{key} = {arr}", txt, count=1)
    return txt + f"\n{key} = {arr}\n"


# Sidebar
with st.sidebar:
    st.markdown("## Creator Studio")
    st.caption("Clip long videos, generate 60s+ AI Shorts, and publish across platforms.")
    st.divider()
    st.markdown("**AI Video Generator**")
    st.link_button("Open MoneyPrinterTurbo Studio", "http://localhost:8501", use_container_width=True)
    st.caption("Available locally or via SSH tunnel on port 8501.")
    st.divider()
    lib_count = len(_list_library_videos(limit=100))
    st.metric("Videos in Library", lib_count)


st.title("Shorts & Clips Studio")
st.caption("All-in-one workspace for clipping, highlights, AI Shorts, and multi-platform publishing")

tab_clip, tab_heatmap, tab_ai, tab_library, tab_settings, tab_health = st.tabs(
    [
        "Smart Clipper",
        "Most Replayed",
        "AI Story Shorts",
        "Video Library",
        "Settings & Keys",
        "Account Health",
    ]
)

with tab_clip:
    st.markdown("### Smart Podcast & Talk Clipper")
    st.caption("Automatically finds viral speaking moments, crops to vertical 9:16, and optionally auto-publishes.")

    with st.expander("Background Job Monitor", expanded=False):
        if st.button("Refresh Monitor", key="refresh_jobs"):
            pass
        if not IS_WINDOWS:
            ps_out = subprocess.run(
                ["bash", "-lc", "ps -eo pid,pcpu,etime,command | grep -E 'autoclip|yt-dlp|ffmpeg' | grep -v grep"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            st.code(ps_out or "No active background jobs.", language="text")
        projs = _list_autoclip_projects()
        if projs:
            latest = projs[0]
            parts = list((latest / "raw").glob("*.part"))
            if parts:
                mb = sum(p.stat().st_size for p in parts) / (1024 * 1024)
                st.info(f"Downloading source media: {mb:.1f} MB")
        cli_log = APP_SUPPORT / "logs" / "cli.log"
        if cli_log.is_file():
            tail_lines = cli_log.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
            st.code("\n".join(tail_lines), language="text")

    col_src, col_opts = st.columns([3, 2], gap="large")
    with col_src:
        with st.container(border=True):
            source_mode = st.radio(
                "Video Source",
                ["YouTube / File", "Batch Queue", "Saved Project"],
                horizontal=True,
            )
            single_source = ""
            selected_project = ""
            if source_mode == "YouTube / File":
                single_source = st.text_input(
                    "Paste YouTube URL or local MP4 path",
                    placeholder="https://www.youtube.com/watch?v=...",
                )
            elif source_mode == "Batch Queue":
                current_urls = URLS_FILE.read_text(encoding="utf-8") if URLS_FILE.exists() else ""
                edited_urls = st.text_area("Video Links (one per line)", value=current_urls, height=160)
                if st.button("Save Queue"):
                    URLS_FILE.write_text(edited_urls, encoding="utf-8")
                    st.success("Queue saved.")
            else:
                projects = _list_autoclip_projects()
                proj_options = [str(p) for p in projects]
                if proj_options:
                    proj_labels = {str(p): _project_label(p) for p in projects}
                    selected_project = st.selectbox(
                        "Choose Saved Project",
                        proj_options,
                        format_func=lambda k: proj_labels.get(k, k),
                    )
                else:
                    st.info("No saved projects yet.")

    with col_opts:
        with st.container(border=True):
            template = st.selectbox("Caption & Framing Style", ["editorial", "street", "news", "cinema", "classic"])
            c1, c2, c3 = st.columns(3)
            limit = c1.number_input("Max Clips (0=all)", min_value=0, value=0, step=1)
            per_day = c2.number_input("YT / Day", min_value=1, value=2, step=1)
            timeout = c3.number_input("Max Wait (s)", min_value=300, value=7200, step=300)

            st.markdown("**Auto-Publish To**")
            p1, p2, p3, p4 = st.columns(4)
            use_yt = p1.checkbox("YouTube", value=False)
            use_tt = p2.checkbox("TikTok", value=False)
            use_ig = p3.checkbox("Instagram", value=False)
            use_fb = p4.checkbox("Facebook", value=False)

            t1, t2, t3 = st.columns(3)
            tt_mode = t1.selectbox("TikTok Delivery", ["inbox", "direct"])
            tt_privacy = t2.selectbox(
                "TikTok Privacy",
                ["SELF_ONLY", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "PUBLIC_TO_EVERYONE"],
            )
            dry_run = t3.checkbox("Preview Only", value=False)

    if st.button("Start Clipping", type="primary"):
        cmd = [_python_bin(), str(BASE_DIR / "autopilot.py")]
        if source_mode == "YouTube / File":
            if not single_source.strip():
                st.warning("Enter a YouTube URL or file path.")
                st.stop()
            cmd.extend(["--source", single_source.strip()])
        elif source_mode == "Batch Queue":
            cmd.extend(["--sources-file", str(URLS_FILE)])
        else:
            if not selected_project.strip():
                st.warning("Select a saved project.")
                st.stop()
            proj_path = Path(selected_project.strip())
            has_studio = (proj_path / "output" / "studio").is_dir() and any((proj_path / "output" / "studio").glob("*.mp4"))
            raw_mp4 = proj_path / "raw" / "input.mp4"
            if has_studio:
                cmd.extend(["--project-dir", str(proj_path)])
            elif raw_mp4.is_file():
                cmd.extend(["--source", str(raw_mp4)])
            else:
                st.error("Selected project has no media files.")
                st.stop()

        cmd.extend(["--template", template, "--limit", str(int(limit)), "--per-day", str(int(per_day)), "--timeout", str(int(timeout))])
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

        _run_streamed(cmd, label="Smart Clipping")

with tab_heatmap:
    st.markdown("### Most Replayed Highlights")
    st.caption("Extracts the most replayed moments from any YouTube video — ideal for gaming, sports, and music.")
    with st.container(border=True):
        hm_src = st.text_input(
            "YouTube URL or Local Video Path",
            placeholder="https://www.youtube.com/watch?v=...",
            key="hm_src",
        )
        h1, h2, h3, h4 = st.columns(4)
        hm_count = h1.number_input("Number of Clips", min_value=1, max_value=5, value=3, step=1)
        hm_dur = h2.number_input("Clip Length (sec)", min_value=15, max_value=180, value=62, step=5)
        hm_layout = h3.selectbox(
            "Framing",
            ["blur", "crop"],
            format_func=lambda v: "Full 16:9 + Blur (Gaming)" if v == "blur" else "Center 9:16 Crop",
        )
        hm_caps = h4.checkbox("3-Word Yellow Captions", value=False)

    if st.button("Extract Top Moments", type="primary"):
        if not hm_src.strip():
            st.warning("Enter a YouTube URL or video path.")
        else:
            cmd = [
                _python_bin(),
                str(BASE_DIR / "heatmap_clipper.py"),
                "--source",
                hm_src.strip(),
                "--count",
                str(int(hm_count)),
                "--duration",
                str(float(hm_dur)),
                "--layout",
                hm_layout,
                "--out-dir",
                str(GENERATED_DIR),
            ]
            if hm_caps:
                cmd.append("--captions")
            _run_streamed(cmd, label="Most Replayed Extraction")

with tab_ai:
    st.markdown("### 60s+ AI Story Shorts")
    st.caption("Generate original 60s+ vertical Shorts with narration, visuals, and 3-word yellow-highlight captions.")
    with st.container(border=True):
        topic = st.text_input(
            "Topic or Hook Idea",
            placeholder="Why Saturn in the 7th House Delays Marriage (Vedic Astrology)",
        )
        a1, a2 = st.columns(2)
        voice = a1.selectbox("Narrator Voice", ["Charon", "Kore", "Aoede", "Puck"])
        auto_upload = a2.checkbox("Auto-publish to YouTube Shorts + TikTok Inbox", value=False)

    if st.button("Generate 60s+ Short", type="primary"):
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
                str(GENERATED_DIR),
            ]
            if auto_upload:
                cmd.append("--upload")
            _run_streamed(cmd, label="AI Short Generation")

with tab_library:
    st.markdown("### Video Library & Publishing")
    videos = _list_library_videos()
    if not videos:
        st.info("No videos generated yet. Create clips in Smart Clipper, Most Replayed, or AI Story Shorts.")
    else:
        labels = {str(p): _video_label(p) for p in videos}
        chosen = st.selectbox("Select Video", list(labels.keys()), format_func=lambda k: labels[k])
        v_col, m_col = st.columns([1, 2], gap="large")
        with v_col:
            st.video(chosen)
            chosen_path = Path(chosen)
            st.download_button(
                "Download MP4",
                data=chosen_path.read_bytes(),
                file_name=chosen_path.name,
                mime="video/mp4",
                use_container_width=True,
            )
        with m_col:
            with st.container(border=True):
                title = st.text_input("Title", value=f"{Path(chosen).stem.replace('-', ' ').title()} #shorts")
                description = st.text_area(
                    "Description",
                    value="Watch till the end!\n\n#shorts #viral",
                    height=110,
                )
                tags = st.text_input("Hashtags / Tags (comma-separated)", value="shorts,viral,facts")
                u1, u2 = st.columns(2)
                yt_privacy = u1.selectbox("YouTube Visibility", ["public", "unlisted", "private"])
                tt_up_mode = u2.selectbox("TikTok Delivery", ["inbox", "direct"], key="lib_tt_mode")

                b1, b2, b3, b4 = st.columns(4)
                if b1.button("Publish YouTube", type="primary", use_container_width=True):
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
                        ],
                        label="YouTube Publish",
                    )
                if b2.button("Send to TikTok", use_container_width=True):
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
                        ],
                        label="TikTok Upload",
                    )
                if b3.button("Post Instagram", use_container_width=True):
                    _run_streamed(
                        [
                            _python_bin(),
                            str(BASE_DIR / "instagram_upload.py"),
                            "--file",
                            chosen,
                            "--tags",
                            tags,
                        ],
                        label="Instagram Reel",
                    )
                if b4.button("Post Facebook", use_container_width=True):
                    _run_streamed(
                        [
                            _python_bin(),
                            str(BASE_DIR / "facebook_upload.py"),
                            "--file",
                            chosen,
                            "--tags",
                            tags,
                        ],
                        label="Facebook Reel",
                    )

with tab_settings:
    st.markdown("### AI Models & API Keys")
    st.caption("Recommended for 4–6 GB RAM PCs/Cloud: select `gemini` and leave local Ollama off.")
    if not MPT_CONFIG.exists():
        st.warning("Studio configuration not initialized yet.")
    else:
        cfg_txt = MPT_CONFIG.read_text(encoding="utf-8")
        cur_llm = _read_toml_str(cfg_txt, "llm_provider", "gemini")
        cur_ollama_model = _read_toml_str(cfg_txt, "ollama_model_name", "qwen2.5:3b")
        cur_ollama_url = _read_toml_str(cfg_txt, "ollama_base_url", "http://localhost:11434/v1")
        cur_gemini_key = _read_toml_str(cfg_txt, "gemini_api_key", "")
        cur_pixabay_key = _read_toml_list_first(cfg_txt, "pixabay_api_keys")

        with st.container(border=True):
            s1, s2 = st.columns(2)
            with s1:
                llm_options = ["gemini", "ollama", "openai", "deepseek"]
                idx = llm_options.index(cur_llm) if cur_llm in llm_options else 0
                new_llm = st.selectbox("AI Provider", llm_options, index=idx)
                new_ollama_model = st.text_input("Local Ollama Model (8 GB+ RAM)", value=cur_ollama_model)
                new_ollama_url = st.text_input("Ollama URL", value=cur_ollama_url)
            with s2:
                new_gemini_key = st.text_input("Gemini API Key", value=cur_gemini_key, type="password")
                new_pixabay_key = st.text_input("Pixabay API Key (Stock Video)", value=cur_pixabay_key, type="password")

            if st.button("Save Settings", type="primary"):
                updated = _set_toml_str(cfg_txt, "llm_provider", new_llm)
                updated = _set_toml_str(updated, "ollama_model_name", new_ollama_model.strip())
                updated = _set_toml_str(updated, "ollama_base_url", new_ollama_url.strip())
                updated = _set_toml_str(updated, "gemini_api_key", new_gemini_key.strip())
                updated = _set_toml_list(updated, "pixabay_api_keys", new_pixabay_key)
                MPT_CONFIG.write_text(updated, encoding="utf-8")

                APP_SUPPORT.mkdir(parents=True, exist_ok=True)
                ac_settings_path = APP_SUPPORT / "settings.json"
                ac_data = {}
                if ac_settings_path.exists():
                    try:
                        ac_data = json.loads(ac_settings_path.read_text(encoding="utf-8"))
                    except Exception:
                        ac_data = {}
                api_cfg = ac_data.setdefault("api", {})
                api_cfg["api_provider"] = new_llm
                if new_llm == "gemini":
                    api_cfg["api_model"] = api_cfg.get("api_model") or "gemini-3.5-flash-lite"
                    api_cfg["api_base_url"] = ""
                elif new_llm == "ollama":
                    api_cfg["api_model"] = new_ollama_model.strip() or "qwen2.5:3b"
                    api_cfg["api_base_url"] = new_ollama_url.strip()
                keys_map = api_cfg.setdefault("api_keys", {})
                if new_gemini_key.strip():
                    keys_map["gemini"] = new_gemini_key.strip()
                ac_settings_path.write_text(json.dumps(ac_data, indent=2), encoding="utf-8")
                st.success("Settings saved across all tools.")

    st.markdown("### Connected Platform Credentials")
    APP_SUPPORT.mkdir(parents=True, exist_ok=True)
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            up_yt = st.file_uploader("YouTube OAuth JSON", type=["json"], key="up_yt")
            if up_yt is not None:
                (APP_SUPPORT / "youtube_client_secret.json").write_bytes(up_yt.read())
                st.success("YouTube credentials saved.")
            up_tt = st.file_uploader("TikTok Client JSON", type=["json"], key="up_tt")
            if up_tt is not None:
                (APP_SUPPORT / "tiktok_client.json").write_bytes(up_tt.read())
                st.success("TikTok credentials saved.")
        with c2:
            up_ig = st.file_uploader("Instagram / Facebook JSON", type=["json"], key="up_ig")
            if up_ig is not None:
                (APP_SUPPORT / "instagram_client.json").write_bytes(up_ig.read())
                st.success("Meta credentials saved.")
            up_cookies = st.file_uploader("YouTube Cookies (.txt for Cloud downloads)", type=["txt"], key="up_yt_cookies")
            if up_cookies is not None:
                cookie_path = APP_SUPPORT / "youtube_cookies.txt"
                cookie_path.write_bytes(up_cookies.read())
                os.chmod(cookie_path, 0o600)
                ytdlp_cfg = Path.home() / ".config" / "yt-dlp" / "config"
                ytdlp_cfg.parent.mkdir(parents=True, exist_ok=True)
                ytdlp_cfg.write_text(f"--cookies {cookie_path}\n", encoding="utf-8")
                st.success("YouTube cookies saved.")

with tab_health:
    st.markdown("### Connected Accounts & Diagnostics")
    creds = [
        ("YouTube", APP_SUPPORT / "youtube_token.json"),
        ("TikTok", APP_SUPPORT / "tiktok_token.json"),
        ("Instagram / Meta", APP_SUPPORT / "instagram_client.json"),
        ("YouTube Cookies", APP_SUPPORT / "youtube_cookies.txt"),
    ]
    cols = st.columns(len(creds))
    for col, (label, path) in zip(cols, creds):
        if path.exists():
            col.success(f"{label}: Connected")
        else:
            col.warning(f"{label}: Not Set")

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
        col.metric(f"{name} Published", count)

    if st.button("Run System Check"):
        _run_streamed([str(AUTOCLIP_DIR / ".venv" / ("Scripts" if IS_WINDOWS else "bin") / ("autoclip.exe" if IS_WINDOWS else "autoclip")), "doctor"], cwd=AUTOCLIP_DIR, label="System Check")

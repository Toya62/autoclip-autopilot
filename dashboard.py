#!/usr/bin/env python3
"""Unified Streamlit Control Center for AutoClip, AI Shorts, and Multi-Platform Uploaders."""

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
    page_title="AutoClip Control Center",
    page_icon="🎬",
    layout="wide",
)


def _python_bin() -> str:
    return str(AUTOCLIP_PYTHON) if AUTOCLIP_PYTHON.exists() else "python"


def _run_streamed(cmd: list[str], cwd: Path = BASE_DIR) -> int:
    """Run subprocess and stream stdout/stderr live into Streamlit."""
    st.caption(f"Running: `{' '.join(cmd)}`")
    log_box = st.empty()
    lines: list[str] = []
    env = os.environ.copy()
    if not IS_WINDOWS:
        ffmpeg_dir = "/Applications/AutoClip Desktop.app/Contents/Resources/resources/ffmpeg"
        if os.path.isdir(ffmpeg_dir):
            env["PATH"] = f"{ffmpeg_dir}{os.pathsep}{env.get('PATH', '')}"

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
        status_str = f"Done · {len(studio_clips)} clips"
    elif raw_mp4.is_file():
        status_str = f"Raw MP4 · {raw_mp4.stat().st_size / (1024*1024):.0f} MB"
    else:
        status_str = "Empty/Failed"
    short_id = p.name[:8]
    return f"{title[:50]} [{short_id} · {status_str}]" if title else f"{p.name} [{status_str}]"


def _video_label(p: Path) -> str:
    mb = f"{p.stat().st_size / (1024*1024):.1f} MB"
    script_json = p.parent / "script.json"
    if script_json.is_file():
        try:
            subj = str(json.loads(script_json.read_text(encoding="utf-8")).get("params", {}).get("video_subject") or "").strip()
            if subj:
                return f"{subj[:50]} / {p.name} ({mb})"
        except Exception:
            pass
    if p.parent.name == "studio":
        proj = p.parent.parent.parent
        return f"{_project_label(proj)} / {p.name} ({mb})"
    return f"{p.parent.name}/{p.name} ({mb})"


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


st.title("AutoClip & Shorts Control Center")
st.caption("Unified GUI for AutoClip clipping, AI Shorts, and YouTube / TikTok / IG / FB uploads")
with st.sidebar:
    st.markdown("### Studio Links")
    st.link_button("Open MoneyPrinterTurbo (:8501)", "http://localhost:8501")
    st.caption("Use MoneyPrinterTurbo for full 60s+ AI video rendering, then upload from Video Library here.")

tab_clip, tab_heatmap, tab_ai, tab_library, tab_settings, tab_health = st.tabs(
    ["Clip & Auto-Post", "Most Replayed Clipper", "AI Shorts", "Video Library & Upload", "Settings & Keys", "Health & Auth"]
)

with tab_clip:
    st.subheader("AutoClip Pipeline (`autopilot.py`)")
    with st.expander("Live Background Jobs (click Refresh Status)", expanded=False):
        if st.button("Refresh Status", key="refresh_jobs"):
            pass
        if not IS_WINDOWS:
            ps_out = subprocess.run(
                ["bash", "-lc", "ps -eo pid,pcpu,etime,command | grep -E 'autoclip|yt-dlp|ffmpeg' | grep -v grep"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            st.code(ps_out or "No active autoclip/yt-dlp/ffmpeg jobs.", language="text")
        projs = _list_autoclip_projects()
        if projs:
            latest = projs[0]
            parts = list((latest / "raw").glob("*.part"))
            if parts:
                mb = sum(p.stat().st_size for p in parts) / (1024 * 1024)
                st.info(f"Latest project `{latest.name}` downloading: {mb:.1f} MB")
        cli_log = APP_SUPPORT / "logs" / "cli.log"
        if cli_log.is_file():
            tail_lines = cli_log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
            st.caption("Latest AutoClip log (`cli.log`):")
            st.code("\n".join(tail_lines), language="text")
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
                proj_labels = {str(p): _project_label(p) for p in projects}
                selected_project = st.selectbox(
                    "AutoClip Project Directory",
                    proj_options,
                    format_func=lambda k: proj_labels.get(k, k),
                )
            else:
                selected_project = st.text_input("Project Directory Path")

    with col_opts:
        template = st.selectbox("Template (--template)", ["editorial", "street", "news", "cinema", "classic"])
        c1, c2, c3 = st.columns(3)
        limit = c1.number_input("Max Clips (--limit, 0=all)", min_value=0, value=0, step=1)
        per_day = c2.number_input("YT / Day (--per-day)", min_value=1, value=2, step=1)
        timeout = c3.number_input("Timeout (s)", min_value=300, value=7200, step=300)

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
            proj_path = Path(selected_project.strip())
            has_studio = (proj_path / "output" / "studio").is_dir() and any((proj_path / "output" / "studio").glob("*.mp4"))
            raw_mp4 = proj_path / "raw" / "input.mp4"
            if has_studio:
                cmd.extend(["--project-dir", str(proj_path)])
            elif raw_mp4.is_file():
                cmd.extend(["--source", str(raw_mp4)])
            else:
                st.error("Selected project has neither finished clips nor raw/input.mp4.")
                st.stop()

        cmd.extend(["--template", template])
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

with tab_heatmap:
    st.subheader("Most Replayed Peak Clipper (`heatmap_clipper.py`)")
    st.caption("Slices 60s+ Shorts from YouTube's Most Replayed heatmap peaks — works even on silent gaming videos.")
    hm_src = st.text_input(
        "YouTube URL or Local MP4 Path",
        placeholder="https://www.youtube.com/watch?v=...",
        key="hm_src",
    )
    h1, h2, h3, h4 = st.columns(4)
    hm_count = h1.number_input("Peak Clips", min_value=1, max_value=5, value=3, step=1)
    hm_dur = h2.number_input("Duration (s)", min_value=15, max_value=180, value=62, step=5)
    hm_layout = h3.selectbox("Layout", ["blur", "crop"], format_func=lambda v: "Full 16:9 + Blur (Gaming)" if v == "blur" else "Center 9:16 Crop")
    hm_caps = h4.checkbox("Add 3-Word Yellow Captions", value=False)

    if st.button("Extract Most Replayed Clips", type="primary"):
        if not hm_src.strip():
            st.warning("Enter a YouTube URL or MP4 path.")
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
            _run_streamed(cmd)

with tab_ai:
    st.subheader("60s+ AI Shorts (`ai_short.py`)")
    st.caption("For full visual MoneyPrinterTurbo WebUI (Pollinations + Pixabay + 3-word yellow ASS), open http://localhost:8501")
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
        labels = {str(p): _video_label(p) for p in videos}
        chosen = st.selectbox("Select Video", list(labels.keys()), format_func=lambda k: labels[k])
        v_col, m_col = st.columns([1, 2])
        with v_col:
            st.video(chosen)
            chosen_path = Path(chosen)
            st.download_button(
                "Download MP4 Locally",
                data=chosen_path.read_bytes(),
                file_name=chosen_path.name,
                mime="video/mp4",
                use_container_width=True,
            )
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

with tab_settings:
    st.subheader("LLM Model & API Keys Setup")
    st.caption("For 4 GB RAM PCs (Windows): choose `gemini` + paste Gemini API key (uses 0 MB local RAM; do not run Ollama).")
    if not MPT_CONFIG.exists():
        st.warning(f"Config not found at {MPT_CONFIG}. Run setup first.")
    else:
        cfg_txt = MPT_CONFIG.read_text(encoding="utf-8")
        cur_llm = _read_toml_str(cfg_txt, "llm_provider", "gemini")
        cur_ollama_model = _read_toml_str(cfg_txt, "ollama_model_name", "qwen2.5:3b")
        cur_ollama_url = _read_toml_str(cfg_txt, "ollama_base_url", "http://localhost:11434/v1")
        cur_gemini_key = _read_toml_str(cfg_txt, "gemini_api_key", "")
        cur_pixabay_key = _read_toml_list_first(cfg_txt, "pixabay_api_keys")

        s1, s2 = st.columns(2)
        with s1:
            llm_options = ["gemini", "ollama", "openai", "deepseek"]
            idx = llm_options.index(cur_llm) if cur_llm in llm_options else 0
            new_llm = st.selectbox("Primary LLM Provider (syncs AutoClip + MoneyPrinterTurbo)", llm_options, index=idx)
            new_ollama_model = st.text_input("Local Ollama Model (8 GB+ RAM only)", value=cur_ollama_model)
            new_ollama_url = st.text_input("Ollama Base URL", value=cur_ollama_url)
        with s2:
            new_gemini_key = st.text_input("Gemini API Key (recommended for 4 GB RAM)", value=cur_gemini_key, type="password")
            new_pixabay_key = st.text_input("Pixabay API Key (free stock video)", value=cur_pixabay_key, type="password")

        if st.button("Save Model & API Keys", type="primary"):
            updated = _set_toml_str(cfg_txt, "llm_provider", new_llm)
            updated = _set_toml_str(updated, "ollama_model_name", new_ollama_model.strip())
            updated = _set_toml_str(updated, "ollama_base_url", new_ollama_url.strip())
            updated = _set_toml_str(updated, "gemini_api_key", new_gemini_key.strip())
            updated = _set_toml_list(updated, "pixabay_api_keys", new_pixabay_key)
            MPT_CONFIG.write_text(updated, encoding="utf-8")

            # Also sync AutoClip settings.json so AutoClip uses the exact same provider & key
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
                api_cfg["api_model"] = api_cfg.get("api_model") or "gemini-3.8-flash"
                api_cfg["api_base_url"] = ""
            elif new_llm == "ollama":
                api_cfg["api_model"] = new_ollama_model.strip() or "qwen2.5:3b"
                api_cfg["api_base_url"] = new_ollama_url.strip()
            keys_map = api_cfg.setdefault("api_keys", {})
            if new_gemini_key.strip():
                keys_map["gemini"] = new_gemini_key.strip()
            ac_settings_path.write_text(json.dumps(ac_data, indent=2), encoding="utf-8")
            st.success("Saved to MoneyPrinterTurbo/config.toml AND AutoClip settings.json!")

    st.divider()
    st.markdown(f"**Upload OAuth JSONs** (saved to `{APP_SUPPORT}`)")
    APP_SUPPORT.mkdir(parents=True, exist_ok=True)
    up_yt = st.file_uploader("Upload youtube_client_secret.json", type=["json"], key="up_yt")
    if up_yt is not None:
        (APP_SUPPORT / "youtube_client_secret.json").write_bytes(up_yt.read())
        st.success("Saved youtube_client_secret.json")
    up_tt = st.file_uploader("Upload tiktok_client.json", type=["json"], key="up_tt")
    if up_tt is not None:
        (APP_SUPPORT / "tiktok_client.json").write_bytes(up_tt.read())
        st.success("Saved tiktok_client.json")
    up_ig = st.file_uploader("Upload instagram_client.json", type=["json"], key="up_ig")
    if up_ig is not None:
        (APP_SUPPORT / "instagram_client.json").write_bytes(up_ig.read())
        st.success("Saved instagram_client.json")
    up_cookies = st.file_uploader(
        "Upload youtube_cookies.txt (fixes 'Sign in to confirm you're not a bot' on Cloud)",
        type=["txt"],
        key="up_yt_cookies",
    )
    if up_cookies is not None:
        cookie_path = APP_SUPPORT / "youtube_cookies.txt"
        cookie_path.write_bytes(up_cookies.read())
        os.chmod(cookie_path, 0o600)
        ytdlp_cfg = Path.home() / ".config" / "yt-dlp" / "config"
        ytdlp_cfg.parent.mkdir(parents=True, exist_ok=True)
        ytdlp_cfg.write_text(f"--cookies {cookie_path}\n", encoding="utf-8")
        st.success(f"Saved {cookie_path} and enabled in {ytdlp_cfg}")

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

    if not IS_WINDOWS and (AUTOCLIP_DIR / "clip.sh").exists():
        if st.button("Run AutoClip Doctor (./clip.sh doctor)"):
            _run_streamed(["./clip.sh", "doctor"], cwd=AUTOCLIP_DIR)

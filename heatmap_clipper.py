#!/usr/bin/env python3
"""Slice 60s+ vertical Shorts from YouTube 'Most replayed' heatmap peaks (or evenly spaced fallback)."""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
GENERATED_DIR = BASE_DIR / "generated"
IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    _DEFAULT_DATA = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "AutoClip"
else:
    _DEFAULT_DATA = (
        Path.home() / "Library" / "Application Support" / "AutoClip"
        if platform.system() == "Darwin"
        else Path.home() / ".local" / "share" / "AutoClip"
    )
DATA_DIR = Path(os.getenv("AUTOCLIP_DATA_DIR") or _DEFAULT_DATA)


def _find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    mac_ff = "/Applications/AutoClip Desktop.app/Contents/Resources/resources/ffmpeg/ffmpeg"
    if os.path.exists(mac_ff):
        return mac_ff
    raise FileNotFoundError("ffmpeg not found")


def _yt_opts(extra: dict | None = None) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": False,
        "retries": 5,
        "fragment_retries": 5,
    }
    if shutil.which("node"):
        opts["js_runtimes"] = {"node": {}}
        opts["remote_components"] = ["ejs:github"]
    ck = DATA_DIR / "youtube_cookies.txt"
    if ck.is_file():
        opts["cookiefile"] = str(ck)
    if extra:
        opts.update(extra)
    return opts


def pick_peak_windows(heatmap: list[dict] | None, total_dur: float, clip_dur: float, count: int) -> list[tuple[float, float, float]]:
    """Return [(start, end, score), ...] for top non-overlapping replay peaks."""
    if total_dur <= clip_dur:
        return [(0.0, max(5.0, total_dur), 1.0)]

    selected: list[tuple[float, float, float]] = []
    if heatmap:
        ranked = sorted(heatmap, key=lambda x: float(x.get("value", 0.0)), reverse=True)
        for item in ranked:
            mid = (float(item["start_time"]) + float(item["end_time"])) / 2.0
            start = max(0.0, min(mid - clip_dur * 0.35, total_dur - clip_dur))
            end = start + clip_dur
            if any(abs(start - s) < clip_dur + 10.0 for s, _, _ in selected):
                continue
            selected.append((start, end, float(item.get("value", 0.0))))
            if len(selected) >= count:
                break

    if not selected:
        # Fallback: evenly spaced timestamps when video has no heatmap
        usable = max(1.0, total_dur - clip_dur)
        for i in range(count):
            frac = (i + 1) / (count + 1)
            start = usable * frac
            selected.append((start, start + clip_dur, 0.0))

    selected.sort(key=lambda x: x[0])
    return selected


def _probe_duration(ffmpeg: str, video_path: Path) -> float:
    ffprobe = str(Path(ffmpeg).with_name("ffprobe" + (".exe" if IS_WINDOWS else "")))
    if not os.path.exists(ffprobe):
        ffprobe = shutil.which("ffprobe") or "ffprobe"
    out = subprocess.check_output(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(video_path)],
        text=True,
    ).strip()
    return float(out)


def _fmt_ass(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _esc_ass(t: str) -> str:
    return t.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def _build_ass_for_clip(ffmpeg: str, clip_mp4: Path, ass_path: Path, model) -> bool:
    wav_path = clip_mp4.with_suffix(".wav")
    subprocess.run(
        [ffmpeg, "-y", "-i", str(clip_mp4), "-vn", "-ac", "1", "-ar", "16000", str(wav_path)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    segs, _ = model.transcribe(str(wav_path), word_timestamps=True)
    wav_path.unlink(missing_ok=True)

    words = []
    for seg in segs:
        for w in (seg.words or []):
            tok = (w.word or "").strip()
            if tok:
                words.append([float(w.start), float(w.end), tok])
    if not words:
        return False

    merged = []
    for w in words:
        if merged and (re.fullmatch(r"[.,!?;:%)\]]+", w[2]) or re.match(r"^,\d+", w[2])):
            merged[-1][1] = max(merged[-1][1], w[1])
            merged[-1][2] += w[2]
        else:
            merged.append(w)

    chunks, cur, chars = [], [], 0
    for w in merged:
        add = len(w[2]) + (1 if cur else 0)
        if cur and (len(cur) >= 3 or chars + add > 18):
            chunks.append(cur)
            cur, chars = [w], len(w[2])
        else:
            cur.append(w)
            chars += add
    if cur:
        chunks.append(cur)

    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n"
        "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Be Vietnam Pro Bold,78,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        "1,0,0,0,100,100,0,0,1,5,2,2,70,70,420,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = []
    for ch in chunks:
        for j, act in enumerate(ch):
            s = act[0]
            e = ch[j + 1][0] if j + 1 < len(ch) else act[1]
            if e <= s:
                e = s + 0.08
            parts = [
                (r"{\c&H0000FFFF&}" + _esc_ass(it[2]) + r"{\c&H00FFFFFF&}") if k == j else _esc_ass(it[2])
                for k, it in enumerate(ch)
            ]
            events.append(f"Dialogue: 0,{_fmt_ass(s)},{_fmt_ass(e)},Default,,0,0,0,,{' '.join(parts)}")
    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Slice 60s+ Shorts from YouTube Most Replayed heatmap")
    parser.add_argument("--source", required=True, help="YouTube URL or local MP4 path")
    parser.add_argument("--count", type=int, default=3, help="Number of clips (default 3)")
    parser.add_argument("--duration", type=float, default=62.0, help="Clip duration seconds (default 62)")
    parser.add_argument("--layout", choices=["blur", "crop"], default="blur", help="blur=Full 16:9+Blur, crop=Center 9:16")
    parser.add_argument("--captions", action="store_true", help="Burn 3-word yellow-highlight captions via Whisper")
    parser.add_argument("--out-dir", type=Path, default=GENERATED_DIR)
    args = parser.parse_args()

    ffmpeg = _find_ffmpeg()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="heatmap-"))

    try:
        src_path = Path(args.source)
        heatmap = None
        slug = "video"

        if src_path.is_file():
            video_file = src_path
            slug = re.sub(r"[^a-z0-9]+", "-", src_path.stem.lower()).strip("-")[:40] or "video"
            total_dur = _probe_duration(ffmpeg, video_file)
            print(f"Local source: {video_file} ({total_dur:.1f}s)")
        else:
            import yt_dlp

            print(f"Inspecting YouTube metadata + heatmap: {args.source}")
            with yt_dlp.YoutubeDL(_yt_opts()) as ydl:
                info = ydl.extract_info(args.source, download=False)
            title = str(info.get("title") or "youtube-clip")
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "youtube-clip"
            heatmap = info.get("heatmap")
            total_dur = float(info.get("duration") or 0.0)
            print(f"Title: {title} | Duration: {total_dur:.1f}s | Heatmap points: {len(heatmap or [])}")

            dl_path = tmp_dir / "source.mp4"
            dl_opts = _yt_opts({
                "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
                "merge_output_format": "mp4",
                "outtmpl": str(dl_path),
                "quiet": False,
            })
            with yt_dlp.YoutubeDL(dl_opts) as ydl:
                ydl.download([args.source])
            video_file = dl_path

        windows = pick_peak_windows(heatmap, total_dur, args.duration, args.count)
        print(f"Selected {len(windows)} windows:")
        for idx, (st, et, score) in enumerate(windows, 1):
            print(f"  Peak {idx}: {st:.1f}s -> {et:.1f}s (replay score={score:.2f})")

        whisper_model = None
        if args.captions:
            from faster_whisper import WhisperModel
            hub_dir = DATA_DIR / "whisper-models" / "hub"
            whisper_model = WhisperModel(
                "base",
                device="cpu",
                compute_type="int8",
                download_root=str(hub_dir) if hub_dir.exists() else None,
            )

        fonts_dir = BASE_DIR.parent / "MoneyPrinterTurbo" / "resource" / "fonts"
        vf = (
            "[0:v]split=2[bg][fg];[bg]scale=270:480:force_original_aspect_ratio=increase,"
            "crop=270:480,gblur=sigma=6,scale=1080:1920[b];[fg]scale=1080:-2[f];[b][f]overlay=(W-w)/2:(H-h)/2"
            if args.layout == "blur"
            else "crop=ih*9/16:ih,scale=1080:1920"
        )

        for idx, (st, et, _) in enumerate(windows, 1):
            out_mp4 = args.out_dir / f"{slug}-peak-{idx}.mp4"
            raw_clip = tmp_dir / f"raw-{idx}.mp4"
            cmd = [ffmpeg, "-y", "-ss", f"{st:.2f}", "-t", f"{et - st:.2f}", "-i", str(video_file)]
            if args.layout == "blur":
                cmd.extend(["-filter_complex", vf])
            else:
                cmd.extend(["-vf", vf])
            cmd.extend([
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", str(raw_clip), "-loglevel", "error",
            ])
            subprocess.run(cmd, check=True)

            if args.captions and whisper_model is not None:
                ass_path = tmp_dir / f"sub-{idx}.ass"
                if _build_ass_for_clip(ffmpeg, raw_clip, ass_path, whisper_model):
                    sub_filter = f"ass={ass_path}:fontsdir={fonts_dir}" if fonts_dir.is_dir() else f"ass={ass_path}"
                    subprocess.run([
                        ffmpeg, "-y", "-i", str(raw_clip), "-vf", sub_filter,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                        "-c:a", "copy", str(out_mp4), "-loglevel", "error",
                    ], check=True)
                else:
                    shutil.move(str(raw_clip), str(out_mp4))
            else:
                shutil.move(str(raw_clip), str(out_mp4))
            print(f"Rendered: {out_mp4}")

        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

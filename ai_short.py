#!/usr/bin/env python3
"""Generate 60s+ 9:16 English AI/Tech Shorts (Gemini/Ollama script -> Gemini TTS -> faster-whisper ASS -> Pixabay + FFmpeg)."""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import wave
from pathlib import Path

import requests
from faster_whisper import WhisperModel
from google import genai
from google.genai import types

APP_DIR = Path(os.getenv("AUTOCLIP_DATA_DIR") or (Path.home() / "Library" / "Application Support" / "AutoClip"))
SETTINGS_PATH = APP_DIR / "settings.json"
MPT_ROOT = Path("/Users/toya/.gemini/antigravity/scratch/MoneyPrinterTurbo")
FFMPEG = "/Applications/AutoClip Desktop.app/Contents/Resources/resources/ffmpeg/ffmpeg"
if not Path(FFMPEG).exists():
    FFMPEG = "ffmpeg"


def load_keys() -> tuple[str, str]:
    gemini_key = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))["api"]["api_keys"]["gemini"]
    pixabay_key = ""
    cfg_toml = MPT_ROOT / "config.toml"
    if cfg_toml.is_file():
        m = re.search(r'pixabay_api_keys\s*=\s*\["([^"]+)"', cfg_toml.read_text(encoding="utf-8"))
        if m:
            pixabay_key = m.group(1)
    pixabay_key = os.getenv("PIXABAY_API_KEY") or pixabay_key
    if not pixabay_key:
        raise RuntimeError("Missing Pixabay API key")
    return gemini_key, pixabay_key


def generate_plan(client: genai.Client, topic: str) -> dict:
    prompt = (
        f"Create a high-retention 65-second YouTube Shorts / TikTok script in English on: {topic}\n"
        "Target 165-185 words (so narration is 62-72 seconds, qualifying for 60s+ Creator Rewards).\n"
        "Start with a punchy 1-sentence hook in the first 3 seconds, deliver 3 concrete insights/tools, "
        "and end with a short comment CTA.\n"
        "Return ONLY valid JSON with keys:\n"
        '{"title": "<60 chars", "description": "2 short lines", "tags": ["AI","Tech","AITools","Productivity"], '
        '"script": "plain spoken narration only, no stage directions", '
        '"terms": ["6 short stock video search queries, 2-3 words each"]}'
    )
    try:
        r = client.models.generate_content(
            model="gemini-3.8-flash",
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        return json.loads(r.text)
    except Exception as e:
        print(f"Gemini text failed ({e}), falling back to local Ollama qwen2.5:3b...", file=sys.stderr)
        resp = requests.post(
            "http://localhost:11434/v1/chat/completions",
            json={
                "model": "qwen2.5:3b",
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
            },
            timeout=120,
        )
        resp.raise_for_status()
        return json.loads(resp.json()["choices"][0]["message"]["content"])


def generate_tts(client: genai.Client, script: str, voice: str, out_wav: Path) -> float:
    resp = client.models.generate_content(
        model="gemini-2.5-flash-preview-tts",
        contents=f"Read in a crisp, confident, engaging YouTube Shorts narrator pace:\n\n{script}",
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                )
            ),
        ),
    )
    pcm = resp.candidates[0].content.parts[0].inline_data.data
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(pcm)
    return len(pcm) / (24000 * 2)


def build_ass(wav_path: Path, out_ass: Path) -> None:
    models_dir = str(APP_DIR / "whisper-models" / "hub")
    model = WhisperModel("base", device="cpu", compute_type="int8", download_root=models_dir)
    segments, _ = model.transcribe(str(wav_path), language="en", word_timestamps=True)
    words = []
    for seg in segments:
        if seg.words:
            words.extend(seg.words)

    def fmt_ass(sec: float) -> str:
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60
        return f"{h}:{m:02d}:{s:05.2f}"

    # Chunk by max 3 words AND max 18 chars, breaking at punctuation (AutoClip style)
    chunks, current = [], []
    for w in words:
        tok = w.word.strip()
        if not tok:
            continue
        chars = sum(len(x.word.strip()) + 1 for x in current) + len(tok)
        if current and (len(current) >= 3 or chars > 18 or current[-1].word.strip()[-1:] in ".?!,;:"):
            chunks.append(current)
            current = []
        current.append(w)
    if current:
        chunks.append(current)

    events = []
    for chunk in chunks:
        for idx, active in enumerate(chunk):
            t0 = active.start
            t1 = chunk[idx + 1].start if idx + 1 < len(chunk) else max(active.start + 0.25, active.end)
            if t1 - t0 < 0.04:
                continue
            parts = []
            for j, w in enumerate(chunk):
                txt = w.word.strip()
                if j == idx:
                    parts.append(r"{\c&H0000FFFF&}" + txt + r"{\c&H00FFFFFF&}")
                else:
                    parts.append(txt)
            events.append(f"Dialogue: 0,{fmt_ass(t0)},{fmt_ass(t1)},Default,,0,0,0,,{' '.join(parts)}")

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,82,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,440,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def fetch_pixabay_clips(api_key: str, terms: list[str], cache_dir: Path, needed_sec: float) -> list[Path]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    total_dur = 0.0
    for term in terms:
        if total_dur >= needed_sec + 8:
            break
        r = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": api_key, "q": term, "per_page": 5, "safesearch": "true"},
            timeout=20,
        )
        if not r.ok:
            continue
        for hit in r.json().get("hits") or []:
            vids = hit.get("videos") or {}
            best = vids.get("medium") or vids.get("small") or vids.get("large")
            if not best or not best.get("url"):
                continue
            dst = cache_dir / f"pix_{hit['id']}.mp4"
            if not dst.exists():
                with requests.get(best["url"], stream=True, timeout=60) as dl:
                    dl.raise_for_status()
                    with dst.open("wb") as f:
                        for chunk in dl.iter_content(65536):
                            f.write(chunk)
            clips.append(dst)
            total_dur += min(6.0, float(hit.get("duration") or 5.0))
            if total_dur >= needed_sec + 8:
                break
    if not clips:
        raise RuntimeError("No Pixabay clips found for terms")
    return clips


def render_video(clips: list[Path], wav_path: Path, ass_path: Path, bgm: Path | None, duration: float, out_mp4: Path) -> None:
    tmp_dir = out_mp4.parent / "seg_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    seg_files: list[Path] = []
    for idx, src in enumerate(clips):
        seg = tmp_dir / f"seg_{idx:02d}.mp4"
        subprocess.run(
            [
                FFMPEG, "-y", "-i", str(src), "-t", "5.5",
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1",
                "-an", "-c:v", "h264_videotoolbox", "-b:v", "5M", str(seg),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        seg_files.append(seg)

    concat_txt = tmp_dir / "concat.txt"
    looped = []
    est = 0.0
    while est < duration + 2:
        for s in seg_files:
            looped.append(f"file '{s}'")
            est += 5.5
            if est >= duration + 2:
                break
    concat_txt.write_text("\n".join(looped) + "\n", encoding="utf-8")

    ass_esc = str(ass_path).replace(":", "\\:")
    cmd = [FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-i", str(wav_path)]
    if bgm and bgm.exists():
        cmd += ["-stream_loop", "-1", "-i", str(bgm), "-filter_complex",
                f"[0:v]ass={ass_esc}[v];[1:a]volume=1.15[vo];[2:a]volume=0.09[bg];[vo][bg]amix=inputs=2:duration=first:dropout_transition=2[a]"]
    else:
        cmd += ["-filter_complex", f"[0:v]ass={ass_esc}[v];[1:a]volume=1.15[a]"]

    cmd += ["-map", "[v]", "-map", "[a]", "-t", f"{duration + 0.3:.2f}",
            "-c:v", "h264_videotoolbox", "-b:v", "6M", "-c:a", "aac", "-b:a", "192k", str(out_mp4)]
    subprocess.run(cmd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate 60s+ English AI Short")
    parser.add_argument("--topic", required=True, help="Video topic")
    parser.add_argument("--voice", default="Charon", help="Gemini TTS voice (Charon, Kore, Aoede, Puck)")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent / "generated")
    parser.add_argument("--upload", action="store_true", help="Upload to YouTube Shorts + TikTok Inbox")
    args = parser.parse_args()

    gemini_key, pixabay_key = load_keys()
    client = genai.Client(api_key=gemini_key)

    slug = re.sub(r"[^a-zA-Z0-9]+", "-", args.topic.lower()).strip("-")[:40] or "short"
    job_dir = args.out_dir / slug
    job_dir.mkdir(parents=True, exist_ok=True)

    print("1/4 Generating 60s+ script...")
    plan = generate_plan(client, args.topic)
    print("Title:", plan["title"])

    wav_path = job_dir / "voice.wav"
    print("2/4 Generating Gemini TTS audio...")
    dur = generate_tts(client, plan["script"], args.voice, wav_path)
    print(f"Audio duration: {dur:.1f}s")

    ass_path = job_dir / "captions.ass"
    print("3/4 Aligning captions with faster-whisper...")
    build_ass(wav_path, ass_path)

    print("4/4 Fetching Pixabay clips & rendering 1080x1920...")
    clips = fetch_pixabay_clips(pixabay_key, plan["terms"], job_dir / "cache", dur)
    songs = sorted((MPT_ROOT / "resource" / "songs").glob("*.mp3"))
    bgm = random.choice(songs) if songs else None
    out_mp4 = job_dir / f"{slug}.mp4"
    render_video(clips, wav_path, ass_path, bgm, dur, out_mp4)

    manifest = {
        out_mp4.name: {
            "title": plan["title"],
            "description": plan["description"],
            "tags": plan.get("tags") or ["AI", "Tech", "AITools"],
        }
    }
    (job_dir / "upload_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Ready:", out_mp4)

    if args.upload:
        root = Path(__file__).resolve().parent
        subprocess.run([sys.executable, str(root / "youtube_upload.py"), "--file", str(out_mp4)], check=False)
        subprocess.run([sys.executable, str(root / "tiktok_upload.py"), "--file", str(out_mp4), "--mode", "inbox"], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())

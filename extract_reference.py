#!/usr/bin/env python3
"""Extract a clean voice sample from a reference video (stdlib + ffmpeg).

  python extract_reference.py VIDEO --out DIR [--max-seconds 20] [--min-seconds 6]

Writes DIR/reference_full.wav (all audio, mono 24 kHz) and
DIR/reference_sample.wav (densest continuous speech window, up to --max-seconds).
Prints JSON: sample path, start, duration, speech_seconds, mean_volume_db, warnings.
It does not denoise or process the sample - fidelity matters for cloning.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd, capture_stderr=False):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        die(f"ffmpeg failed: {p.stderr[-500:]}")
    return p.stderr if capture_stderr else p.stdout


def speech_intervals(wav, total, noise_db=-35, min_sil=0.35):
    log = run(["ffmpeg", "-hide_banner", "-i", wav, "-af",
               f"silencedetect=noise={noise_db}dB:d={min_sil}", "-f", "null", "-"],
              capture_stderr=True)
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    sil = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else total
        sil.append((max(0.0, s), min(total, e)))
    speech, cur = [], 0.0
    for s, e in sil:
        if s - cur > 0.15:
            speech.append((cur, s))
        cur = e
    if total - cur > 0.15:
        speech.append((cur, total))
    return speech


def best_window(speech, max_s, max_gap=1.5):
    best, best_score = None, -1.0
    for i, (s0, e0) in enumerate(speech):
        end, voiced = e0, e0 - s0
        for j in range(i + 1, len(speech)):
            s, e = speech[j]
            if s - end > max_gap or e - s0 > max_s:
                break
            voiced += e - s
            end = e
        span = min(end - s0, max_s)
        score = min(voiced, span)
        if score > best_score:
            best, best_score = (s0, span, min(voiced, span)), score
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-seconds", type=float, default=20.0)
    ap.add_argument("--min-seconds", type=float, default=6.0)
    a = ap.parse_args()

    for t in ("ffmpeg", "ffprobe"):
        if not shutil.which(t):
            die(f"{t} not found. Install FFmpeg (python scripts/setup.py).")
    if not os.path.isfile(a.video):
        die(f"file not found: {a.video}")
    os.makedirs(a.out, exist_ok=True)

    full = os.path.join(a.out, "reference_full.wav")
    sample = os.path.join(a.out, "reference_sample.wav")
    run(["ffmpeg", "-y", "-v", "error", "-i", a.video, "-vn", "-ac", "1", "-ar", "24000",
         "-c:a", "pcm_s16le", full])
    total = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                       "-of", "default=nw=1:nk=1", full]).strip() or 0)
    if total <= 0:
        die("no audio stream found in the video")

    warnings = []
    speech = speech_intervals(full, total)
    speech_total = sum(e - s for s, e in speech)
    if not speech or speech_total < 1.0:
        die("could not find speech in this video (silent or too quiet?)")

    win = best_window(speech, a.max_seconds)
    start, span, voiced = win
    if span < a.min_seconds:
        # fall back to the first stretch of the file with enough audio
        start, span = 0.0, min(total, a.max_seconds)
        warnings.append(f"no continuous speech window >= {a.min_seconds:.0f}s; used the first "
                        f"{span:.0f}s instead")
    if voiced < 5.0:
        warnings.append(f"only {voiced:.1f}s of actual speech in the sample - a longer, "
                        f"continuous clip (10-20 s) will clone better")
    if speech_total / total < 0.35:
        warnings.append("less than 35% of the video is speech - check for music/noise-heavy audio")

    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{span:.3f}",
         "-i", full, "-c:a", "pcm_s16le", sample])

    vol = run(["ffmpeg", "-hide_banner", "-i", sample, "-af", "volumedetect", "-f", "null", "-"],
              capture_stderr=True)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", vol)
    mean_db = float(m.group(1)) if m else None
    if mean_db is not None and mean_db < -38:
        warnings.append(f"sample is very quiet (mean {mean_db:.0f} dB); cloning may be poor")

    print(json.dumps({"ok": True, "sample": sample, "full": full, "start": round(start, 2),
                      "duration": round(span, 2), "speech_seconds": round(voiced, 2),
                      "video_audio_seconds": round(total, 2), "mean_volume_db": mean_db,
                      "warnings": warnings}, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check everything the voice-clone-video-maker pipeline needs. Prints JSON + a readable list.
Exit code 0 = all required items OK, 1 = something required is missing."""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("VOICESTUDIO_URL", "http://localhost:3900").rstrip("/")
KEY = os.environ.get("VOICESTUDIO_API_KEY") or os.environ.get("OMNIVOICE_API_KEY")
NODE_MIN = (22, 19)
checks = []


def add(name, ok, detail="", required=True, fix=""):
    checks.append({"name": name, "ok": bool(ok), "required": required, "detail": detail, "fix": fix})


def out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20, shell=(os.name == "nt")).stdout.strip()
    except Exception:
        return ""


# python
add("python >= 3.8", sys.version_info >= (3, 8), sys.version.split()[0])

# node
node = shutil.which("node")
v = out(["node", "--version"]) if node else ""
m = re.match(r"v(\d+)\.(\d+)", v)
node_ok = bool(m) and (int(m.group(1)), int(m.group(2))) >= NODE_MIN
add("node >= 22.19 (HyperFrames)", node_ok, v or "not found",
    fix="Install Node.js 22.19+ (https://nodejs.org) or run: python scripts/setup.py")
add("npx", bool(shutil.which("npx")), "", fix="Comes with Node.js")

# ffmpeg
add("ffmpeg", bool(shutil.which("ffmpeg")), shutil.which("ffmpeg") or "not found",
    fix="Install FFmpeg (winget install Gyan.FFmpeg / brew install ffmpeg / apt install ffmpeg)")
add("ffprobe", bool(shutil.which("ffprobe")), shutil.which("ffprobe") or "not found",
    fix="Ships with FFmpeg")

# VoiceStudio
vs_ok, vs_detail, voices = False, f"{BASE} not reachable", None
for path in ("/health", "/v1/audio/voices"):
    try:
        req = urllib.request.Request(BASE + path)
        if KEY:
            req.add_header("Authorization", f"Bearer {KEY}")
        with urllib.request.urlopen(req, timeout=5) as r:
            vs_ok, vs_detail = True, f"{BASE}{path} -> {r.status}"
            break
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            vs_ok, vs_detail = False, f"{BASE} needs credentials (HTTP {e.code}); set VOICESTUDIO_API_KEY"
            break
    except Exception:
        continue
add("VoiceStudio backend running", vs_ok, vs_detail,
    fix="Launch the VoiceStudio app / container (default port 3900), or run: python scripts/setup.py")

# HyperFrames skills (non-fatal: `npx hyperframes init` installs them into a project too)
dirs = [os.path.expanduser("~/.gemini/antigravity/skills"), os.path.expanduser("~/.agents/skills"),
        os.path.expanduser("~/.claude/skills"), os.path.abspath(".agent/skills"),
        os.path.abspath(".agents/skills"), os.path.abspath(".claude/skills")]
found = []
for d in dirs:
    if os.path.isdir(d):
        found += [os.path.join(d, n) for n in os.listdir(d) if n.lower().startswith("hyperframes")]
add("HyperFrames skills installed", bool(found), ", ".join(found[:3]) or "not found", required=False,
    fix="npx skills add heygen-com/hyperframes   (or `npx hyperframes init <name>` installs them in the project)")

required_ok = all(c["ok"] for c in checks if c["required"])
print(json.dumps({"ok": required_ok, "voicestudio_url": BASE, "checks": checks}, indent=2))
for c in checks:
    mark = "OK  " if c["ok"] else ("MISS" if c["required"] else "warn")
    line = f"[{mark}] {c['name']}" + (f" - {c['detail']}" if c["detail"] else "")
    if not c["ok"] and c["fix"]:
        line += f"\n        fix: {c['fix']}"
    print(line, file=sys.stderr)
sys.exit(0 if required_ok else 1)

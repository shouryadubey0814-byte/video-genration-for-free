#!/usr/bin/env python3
"""VoiceStudio client for the voice-clone-video-maker skill (Python stdlib only).

Talks to a *running* VoiceStudio backend (default http://localhost:3900).
Machine-readable JSON goes to stdout; human progress goes to stderr.

Commands
  health                         Is the backend up?
  voices                         List voices / saved profiles / engines
  clone   --name N --audio WAV   Create a voice profile from a reference clip
  speak   --voice ID (--text T | --text-file F | --scenes F) --out WAV [--timing JSON]
  transcribe --audio WAV [--out JSON] [--language hi]
  verify  --audio WAV --script TXT
Env: VOICESTUDIO_URL, VOICESTUDIO_API_KEY (or OMNIVOICE_API_KEY), VOICESTUDIO_TIMEOUT (seconds)
"""
import argparse
import difflib
from http.client import HTTPException
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("VOICESTUDIO_URL", "http://localhost:3900").rstrip("/")
TIMEOUT = int(os.environ.get("VOICESTUDIO_TIMEOUT", "900"))  # CPU-only first runs are slow
API_KEY = os.environ.get("VOICESTUDIO_API_KEY") or os.environ.get("OMNIVOICE_API_KEY")


def log(*a):
    print(*a, file=sys.stderr)


def die(msg, code=1):
    log(f"ERROR: {msg}")
    sys.exit(code)


# ----------------------------------------------------------------- http
def _headers(extra=None):
    h = {"Accept": "*/*"}
    if API_KEY:
        h["Authorization"] = f"Bearer {API_KEY}"
    if extra:
        h.update(extra)
    return h


def call(method, path, body=None, headers=None, timeout=None):
    url = path if path.startswith("http") else BASE + path
    req = urllib.request.Request(url, data=body, method=method, headers=_headers(headers))
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:800]
        if e.code in (401, 403):
            die(f"{e.code} auth failure on {path}. Set VOICESTUDIO_API_KEY. ({detail})")
        die(f"HTTP {e.code} on {method} {path}: {detail}")
    except urllib.error.URLError as e:
        die(f"Cannot reach VoiceStudio at {BASE} ({e.reason}). Launch the app/container "
            f"or set VOICESTUDIO_URL. Run: python scripts/preflight.py")
    except TimeoutError:
        die(f"Timed out after {timeout or TIMEOUT}s on {path}. First runs download models; "
            f"raise VOICESTUDIO_TIMEOUT and retry once.")
    except (HTTPException, ConnectionError, OSError) as e:
        die(f"Connection to VoiceStudio dropped during {method} {path} ({type(e).__name__}: {e}). "
            f"The backend may have crashed or be out of memory - check its logs/app window, "
            f"then retry once. Don't resubmit in a loop.")


def get_json(path):
    _, data, _ = call("GET", path, timeout=30)
    try:
        return json.loads(data)
    except ValueError:
        die(f"{path} did not return JSON")


def multipart(fields, files):
    """fields: list[(name, str)]; files: list[(name, filepath)] -> (body, content_type)"""
    boundary = "----vsboundary" + uuid.uuid4().hex
    parts = []
    for name, value in fields:
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    for name, path in files:
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as f:
            blob = f.read()
        parts.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
             f'filename="{os.path.basename(path)}"\r\nContent-Type: {ctype}\r\n\r\n').encode()
            + blob + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


# ----------------------------------------------------------------- ffmpeg helpers
def need(tool):
    if not shutil.which(tool):
        die(f"{tool} not found on PATH (install FFmpeg). Run: python scripts/setup.py")


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        die(f"command failed: {' '.join(cmd[:4])} ...\n{p.stderr[-600:]}")
    return p


def duration(path):
    need("ffprobe")
    p = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path])
    try:
        return float(p.stdout.strip())
    except ValueError:
        die(f"{path} is not valid audio (ffprobe could not read a duration)")


def normalize_wav(src, dst, rate=48000):
    need("ffmpeg")
    run(["ffmpeg", "-y", "-v", "error", "-i", src, "-ac", "1", "-ar", str(rate),
         "-c:a", "pcm_s16le", dst])


def silence_wav(dst, seconds, rate=48000):
    need("ffmpeg")
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={rate}:cl=mono",
         "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", dst])


def concat_wavs(paths, dst):
    need("ffmpeg")
    with tempfile.TemporaryDirectory() as td:
        lst = os.path.join(td, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for p in paths:
                f.write("file '" + os.path.abspath(p).replace("'", r"'\''") + "'\n")
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
             "-c:a", "pcm_s16le", dst])


# ----------------------------------------------------------------- commands
def cmd_health(a):
    for path in ("/health", "/v1/audio/voices"):
        try:
            req = urllib.request.Request(BASE + path, headers=_headers())
            with urllib.request.urlopen(req, timeout=10) as r:
                print(json.dumps({"ok": True, "url": BASE, "checked": path, "status": r.status}))
                return
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                die(f"VoiceStudio is up at {BASE} but needs credentials (HTTP {e.code}). "
                    f"Set VOICESTUDIO_API_KEY.")
        except Exception:
            continue
    die(f"VoiceStudio is not reachable at {BASE}. Launch the app/container or set VOICESTUDIO_URL.")


def cmd_voices(a):
    data = get_json("/v1/audio/voices")
    print(json.dumps(data, ensure_ascii=False, indent=2))


# ---- clone: discover the native profile-creation endpoint from /openapi.json
def _resolve(schema, spec, depth=0):
    if not isinstance(schema, dict) or depth > 6:
        return schema or {}
    if "$ref" in schema:
        node = spec
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node.get(part, {})
        return _resolve(node, spec, depth + 1)
    for key in ("allOf",):
        if key in schema:
            merged = {"properties": {}, "required": []}
            for sub in schema[key]:
                sub = _resolve(sub, spec, depth + 1)
                merged["properties"].update(sub.get("properties", {}))
                merged["required"] += sub.get("required", [])
            return merged
    return schema


def _candidates(spec):
    out = []
    for path, item in spec.get("paths", {}).items():
        op = item.get("post")
        if not op:
            continue
        content = (op.get("requestBody") or {}).get("content", {})
        if "multipart/form-data" not in content:
            continue
        hay = " ".join([path, op.get("summary", ""), op.get("operationId", ""),
                        " ".join(op.get("tags", []))]).lower()
        score = 0
        score += 3 if "clone" in hay else 0
        score += 2 if "profile" in hay else 0
        score += 1 if "voice" in hay else 0
        for bad in ("dub", "story", "audiobook", "design", "transcri", "translat",
                    "speech", "project", "batch", "export", "import", "isolate", "diariz"):
            score -= 3 if bad in hay else 0
        if score > 0:
            schema = _resolve(content["multipart/form-data"].get("schema", {}), spec)
            out.append((score, path, op, schema))
    out.sort(key=lambda t: -t[0])
    return out


def _is_file(prop, spec):
    prop = _resolve(prop, spec)
    if prop.get("format") == "binary":
        return True
    items = _resolve(prop.get("items", {}), spec)
    return items.get("format") == "binary"


NAME_KEYS = ("name", "label", "title", "voice_name", "profile_name")
TEXT_KEYS = ("ref_text", "reference_text", "transcript", "prompt_text", "text")


def cmd_clone(a):
    if not os.path.isfile(a.audio):
        die(f"reference audio not found: {a.audio}")
    spec = get_json("/openapi.json")
    cands = _candidates(spec)
    if a.endpoint:
        path = a.endpoint
        schema = {}
        for _, p, _, s in cands:
            if p == a.endpoint:
                schema = s
    elif cands:
        _, path, op, schema = cands[0]
        log(f"Using native endpoint POST {path} ({op.get('summary', 'no summary')})")
        if len(cands) > 1:
            log("Other candidates: " + ", ".join(c[1] for c in cands[1:4]))
    else:
        die("Could not find a multipart voice-profile endpoint in /openapi.json. "
            "Create the profile in the VoiceStudio app (Voice Cloning -> upload the sample -> "
            "save), then run `voices` to get its ID.")

    props = schema.get("properties", {}) if schema else {}
    required = set(schema.get("required", [])) if schema else set()
    fields, files, unresolved = [], [], []
    audio_used = False
    for key, prop in props.items():
        lk = key.lower()
        if _is_file(prop, spec) and not audio_used:
            files.append((key, a.audio))
            audio_used = True
        elif lk in NAME_KEYS and not any(f[0] == key for f in fields):
            fields.append((key, a.name))
        elif lk in TEXT_KEYS and a.text:
            fields.append((key, a.text))
        elif key in required:
            unresolved.append(key)
    for kv in a.field or []:
        k, _, v = kv.partition("=")
        fields = [f for f in fields if f[0] != k] + [(k, v)]
        if k in unresolved:
            unresolved.remove(k)
    if not files:
        files = [("file", a.audio)] if not props else files
    if not files:
        die(f"Endpoint {path} has no file field I recognise. Schema fields: {list(props)}. "
            f"Use the app, or pass --endpoint with a multipart endpoint.")
    if unresolved:
        die(f"Endpoint {path} requires fields I can't fill: {unresolved}. "
            f"Re-run with --field key=value for each.")

    plan = {"endpoint": path, "fields": dict(fields), "files": {k: os.path.basename(v) for k, v in files}}
    if a.dry_run:
        print(json.dumps({"dry_run": True, **plan}, indent=2))
        return
    body, ctype = multipart(fields, files)
    _, data, _ = call("POST", path, body=body, headers={"Content-Type": ctype})
    try:
        resp = json.loads(data)
    except ValueError:
        die(f"Clone endpoint returned non-JSON: {data[:200]!r}")
    voice_id = None
    if isinstance(resp, dict):
        for k in ("id", "profile_id", "voice_id"):
            if resp.get(k):
                voice_id = resp[k]
                break
        if not voice_id and isinstance(resp.get("profile"), dict):
            voice_id = resp["profile"].get("id")
    print(json.dumps({"ok": bool(voice_id), "voice_id": voice_id, "name": a.name,
                      "endpoint": path, "response": resp}, ensure_ascii=False, indent=2))
    if not voice_id:
        die("Profile may have been created but no ID was returned. Run `voices` and pick it by name.")


# ---- speak
def split_sentences(text, max_chars):
    text = re.sub(r"\s+", " ", text).strip()
    sents = re.split(r"(?<=[.!?\u0964\u2026])\s+", text)  # includes Devanagari danda
    chunks, cur = [], ""
    for s in sents:
        if len(s) > max_chars:  # very long sentence: split on commas / spaces
            pieces = re.split(r"(?<=[,;:])\s+", s)
            for p in pieces:
                while len(p) > max_chars:
                    cut = p.rfind(" ", 0, max_chars)
                    cut = cut if cut > 0 else max_chars
                    chunks.append(p[:cut].strip())
                    p = p[cut:].strip()
                if len(cur) + len(p) + 1 > max_chars and cur:
                    chunks.append(cur)
                    cur = p
                else:
                    cur = (cur + " " + p).strip()
            continue
        if len(cur) + len(s) + 1 > max_chars and cur:
            chunks.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        chunks.append(cur)
    return [c for c in chunks if c]


def synth(text, voice, model, fmt, dst):
    payload = json.dumps({"model": model, "voice": voice, "input": text,
                          "response_format": fmt}).encode()
    status, data, ctype = call("POST", "/v1/audio/speech", body=payload,
                               headers={"Content-Type": "application/json"})
    if "json" in ctype or data[:1] == b"{":
        die(f"speech endpoint returned an error body instead of audio: {data[:300]!r}")
    with open(dst, "wb") as f:
        f.write(data)
    duration(dst)  # raises (die) if not decodable audio


def read_scenes(path):
    raw = open(path, encoding="utf-8").read().replace("\r\n", "\n")
    scenes = [s.strip() for s in re.split(r"\n\s*\n", raw) if s.strip()]
    return [re.sub(r"\s*\n\s*", " ", s) for s in scenes]


def cmd_speak(a):
    if a.scenes:
        scenes = read_scenes(a.scenes)
    elif a.text_file:
        scenes = [re.sub(r"\s+", " ", open(a.text_file, encoding="utf-8").read()).strip()]
    elif a.text:
        scenes = [a.text.strip()]
    else:
        die("give --text, --text-file or --scenes")
    if not scenes:
        die("script is empty")
    need("ffmpeg")
    work = tempfile.mkdtemp(prefix="vs_speak_")
    try:
        timing, parts, cursor = [], [], 0.0
        gap_path = os.path.join(work, "gap.wav")
        if a.gap > 0:
            silence_wav(gap_path, a.gap)
        for i, scene in enumerate(scenes):
            chunks = split_sentences(scene, a.max_chars)
            seg_paths = []
            for j, ch in enumerate(chunks):
                raw = os.path.join(work, f"raw_s{i}_{j}.{a.format}")
                log(f"[scene {i + 1}/{len(scenes)} part {j + 1}/{len(chunks)}] {len(ch)} chars")
                synth(ch, a.voice, a.model, a.format, raw)
                norm = os.path.join(work, f"s{i}_{j}.wav")
                normalize_wav(raw, norm)
                seg_paths.append(norm)
            scene_wav = os.path.join(work, f"scene{i}.wav")
            concat_wavs(seg_paths, scene_wav)
            d = duration(scene_wav)
            timing.append({"index": i, "text": scene, "start": round(cursor, 3),
                           "duration": round(d, 3)})
            parts.append(scene_wav)
            cursor += d
            if a.gap > 0 and i < len(scenes) - 1:
                parts.append(gap_path)
                cursor += a.gap
        os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
        joined = os.path.join(work, "joined.wav")
        concat_wavs(parts, joined)
        if a.no_normalize:
            shutil.copyfile(joined, a.out)
        else:  # consistent loudness for the final mix; does not change timing
            run(["ffmpeg", "-y", "-v", "error", "-i", joined, "-af",
                 "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "1",
                 "-c:a", "pcm_s16le", a.out])
        total = duration(a.out)
        if a.timing:
            os.makedirs(os.path.dirname(os.path.abspath(a.timing)) or ".", exist_ok=True)
            with open(a.timing, "w", encoding="utf-8") as f:
                json.dump(timing, f, ensure_ascii=False, indent=2)
        print(json.dumps({"ok": True, "out": a.out, "duration": round(total, 3),
                          "scenes": len(timing), "timing": a.timing,
                          "voice": a.voice}, ensure_ascii=False))
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---- transcribe / verify
def transcribe(audio, language=None, verbose=True):
    fields = [("model", "whisper-1"),
              ("response_format", "verbose_json" if verbose else "json")]
    if verbose:
        fields += [("timestamp_granularities[]", "word"), ("timestamp_granularities[]", "segment")]
    if language:
        fields.append(("language", language))
    body, ctype = multipart(fields, [("file", audio)])
    _, data, _ = call("POST", "/v1/audio/transcriptions", body=body,
                      headers={"Content-Type": ctype})
    try:
        return json.loads(data)
    except ValueError:
        return {"text": data.decode("utf-8", "replace")}


def cmd_transcribe(a):
    if not os.path.isfile(a.audio):
        die(f"audio not found: {a.audio}")
    res = transcribe(a.audio, a.language, verbose=True)
    words = res.get("words") or [w for s in res.get("segments", []) for w in s.get("words", [])]
    out = {"text": res.get("text", ""), "language": res.get("language"),
           "words": [{"word": w.get("word", "").strip(), "start": w.get("start"), "end": w.get("end")}
                     for w in words],
           "segments": [{"text": s.get("text", "").strip(), "start": s.get("start"), "end": s.get("end")}
                        for s in res.get("segments", [])]}
    if not out["words"]:
        log("NOTE: server returned no word timestamps; use segment timings or HyperFrames' own "
            "transcribe command for captions.")
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": True, "words": len(out["words"]), "segments": len(out["segments"]),
                      "out": a.out, "text": out["text"][:200]}, ensure_ascii=False))


def _norm(t):
    t = re.sub(r"[^\w\s]", " ", t.lower(), flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()


def cmd_verify(a):
    if not (os.path.isfile(a.audio) and os.path.isfile(a.script)):
        die("--audio and --script must exist")
    heard = transcribe(a.audio, a.language, verbose=False).get("text", "")
    want = " ".join(read_scenes(a.script))
    ratio = difflib.SequenceMatcher(None, _norm(want), _norm(heard)).ratio()
    ok = ratio >= a.threshold
    print(json.dumps({"ok": ok, "similarity": round(ratio, 3), "threshold": a.threshold,
                      "heard": heard[:300]}, ensure_ascii=False))
    if not ok:
        log("Low match: re-listen / regenerate the weakest scenes (ASR is less reliable "
            "for non-English, so judge by ear too).")
        sys.exit(2)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health").set_defaults(fn=cmd_health)
    sub.add_parser("voices").set_defaults(fn=cmd_voices)

    c = sub.add_parser("clone")
    c.add_argument("--name", required=True)
    c.add_argument("--audio", required=True)
    c.add_argument("--text", help="transcript of the reference clip, if known")
    c.add_argument("--endpoint", help="override the auto-discovered native endpoint path")
    c.add_argument("--field", action="append", help="extra form field key=value (repeatable)")
    c.add_argument("--dry-run", action="store_true")
    c.set_defaults(fn=cmd_clone)

    s = sub.add_parser("speak")
    s.add_argument("--voice", required=True, help="profile ID or name from `voices`")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--text")
    g.add_argument("--text-file")
    g.add_argument("--scenes", help="file: scenes separated by a blank line")
    s.add_argument("--out", required=True)
    s.add_argument("--timing", help="write per-scene start/duration JSON here")
    s.add_argument("--model", default="tts-1")
    s.add_argument("--format", default="wav", choices=["wav", "mp3"])
    s.add_argument("--max-chars", type=int, default=350)
    s.add_argument("--gap", type=float, default=0.35, help="silence between scenes (s)")
    s.add_argument("--no-normalize", action="store_true")
    s.set_defaults(fn=cmd_speak)

    t = sub.add_parser("transcribe")
    t.add_argument("--audio", required=True)
    t.add_argument("--out")
    t.add_argument("--language", help="e.g. en, hi")
    t.set_defaults(fn=cmd_transcribe)

    v = sub.add_parser("verify")
    v.add_argument("--audio", required=True)
    v.add_argument("--script", required=True)
    v.add_argument("--language")
    v.add_argument("--threshold", type=float, default=0.85)
    v.set_defaults(fn=cmd_verify)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()

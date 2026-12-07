---
name: voice-clone-video-maker
description: End-to-end pipeline that turns a reference video + a script into a finished MP4 narrated in a cloned voice, all built locally with code. Asks for a reference video first, clones the voice with VoiceStudio, asks for the script, scores it, and loops "enhance the script?" until it is ready, then asks "ready to make the video?" before rendering with HeyGen HyperFrames (HTML to MP4). Use whenever the user wants to make any kind of video (explainer, promo, social short, tutorial, data video, slideshow, website-to-video), clone or reuse a voice from a video, make a voiceover in their own voice, rate or improve a video script, or says "reference video", "clone my voice", "script to video", "narrated video", VoiceStudio or HyperFrames - even if they only mention one part of this.
---

# Voice-Clone Video Maker

Reference video -> cloned voice -> scored script -> finished video, all on the user's machine.

- **Voice:** VoiceStudio (open-source, local; REST API at `http://localhost:3900`, override with `VOICESTUDIO_URL`).
- **Video:** HeyGen HyperFrames (open-source; HTML + GSAP rendered to MP4 by `npx hyperframes render`).
- **Helper scripts** (this skill's `scripts/` folder, Python stdlib only): `preflight.py`, `setup.py`, `extract_reference.py`, `voicestudio.py`.

## Ground rules

1. **Follow the gates in order.** Never build the video before the user says yes at the Ready gate (Stage 5).
2. **One question per message.** Keep messages short. Reply in the language the user writes in; keep the script in the script's own language (Hindi, Hinglish, English, ...).
3. **Never claim success you haven't verified.** After every script run, check the exit code and the output file (`ffprobe`) before saying it worked.
4. **Voice consent.** Only clone a voice that is the user's own, or whose owner has given permission. Do not clone a celebrity, politician or anyone the user says they don't have permission from, and don't help make content meant to deceive or impersonate. If consent is unclear, ask once (Stage 3a). If the answer is no, stop cloning and offer a built-in VoiceStudio voice instead.
5. **Local first.** Nothing leaves the machine unless the user picks a cloud option (HeyGen cloud render, remote translation, etc.).
6. **Keep state.** Create `video-projects/<slug>/` and keep `state.json` in it (reference path, consent, voice_id, script versions + scores, user decisions) so the session can resume. Save every script version as `script/script_v1.md`, `script_v2.md`, ...

## Stage 0 - Preflight (silent, same turn as Stage 1)

Run `python scripts/preflight.py`. If everything is OK, say nothing about it. If something is missing, tell the user in one line what is missing and offer: "Want me to run the setup? (y/n)". On yes run `python scripts/setup.py` (it asks before each install; `--yes` skips prompts). Do not install anything without a yes.

## Stage 1 - Ask for the reference video

The very first message of this skill is only this (adapt wording to the user's language):

> Send me the **reference video** (file path) - I'll learn the voice from it.
> Best results: 10-30 seconds of one person talking clearly, no background music. It should be your own voice, or someone who has given you permission.

Nothing else in that message. When the path arrives:

1. Verify the file exists. If it's a URL, ask the user to download it, or (only if they confirm they have the rights and `yt-dlp` is installed) download it for them.
2. Create the project folder, then run:
   `python scripts/extract_reference.py "<video>" --out video-projects/<slug>/voice`
   It writes `reference_sample.wav` (best clean speech window) and prints JSON with `warnings` (too short, too quiet, low speech ratio). If there are warnings, mention them in one line; if the sample is under ~5 s of speech, ask for a longer clip.
3. Move on to Stage 2 immediately.

## Stage 2 - Ask for the script

> Got the voice sample (18 s, clean). Now send me the **script** - paste it here, or give me a topic + target length + audience and I'll draft one.

If the user asks you to draft it: write it, save as `script_v1.md`, and treat it like any user script (it still gets scored in Stage 3). If they give only a topic, assume a sensible length (30-60 s for social, 1-3 min for explainers) and state the assumption.

## Stage 3 - Clone the voice, then rate the script

**3a. Consent check.** If `state.json` has no `consent: true`: ask one question - "Quick check: is this your own voice, or do you have the speaker's permission to clone it? (y/n)". Record the answer. On `n`, follow rule 4.

**3b. Clone.** Run (quote paths):
```
python scripts/voicestudio.py health
python scripts/voicestudio.py clone --name "<project-slug>" --audio video-projects/<slug>/voice/reference_sample.wav --text "<transcript, if known>"
python scripts/voicestudio.py voices
```
`clone` discovers the right native endpoint from the running server's `/openapi.json` (VoiceStudio's clone API is not part of the OpenAI-compatible surface). It prints the new profile ID - save it as `voice_id` in `state.json`. If `clone` can't resolve the endpoint, fall back to the app: open VoiceStudio -> **Voice Cloning** -> upload `reference_sample.wav` -> save the profile -> run `voices` and pick the ID. Details and troubleshooting: `references/voicestudio-api.md`.

Then make a 1-sentence voice preview (also saved for Stage 5):
`python scripts/voicestudio.py speak --voice <voice_id> --text "<first sentence of script>" --out video-projects/<slug>/voice/preview.wav`

**3c. Rate the script.** Read `references/script-rubric.md` and score the latest script out of 100 with its rubric. Show a compact scorecard (total, the 7 criterion scores in one line each or a short table, and the top 3 fixes). Pass mark is **80**.

- Score >= 80: say "Script is strong (86/100)." and go to Stage 5.
- Score < 80: go to Stage 4.

## Stage 4 - Enhancement loop

Ask exactly:

> Score: **64/100** - weakest: hook, pacing, ending. Want me to enhance the script?
> **y** = enhance it · **n** = keep it as is · **auto** = keep enhancing until it's ready (max 5 rounds)

- **n** -> accept the script as final (note the score in `state.json`) and go to Stage 5. Don't argue or ask again.
- **y** -> do ONE enhancement round, then re-score:
  1. Rewrite following `references/script-rubric.md` -> "Enhancement rules". Preserve the user's meaning, facts, names and tone; never invent statistics, quotes or claims; keep length within +/-15% of the original unless the pacing score demands otherwise.
  2. Save as the next `script_vN.md`.
  3. Show: the new script, the new score (`64 -> 78`), and a 3-bullet summary of what changed.
  4. If the new score is still < 80, ask the same Stage 4 question again (the loop). If >= 80, go to Stage 5.
- **auto** -> repeat enhance + re-score without asking, until score >= 80 or 5 rounds. Show only the final script plus a one-line score trail (`64 -> 71 -> 79 -> 84`).
- **Stall rule:** if two consecutive rounds each gain less than 2 points, stop and ask the user for direction (what angle, audience, or facts to add) instead of looping blindly.
- The user can also paste their own edits at any point; treat that as a new version and re-score it.

## Stage 5 - Ready gate

Prepare, then ask. Convert the final script into the two build inputs:

- `script/narration.txt` - pure spoken text only, one scene per paragraph, scenes separated by a blank line (this is what gets voiced). Write numbers, symbols and abbreviations the way they're spoken in that language.
- `script/storyboard.md` - one entry per scene: visual idea, on-screen text, media needed.

Pick the video type from `references/video-types.md` (infer from the script; don't ask). Then send one message:

> **Ready to make the video locally with code?**
> - Voice: `<voice name>` (preview: `voice/preview.wav`)
> - Script: v3, 84/100, ~48 s, 6 scenes
> - Plan: 1080x1920 social short, kinetic captions, dark theme, voice from VoiceStudio -> render with HyperFrames
> Reply **y** to build, or tell me what to change.

`y` -> Stage 6. Anything else -> make the change (script, voice, or visual direction) and re-ask. If the user changes the script, re-run Stage 3c scoring first.

## Stage 6 - Build locally

Work in `video-projects/<slug>/`. Do these in order and stop to fix any step that fails.

**6a. Voiceover.**
```
python scripts/voicestudio.py speak --voice <voice_id> --scenes script/narration.txt --out assets/voiceover.wav --timing assets/timing.json
python scripts/voicestudio.py verify --audio assets/voiceover.wav --script script/narration.txt
```
`timing.json` holds each scene's `start` and `duration` in seconds, measured from the real audio - use these numbers for all visual timing, never guesses. `verify` transcribes the audio and compares it to the script; if the match is under ~0.85 (English; be more lenient for other languages), listen-check/regenerate the offending scenes before continuing.

**6b. Word timings for captions.**
`python scripts/voicestudio.py transcribe --audio assets/voiceover.wav --out assets/words.json` (word-level timestamps via the local API; if unsupported, use HyperFrames' own transcribe command, see the `hyperframes-cli` skill).

**6c. Read the HyperFrames skills before writing any composition.** They hold the render contract and the work loop and change between releases, so don't write from memory. Read `/hyperframes` first, then `/hyperframes-cli` (commands) and `/media-use` (music, images, SFX, transcripts). If they aren't visible in this workspace, run `npx skills add heygen-com/hyperframes` or just `npx hyperframes init <name>` (which installs them into the project) and read them from disk. Requirements: Node.js 22.19+ and FFmpeg (`npx hyperframes doctor` checks the setup).

**6d. Compose.**
1. `npx hyperframes init <name>` (or a catalog example/block: `npx hyperframes add <block>`).
2. Write the composition HTML following the HyperFrames skill: a stage with `data-composition-id`, `data-width`/`data-height`, timed `class="clip"` elements (`data-start`, `data-duration`, `data-track-index`), seekable GSAP animations, and the voiceover as an `<audio>` track. Drive every scene's `data-start`/`data-duration` from `assets/timing.json`; total length = voiceover length + ~0.5 s tail. Build captions from `assets/words.json`. Use media the user supplied, free local assets, or `/media-use`; never hotlink assets you can't verify. See `references/video-types.md` for per-type recipes.
3. `npx hyperframes lint` (and `check` if available) -> fix every error. Take frames with the snapshot command from `hyperframes-cli` and look at them (text clipped? off-screen? low contrast? caption overlap?). Optionally `npx hyperframes preview` for the user.
4. `npx hyperframes render --output out/final.mp4`

**6e. Verify the render.** `ffprobe` the file: it must exist, have one video and one audio stream, the expected resolution, and a duration within ~0.7 s of voiceover + tail. If not, fix and re-render. Don't report success otherwise.

## Stage 7 - Deliver

Give the user: the path to `out/final.mp4`, duration/resolution, and a 3-line summary of what's in it. Offer revisions in one line ("Want changes to visuals, pacing, or the script?"). For revisions: visual-only changes -> edit the composition and re-render (do **not** re-clone or re-voice); script changes -> back to Stage 3c, then re-run 6a-6e for changed scenes.

## Honest limits (tell the user when relevant)

- HyperFrames makes designed/animated video (typography, shapes, charts, UI, screen recordings, the user's own clips and images, audio-reactive visuals, website-to-video). It does **not** generate photoreal footage or a talking face. For on-camera/avatar styles, use the user's own footage as B-roll under the cloned voiceover (no lip-sync), or a HeyGen avatar workflow (cloud, uses HeyGen's pipeline) - offer, don't assume.
- Cloned-voice quality depends on the reference sample. Noisy or music-backed audio gives a worse clone: ask for a cleaner clip rather than shipping a bad voice.
- First VoiceStudio generation can be slow (model download; CPU-only machines are slower). Say so and wait; don't resubmit blindly.
- VoiceStudio is AGPL-3.0 (downloaded models keep their own terms); HyperFrames is Apache-2.0.

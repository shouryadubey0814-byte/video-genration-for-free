# VoiceStudio API notes

Project: https://github.com/debpalash/VoiceStudio (open-source, local-first ElevenLabs alternative; AGPL-3.0). Default backend: `http://localhost:3900` (override with `VOICESTUDIO_URL`). If the server needs a key, set `VOICESTUDIO_API_KEY` (or `OMNIVOICE_API_KEY`) in the environment - never print it.

## Verified endpoints (OpenAI-compatible surface)

| Method | Path | Use |
|--------|------|-----|
| GET | `/health` | Is the backend up? |
| GET | `/openapi.json` | Full, version-specific native API (profile creation, dubbing, jobs). |
| GET | `/v1/audio/voices` | List voice aliases, saved voice profiles, engines. |
| GET | `/v1/models` | OpenAI-style model aliases + installed engines. |
| POST | `/v1/audio/speech` | TTS. JSON: `model` (`tts-1` works as an alias), `voice` (profile ID or name), `input`, `response_format` (`wav`/`mp3`). |
| POST | `/v1/audio/transcriptions` | STT. Multipart: `file`, `model=whisper-1`, `response_format` (`json`/`text`/`verbose_json`/`srt`/`vtt`). |
| POST | `/v1/audio/translations` | Speech -> English text. |
| GET | `/.well-known/voicestudio-speech` | Machine-readable capabilities. |
| - | `/mcp` | MCP endpoint mounted by the running backend. |

Voice **cloning** (creating a profile from a reference clip) is a native endpoint, not part of the OpenAI surface. `voicestudio.py clone` finds it by reading `/openapi.json`. Don't hard-code its path: it can change between releases.

## Install options (from the project README)

- macOS (Apple Silicon): `brew tap debpalash/tap && brew trust --cask debpalash/tap/voicestudio && brew install --cask debpalash/tap/voicestudio` (first launch needs right-click -> Open). Intel Macs can't run the local backend.
- Linux: `curl -fsSL https://voicestudio.sh/install | sh` (AppImage; checks SHA256SUMS), or `.deb` / snap / AUR.
- Windows: installer from the project's GitHub Releases (https://github.com/debpalash/voicestudio/releases) or https://voicestudio.sh.
- Docker (headless / GPU boxes): `docker pull ghcr.io/debpalash/voicestudio:stable` - follow the project's Docker docs for the `docker run` flags (port 3900 + a persistent data volume).
- CLI (once installed): `voicestudio speak TEXT --voice VOICE_ID --output result.wav`, `voicestudio transcribe file.wav`.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `health` fails / connection refused | Launch the VoiceStudio app (or container). Check the port and `VOICESTUDIO_URL`. In containers, `localhost` means the container itself. |
| First `speak` takes minutes | Model download + load on first use; CPU-only is slow but works. Wait; don't resubmit. |
| 400 `model_not_active` / `no_audio_track` | The named engine isn't the active one / the file has no audio. Use the active engine or a valid file. |
| 401 / 403 | Auth required: set `VOICESTUDIO_API_KEY`. Don't disable auth. |
| Clone sounds wrong | Use a cleaner, longer sample (10-20 s, one speaker, no music). Some engines only use the first 15-20 s of a reference. |
| `clone` can't resolve the endpoint | Create the profile in the app (Voice Cloning -> upload sample -> save), then `voices` to get the ID. |
| Hindi/other-language audio mispronounces | Check the active engine's supported languages; write numbers/abbreviations as spoken words; try a different engine in the app. |

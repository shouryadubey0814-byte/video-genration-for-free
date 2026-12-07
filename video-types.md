# Video types and build recipes (HyperFrames)

Infer the type from the script; state it in the Ready gate. HyperFrames renders HTML + CSS + GSAP + media to MP4, so everything below is designed/animated video. Before building any of these, read the installed `/hyperframes` skill for the actual composition rules.

| Type | Aspect | Typical length | Recipe |
|------|--------|----------------|--------|
| **Social short / Reel / Short** | 9:16 (1080x1920) | 15-60 s | Big kinetic captions synced to `words.json`, one visual idea per scene, fast cuts (1.5-4 s), hook text in first second. |
| **Explainer** | 16:9 (1920x1080) | 1-3 min | Scene per idea: kinetic title -> diagram/shape animation -> key phrase on screen. Consistent palette, one typeface pair. |
| **Product / app promo** | 16:9 or 9:16 | 20-60 s | UI screenshots or screen recordings as clips, feature callouts, logo end card. For a live site, use the `Website to HyperFrames` capture skill ("website-to-video"). |
| **Website to video** | 16:9 | 20-45 s | Capture the page via the HyperFrames website skill, animate sections in order, voiceover over it. |
| **Tutorial / screen demo** | 16:9 | 1-10 min | User's screen recording as the base clip; add zoom/highlight overlays and step captions; voiceover aligned per step via `timing.json`. |
| **Data story / chart video** | 16:9 | 30-90 s | Catalog data blocks (e.g. `npx hyperframes add data-chart`), numbers revealed on the matching spoken word. |
| **Slideshow / photo story** | 16:9 or 9:16 | 1-5 min | User's images with slow pans/zoom, caption lines, soft transitions (catalog transitions). |
| **Quote / lyric-style / audiobook clip** | 9:16 or 1:1 | 15-90 s | Typography-led, one line at a time, audio-reactive background if wanted. |
| **Podcast / audio visual** | 1:1 or 16:9 | any | Waveform / audio-reactive visuals + captions + cover art. |
| **On-camera / avatar style** | 16:9 or 9:16 | any | HyperFrames cannot generate a face. Use the user's own footage as B-roll under the cloned voiceover (no lip-sync), or offer a HeyGen avatar workflow. Say this up front. |

## Scene timing

- `assets/timing.json` (from `voicestudio.py speak --timing`) is the source of truth: `[{"index":0,"text":"...","start":0.0,"duration":4.2}, ...]`.
- Scene visual `data-start` = `start`; `data-duration` = `duration` plus the gap to the next scene.
- Total composition = last scene end + ~0.5 s tail.
- Captions: group `words.json` into lines of ~3-5 words (fewer for 9:16), keep each line on screen until the next begins.

## Look and feel defaults

- Pick one palette (3-4 colours), one display + one body typeface, and reuse them across all scenes.
- Keep safe margins (about 6% on 16:9, 10% top/bottom on 9:16 for platform UI).
- Contrast: light-on-dark or dark-on-light only; check text in snapshot frames.
- Don't hotlink remote images/fonts you can't verify; use local files, data URIs, or catalog assets.

## Minimal composition shape (from HyperFrames' README - confirm against `/hyperframes`)

```html
<div id="stage" data-composition-id="launch" data-start="0" data-width="1920" data-height="1080">
  <h1 id="title" class="clip" data-start="1" data-duration="4" data-track-index="1">Launch day</h1>
  <audio src="assets/voiceover.wav" data-start="0" data-duration="6" data-track-index="2" data-volume="1"></audio>
</div>
```

Commands: `npx hyperframes init <name>` · `lint` · `check` · `snapshot` · `preview` · `render --output out/final.mp4` · `doctor`.

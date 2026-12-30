# Wonka-Animate

A modular **9:16 vertical (`1080×1920`, `30 fps`)** short-form video creation engine with ElevenLabs word-level audio alignment, programmatic Chromium rendering, and a live browser editor (**Director Studio**) for adjusting timing, framing, crops, captions, and sound effects before exporting MP4s.

Rather than locking you into one visual aesthetic, Wonka-Animate separates the **production engine** from **creative assets and stage templates**. When you start a project, your AI agent inspects your own reference video in `Inspiration/` and authors a custom HTML/CSS stage and scene layout tailored to that visual style.

---

## Key Capabilities

- **Inspiration-First Stage Authoring:** Drop a reference reel into `Inspiration/` and follow the Gate 0 workflow in [`agent.md`](agent.md). Agents analyze pacing, palette, typography, backgrounds, and framing directly from your reference footage instead of reusing a generic template.
- **Global Safe-Zone & Scaling Rules (`STAGE_LAYOUT_RULES.md`):** Shared layout guardrails ([`stage_rules.css`](stage_rules.css) + [`sync_stage_rules.py`](sync_stage_rules.py)) guarantee mobile 9:16 left/right margins (`left >= 84px`, `>= 148px` Instagram action-rail clearance), uncropped character feet, non-jumping captions, and automatic upgrading of local `stage*.html` files after pulling updates from GitHub.
- **Word-Level Audio & Auto Timing Sync:** Synthesizes dialogue turns with ElevenLabs timestamps ([`generate_audio.py`](generate_audio.py)), trims leading/trailing silence, time-stretches audio, chunks uppercase captions (`1–3` words), and resolves word-anchored scene/SFX cues via [`sync_timings.py`](sync_timings.py).
- **Automated Clip Extraction & Pre-Flight QA:** Crops and speed-ramps source screen recordings (`-an` audio-stripped) via [`prepare_clips.py`](prepare_clips.py), validates Zero-SVG compliance, syntax, scene cadence, clip aspect ratios, live 1080×1920 safe-zone bounds, and frame diff determinism via [`validate_project.py`](validate_project.py).
- **Director Studio (`/creator_workspace`):** Live visual NLE served by [`server.py`](server.py):
  - Multi-track timeline (`Time`, `Scenes`, `Char Clips`, `Voice`, draggable/trimmable `SFX Cues`)
  - Canvas click, drag, and 4-corner resize with `PREV`/`NEXT` ghost outlines, magnetic snap guides, `Shift+Drag` axis locking, and `Match` / `Apply All Slides`
  - **Characters Tab & Timeline Drop-In:** Browse PNG cutouts from `characters/`, `My characters/`, or `projects/<slug>/characters/`, drop at the playhead, and drag timeline handles or Inspector fields (`Start`, `End`, `Stay`) to control duration
  - **Crop Subject (%)** per element (`Top / Bottom / Left / Right %` + `Full`, `Waist-Up`, `Chest-Up`, `Tight Sides` presets via CSS `clip-path`)
  - **Drop Out / + Drop Char** visibility toggles, pose switcher, and left/right anchor controls
  - In-place scene copy & active caption editing
  - Built-in SFX catalog search, audio auditioning, `-14 LUFS` audio remixing, and multi-worker MP4 export
- **Fast Multi-Worker Rendering:** Deterministic frame-key deduplication + parallel headless Chromium CDP capture muxed cleanly through FFmpeg (`-14.0 LUFS`) in [`render_video.py`](render_video.py) and audited by [`qa_check.py`](qa_check.py).
- **Built-in Sound Effects Pack (`fun-sfx`):** Includes [`fun-sfx/`](fun-sfx/SKILL.md) with 71 indexed audio clips, use-case guides, SHA-256 verification, and trimmed WAV export.

---

## Repository Structure

This repository ships only the core engine, documentation, and built-in `fun-sfx` library. Personal character packs, inspiration clips, stage HTML aesthetics, project layouts (`scenes.js`), and rendered media stay untracked locally via [`.gitignore`](.gitignore).

```text
Wonka-Animate/
├── agent.md                           # Gate 0/1 workflow, schemas, & Initiation stage.html contract
├── STAGE_LAYOUT_RULES.md              # Global 9:16 margins, padding & scaling specification
├── stage_rules.css                    # Tracked universal layout CSS imported by all stage*.html
├── sync_stage_rules.py                # Syncs/upgrades local stage*.html to global layout rules & checks PRs
├── script_research_writing_skill.md   # Research brief & 6-beat short-form script blueprint
├── creator_workspace.html             # Director Studio web NLE UI
├── server.py                          # Local HTTP & REST API server for Director Studio
├── generate_audio.py                  # ElevenLabs TTS + RMS trimming + word timestamp JSON
├── sync_timings.py                    # Word-anchor resolver + shared environment/project helpers
├── prepare_clips.py                   # FFmpeg clip cropping, contact sheets & -14 LUFS SFX mixing
├── validate_project.py                # Pre-render gate (Zero-SVG, JS syntax, cadence, DOM audit)
├── render_video.py                    # Parallel Chromium/CDP frame renderer + FFmpeg muxer
├── qa_check.py                        # Final MP4 stream, loudness, WPM & transition burst checks
├── requirements.txt                   # Python dependencies
├── .env.example                       # Environment variable template
├── fun-sfx/                           # Built-in SFX skill, catalog, scripts & recordings
│   ├── SKILL.md
│   ├── ASSET_LICENSE.md
│   ├── catalog.json
│   └── scripts/sfx.py
│
│   # Gitignored user folders (created empty via .gitkeep; local files stay private)
├── Inspiration/                       # Reference videos defining target visual style & pacing
├── Character sheet/                   # Reference sheets for generating/aligning character poses
├── characters/                        # Transparent PNG character cutouts (My characters/ also ignored)
├── resources/                         # Raw screen recordings, product videos & B-roll footage
└── projects/                          # Per-topic workspaces (<slug>/project.json, script.json, scenes.js, ...)
```

---

## Prerequisites

- **Python 3.10+**
- **FFmpeg & FFprobe** available on `PATH`
- **Node.js** (`node` on `PATH`, used by `validate_project.py` for syntax checking)
- **Google Chrome or Chromium** (auto-detected on Windows/macOS/Linux, or set `CHROME_PATH` in `.env`)
- **ElevenLabs Account + 2 Voice IDs** (for dialogue TTS generation)

---

## Quick Start

### 1. Install Dependencies & Configure Environment

```bash
git clone https://github.com/Cosmictraveler002/Wonka-Animate.git
cd Wonka-Animate
pip install -r requirements.txt
git config core.hooksPath .githooks
```

Enabling `core.hooksPath .githooks` makes `git pull` automatically run `python sync_stage_rules.py` so any existing local `stage*.html` updates immediately when pulling rule changes from GitHub (it also runs automatically when you start `server.py`, or manually via `python sync_stage_rules.py`).

Copy `.env.example` to `.env` (never commit `.env`):

```env
ELEVENLABS_API_KEY=your_api_key_here
ELEVENLABS_VOICE_ID_CHARACTER_ONE=your_first_voice_id
ELEVENLABS_VOICE_ID_CHARACTER_TWO=your_second_voice_id
# Optional overrides if Chrome or a custom fun-sfx folder lives elsewhere:
# CHROME_PATH=
# FUN_SFX_DIR=
```

If you use the ElevenLabs CLI:

```bash
npx -y @elevenlabs/cli@latest onboard init
npx -y @elevenlabs/cli@latest voices
```

### 2. Add Your Assets Locally

Place your working media inside the gitignored starter folders (or wait for your agent to prompt you during Gate 0):

1. **`Inspiration/`** — Add a vertical reference video whose visual style, pacing, palette, and framing you want the video to match.
2. **`Character sheet/`** and **`characters/`** — Add a turnaround sheet and/or transparent PNG character poses (optional if creating narrator-free explainers).
3. **`resources/`** — Add raw screen recordings, demos, or product videos to transform into cropped inset frames or background clips.

### 3. Run the Agent Workflow (`agent.md`)

Open the repo with your coding agent and start a new topic. Following [`agent.md`](agent.md), the agent will:

1. Ask for any missing inputs across `Inspiration/`, `Character sheet/`, `characters/`, and `resources/` (**Gate 0**).
2. Inspect your `Inspiration/` video and generate a custom `stage.html` starting from the Initiation Stage engine contract in [`agent.md`](agent.md).
3. Research the topic and draft `projects/<slug>/script.json` (`150–240` words) for your approval (**Gate 1**).
4. Generate voice audio, prepare cropped clips + optional SFX cues, author `scenes.js`, validate, render, and open **Director Studio**.

---

## CLI Production Pipeline

Once `projects/<slug>/project.json`, `script.json`, and `stage.html` exist, you can drive every stage from the terminal (omitting `--project` auto-selects the first project under `projects/`):

```bash
# 1. Generate voiceover audio + word-level timing (pass --skip-tts after tempo edits)
python generate_audio.py --project <slug>

# 2. Extract cropped clips, review sheet, and mix -14 LUFS audio
python prepare_clips.py --project <slug>

# 3. Sync word-anchored cue/scene timings & run pre-render validation
python sync_timings.py --project <slug> --write
python validate_project.py --project <slug> --json

# 4. Render key preview frames or full multi-worker final MP4
python render_video.py --project <slug> --mode preview
python render_video.py --project <slug> --mode render --workers 3

# 5. Add designed sound to the finished MP4 (Motion Kit stages only)
python sound_design.py --project <slug>

# 6. Run stream, loudness, WPM, caption & transition burst QA
python qa_check.py --project <slug> --json
```

### Launching Director Studio (Visual NLE)

```bash
python server.py --port 8765
```

Open **`http://127.0.0.1:8765/creator_workspace`** in your browser to fine-tune positions, drag or resize elements, apply subject percentage crops, drop characters in or out per scene, adjust text/captions, mix SFX cues on the timeline, save to `overrides.json`, and export the final MP4.

---

## Using the Sound Engine

[`sound_design.py`](sound_design.py) reads the animation timeline, places effects on the exact frame, dips them under the voice, and masters to `-14 LUFS`. It updates the finished MP4 without re-rendering the picture.

```bash
python sound_design.py --project <slug>             # build the mix and put it in the MP4
python sound_design.py --project <slug> --mix-only  # build the mix and report only
```

- It needs a finished render and a stage that exposes Motion Kit scenes (`window.PROJECT_SCENES` with `nodes`). Stages are private and not included here. For other stages, use `fun-sfx` cues.
- Run it again if the voice or scene timing changes.
- Add hero hits, mute sounds, or change levels in `projects/<slug>/sfx/sound_design.json`. See [`sound-kit/README.md`](sound-kit/README.md).

---

## Using the Built-In `fun-sfx` Library

The repository bundles `fun-sfx` under `fun-sfx/` and resolves it automatically in both [`prepare_clips.py`](prepare_clips.py) and [`server.py`](server.py).

```bash
# Search sounds by mood, category, or action
python fun-sfx/scripts/sfx.py search "whoosh" --json

# Inspect full catalog or verify SHA-256 integrity
python fun-sfx/scripts/sfx.py list --max-duration 1.5 --json
python fun-sfx/scripts/sfx.py verify

# Export a trimmed, fade-in/out stereo 48 kHz WAV excerpt
python fun-sfx/scripts/sfx.py export <sound-id> out_cue.wav --start 0.0 --duration 0.65 --gain-db -12 --fade-ms 15
```

Refer to [`fun-sfx/SKILL.md`](fun-sfx/SKILL.md) and `fun-sfx/references/USE_CASES.md` before placing cues so audio levels stay clean behind spoken narration.

---

## Privacy & Git Hygiene

- Your `.env`, character sprites, character sheets, inspiration clips, raw resource recordings, `stage*.html` designs, `projects/<slug>/` files, and rendered `.mp4`/`.wav`/`.mp3` files are excluded by [`.gitignore`](.gitignore).
- Note that `fun-sfx` media exceptions (`!fun-sfx/assets/**`) keep the SFX library files tracked intentionally; if you add custom recordings outside `fun-sfx/`, keep them in `resources/` or `projects/<slug>/`.

---

## License & Attribution

- **`sound-kit` Sounds:** CC0 1.0 recordings or generated by this repo. Sources are listed in [`sound-kit/catalog.json`](sound-kit/catalog.json).
- **`fun-sfx` Code & Docs:** MIT licensed (see [`fun-sfx/LICENSE`](fun-sfx/LICENSE)).
- **`fun-sfx` Audio Recordings:** Bundled recordings carry **unverified rights**; copyright remains with their respective owners. Review [`fun-sfx/ASSET_LICENSE.md`](fun-sfx/ASSET_LICENSE.md) before commercial or public redistribution of exported audio or raw clips, and preserve the `ownership_notice` inside `cue_sheet.json`.

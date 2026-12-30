# Autonomous Short-Form Video Production Framework (`agent.md`)

Modular, aesthetic-agnostic production engine for building **9:16 vertical (`1080×1920`, `30 fps`)** short-form videos using ElevenLabs word-aligned audio, custom `Inspiration/`-derived `stage.html` visuals, character cutouts, transformed resource clips, optional `/fun-sfx` cues, and the live `/creator_workspace` NLE editor.

---

## 1. Non-Negotiable Architecture & Agent Rules

Agents building a video **MUST** keep root engine Python scripts and `creator_workspace.html` build-agnostic, and keep all project-specific visuals, scripts, assets, and outputs isolated inside ignored folders:

1. **Workspace Folder Structure (Auto-Created & Gitignored):**
   Ensure these root folders exist before starting a project (empty `.gitkeep` folders ship in the repository; create any missing directory before requesting user files):
   * `Inspiration/` — User's reference video(s) that dictate the visual design, palette, typography, framing, caption style, and edit rhythm.
   * `Character sheet/` — Reference character sheet(s) / turnarounds used when generating or keeping character poses consistent.
   * `characters/` — Final transparent PNG character pose cutouts ready for `stage.html` (gitignored; check `My characters/` as a fallback if present locally).
   * `resources/` — Raw screen recordings, product footage, or B-roll clips to crop and transform into scenes.
   * `projects/<slug>/` — Self-contained project data (`project.json`, `script.json`, `scenes.js`, `overrides.json`, `sfx/`, generated audio/clips/renders).
2. **Design From `Inspiration/` Only (No Default Templates Shared):**
   * The repository intentionally excludes `stage*.html`, character PNGs, layout specs, and finished project folders.
   * Always inspect the video(s) placed in `Inspiration/` first and synthesize a fresh, original `stage.html` + `projects/<slug>/scenes.js` tailored specifically to that reference aesthetic and pacing.
3. **Core-vs-Project Separation:**
   Never hardcode topic copy, scene IDs (`scene.id === "S01"`), asset paths, or voice IDs inside root Python engine scripts (`generate_audio.py`, `prepare_clips.py`, `validate_project.py`, `render_video.py`, `qa_check.py`, `server.py`, `sync_timings.py`) or inside `stage.html`.
4. **Zero SVG Mandate:**
   Never generate, inline, or reference `<svg>` tags or `.svg` files anywhere in `stage*.html`, `creator_workspace.html`, Python scripts, or `projects/<slug>/scenes.js` (`validate_project.py` and `qa_check.py` fail any match). Build icons, frames, progress indicators, and accents with pure HTML/CSS or raster PNG/JPG/WebP assets.
5. **Approval Gates First:**
   Always run **Gate 0 (Asset Intake + Inspiration Analysis)** and **Gate 1 (Script + Shot Plan)** and pause for explicit user confirmation before synthesizing paid audio or running final renders.
6. **Audio & Secret Safety:**
   * Copy `.env.example` to `.env` locally. Never read `.env` into chat, commit `.env`, or hardcode API keys or ElevenLabs voice IDs in source files (`server.py` blocks `.env*` and `.git` with `403`).
   * **Sound engine:** After rendering a video whose stage exposes Motion Kit scenes (`nodes`), run `python sound_design.py --project <slug>` before QA. Read [sound-kit/README.md](sound-kit/README.md) first. For any other stage, use `/fun-sfx` cues.
   * Keep background music at `0%` unless the user specifies otherwise. Optional SFX cues belong cleanly in `projects/<slug>/sfx/cue_sheet.json` preserving attribution notice.
7. **Global 9:16 Safe Zones, Margins, Padding & Scaling (Mandatory Across All Machines):**
   * Every `stage*.html` MUST obey [STAGE_LAYOUT_RULES.md](STAGE_LAYOUT_RULES.md) and link `/stage_rules.css` right before `</head>`:
     * Left margin `left >= 84px` (`>= 80px` minimum), right action-rail clearance `width <= 848px` (`>= 148px` clear from `1080px` edge for HUD, stage cards, phones, CTAs).
     * Vertical zones: `#hud` `top: 204px–210px`; `#stage` `top: 308px–340px`, bottom `<= 1380px`; `#caption-zone` `top >= 1418px`, `left >= 80px`, `width <= 920px` (`>= 360px` bottom clearance).
     * Characters: `#char-left` `left >= 34px` (`44px`), `#char-right` `right >= 140px`, `.char-layer { overflow: visible; }` (no forced shoe cropping in base CSS; adjust framing via Creator Studio **Crop Subject (%)**).
     * Captions: inactive `.cap-word` spans reserve matching `border: 2.5px solid transparent` so active highlights add 0px bounce, with dynamic font scaling inside single-row `#caption-box`.
   * After pulling updates from GitHub on any machine, run `python sync_stage_rules.py` (or enable `.githooks/post-merge` via `git config core.hooksPath .githooks`) so existing local `stage*.html` files upgrade automatically.

---

## 2. Gate 0 — Project Initiation & Mandatory Asset Intake

Whenever a user initiates a new project, **immediately inspect the asset folders and ask the user for any missing inputs** before authoring code, styles, or scripts:

1. **Check Folder Readiness (`Inspiration/`, `Character sheet/`, `characters/`, `resources/`):**
   List what exists right now. If folders are empty, explicitly prompt the user to provide:
   * **Inspiration video (`Inspiration/`):** Reference reel/video defining the visual style, colors, typography, layout rhythm, background motif, and caption look.
   * **Character assets (`Character sheet/` & `characters/`):** Ask whether the video uses:
     * Existing pose PNGs dropped into `characters/`,
     * AI-generated pose cutouts derived from an image in `Character sheet/`, or
     * No presenter character (`char: null` scenes).
   * **Source footage (`resources/`):** Screen recordings, tool walkthroughs, or B-roll clips to crop/embed, or ask whether live mockups should be captured directly.
   * **Topic, Runtime & Script Mode:** Subject, key demo points, target duration (`45–75 s`), CTA destination, and Dialogue vs Solo style (see [script_research_writing_skill.md](script_research_writing_skill.md)).
   * **Voiceover Setup:** Confirm ElevenLabs credentials + speaker voice IDs in `.env` (or user-provided audio).

*Wait for the user's files and Gate 0 answers before designing `stage.html` or scripting `script.json`.*

---

## 3. Repository & Engine Contract

### A. Root Engine Files (Tracked)

| File | Responsibility |
| :--- | :--- |
| [agent.md](agent.md) | Initiation protocol, asset intake rules, schema contracts, and Initiation `stage.html` code snippet. |
| [STAGE_LAYOUT_RULES.md](STAGE_LAYOUT_RULES.md) | Global 9:16 safe-zone, margin, padding, character crop, and element-scaling specification for all `stage*.html`. |
| [stage_rules.css](stage_rules.css) | Tracked universal layout CSS imported by every `stage*.html` right before `</head>`. |
| [sync_stage_rules.py](sync_stage_rules.py) | Upgrades existing local `stage*.html` files to universal rules & runs CI/DOM verification (`--verify-dom`). |
| [script_research_writing_skill.md](script_research_writing_skill.md) | Topic research rules and 6-beat `150–240`-word short-form script blueprint. |
| [fun-sfx/SKILL.md](fun-sfx/SKILL.md) | Built-in bundled SFX skill & 71-recording catalog ([fun-sfx/scripts/sfx.py](fun-sfx/scripts/sfx.py), [fun-sfx/ASSET_LICENSE.md](fun-sfx/ASSET_LICENSE.md)). Read `SKILL.md` before searching/placing SFX cues. |
| [requirements.txt](requirements.txt) | Python packages (`elevenlabs`, `python-dotenv`, `playwright`, `numpy`, `pillow`). |
| [.env.example](.env.example) | Template for ElevenLabs keys, voice IDs, optional Chrome path, and optional `FUN_SFX_DIR`. |
| [.gitignore](.gitignore) | Excludes `.env*`, user character/resource/inspiration assets, `stage*.html`, `projects/*`, and media outputs while preserving `.gitkeep` folders. |
| [generate_audio.py](generate_audio.py) | Calls ElevenLabs `convert_with_timestamps`, trims silence, stretches tempo, builds `words.json`, and audits timing anchors. |
| [sound_design.py](sound_design.py) | Sound engine: places effects on the animation, ducks them under the voice, masters to `-14 LUFS`, and updates the MP4 without re-rendering the picture. |
| [sound-kit/](sound-kit/README.md) | Its 74 CC0 or generated sounds, sources (`catalog.json`), and guide. |
| [sync_timings.py](sync_timings.py) | Shared CLI helpers (`find_default_project`, `find_chrome_executable`, `resolve_fun_sfx_root`) + `{turn, word, offset}` anchor resolver for `scenes.js` & `cue_sheet.json`. |
| [prepare_clips.py](prepare_clips.py) | Validates clip source bounds/overlaps, extracts `-an` image sequences + optional `bg_montage`, emits `cropped_clips_sheet.png`, and mixes `-14 LUFS` `audio_final.wav`. |
| [validate_project.py](validate_project.py) | Pre-render gate enforcing Zero-SVG, stage purity (`0` hardcoded `scene.id` checks), JS syntax (`node --check`), clip bounds/aspects, cadence CV (`<= 0.35`), and headless Chromium DOM diff fidelity. |
| [render_video.py](render_video.py) | Pre-validates and executes balanced multi-worker Chromium/CDP frame rendering with key deduplication + FFmpeg concat & audio muxing. |
| [qa_check.py](qa_check.py) | Verifies exported MP4 streams, duration, WPM, loudness (`-14 ± 1.5 LUFS`), `final_qa_sheet.png`, and `qa_transitions_sheet.png`. |
| [server.py](server.py) | Local Creator Workspace server (`/creator_workspace`) exposing `/api/projects`, `/api/stages`, `/api/overrides`, `/api/sfx/*`, `/api/export`, and `/api/download`. |
| [creator_workspace.html](creator_workspace.html) | Visual NLE studio: multi-track timeline, drag/resize canvas, cross-slide alignment guides, **Crop Subject (%)**, **Drop Out / + Drop Char**, text/caption editing, theme switching, and export UI. |

### B. Per-Project Files to Create (`projects/<slug>/`, Gitignored)

* `projects/<slug>/project.json`
* `projects/<slug>/script.json`
* `projects/<slug>/scenes.js`
* `projects/<slug>/overrides.json` (`{"texts":{},"transforms":{},"captions":{},"poses":{}}`)
* `projects/<slug>/sfx/cue_sheet.json` (optional transition SFX cues)
* `projects/<slug>/sfx/sound_design.json` (optional sound engine direction: hero hits, mutes, effect level)

### C. Required Schemas

#### `projects/<slug>/project.json`
```json
{
  "name": "<slug>",
  "title": "Human Readable Title",
  "stage_template": "stage.html",
  "fps": 30,
  "width": 1080,
  "height": 1920,
  "char_height": 520,
  "output_video": "<slug>.mp4",
  "resource_video": "resources/<clip_or_recording>.mp4",
  "poses": {
    "pose_key_1": "/characters/<pose_1>.png",
    "pose_key_2": "/characters/<pose_2>.png"
  },
  "clip_specs": [
    { "name": "demo_clip", "start": 5.4, "duration": 3.4, "speed": 1.15, "crop": "crop=960:540:60:490", "w": 800, "h": 450 }
  ],
  "montage_cuts": [
    { "start": 45.0, "duration": 2.4, "speed": 1.15 }
  ]
}
```
* Keys in `poses` populate `/creator_workspace`'s Character Pose dropdown dynamically; keep URLs root-relative (`/characters/...`).

#### `projects/<slug>/script.json`
```json
{
  "title": "Topic Title",
  "tempo": 1.22,
  "gap_seconds": 0.10,
  "lead_silence_seconds": 0.10,
  "tail_silence_seconds": 0.30,
  "turns": [
    { "beat": 1, "speaker": "one", "pose": "pose_key_1", "text": "..." }
  ]
}
```

#### `projects/<slug>/sfx/cue_sheet.json`
```json
{
  "bgm": "0% (none)",
  "ownership_notice": "Bundled SFX recordings have unverified rights; attribution retained.",
  "cues": [
    {
      "id": "<sound-id>",
      "timeline_start_seconds": 5.62,
      "source_start_seconds": 0.0,
      "duration_seconds": 0.65,
      "gain_db": -12.0,
      "fade_ms": 15.0
    }
  ]
}
```

#### `projects/<slug>/scenes.js` Contract
`scenes.js` must define three globals on `window`:
1. **`window.PROJECT_SCENES`**: Contiguous `[0 .. words.total_duration]` cuts with `id`, `start`, `end`, `phase`, `color`, `segs`, `bgMontage`, `char` (`{ side, pose, slideAt } | null`), and optional `charAfter` (`{ side, pose, slideAt }`).
2. **`window.getProjectSceneDynamicInfo(scene, t)`**: Returns `{ discreteKey, animKey, clips }`.
   * Change `discreteKey` strictly when visible static HTML changes.
   * Keep `animKey` steady once settled so `render_video.py` frame deduplication works cleanly.
   * Return `clips` as `[["<img-id>", "<clip_spec.name>", localTimeSec]]`.
3. **`window.renderProjectScene(scene, t, HELPERS)`**: Renders pure HTML/CSS scene cards (`Zero SVG`) tagging every movable group with `data-edit-id="<id>" data-scene-id="${scene.id}"` and every Workspace-editable text node with `data-text-key="<sceneId>.<field>"`.

---

## 4. Initiation Stage (`stage.html`) Setup & Required Engine Snippet

When initiating a project after inspecting `Inspiration/` and receiving Gate 0 approval:

1. Inspect the user's reference video in `Inspiration/` cleanly:
   ```powershell
   ffprobe -v quiet -print_format json -show_format -show_streams "Inspiration/<video.mp4>"
   ffmpeg -y -v error -i "Inspiration/<video.mp4>" -vf "fps=0.5,scale=360:-1,tile=5x4" -frames:v 1 "projects/<slug>/ref_frames/inspiration_sheet.png"
   ```
2. View `inspiration_sheet.png` directly and document a project-local visual spec derived purely from that reference (palette tokens, fonts, safe zones, card/frame styles, caption styling, avatar crop/placement, and background treatment).
3. Create root `stage.html` starting from the minimal **Initiation Stage Contract Snippet** below. Style `#canvas`, `#stage`, `#hud`, `#caption-box`, `.char-layer`, and scene classes purely to match the `Inspiration/` analysis—while keeping all required element IDs, `[data-edit-id]` / `[data-text-key]` hooks, `applyElementOverride`, `getCharState`, and `window.__*` lifecycle functions intact so `validate_project.py`, `render_video.py`, `qa_check.py`, and `creator_workspace.html` integrate out of the box:

```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1080, initial-scale=1.0" />
<title>Project Stage — Initiation Baseline</title>
<style>
  :root { --char-h: 520px; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 1080px; height: 1920px; overflow: hidden; background: #000000; }
  #canvas { position: relative; width: 1080px; height: 1920px; overflow: hidden; }
  #bg-montage-wrap { position: absolute; inset: 0; display: none; z-index: 1; }
  #bg-montage-img { width: 100%; height: 100%; object-fit: cover; display: block; }
  #hud { position: absolute; top: 210px; left: 84px; width: 848px; min-height: 88px; padding: 0 20px; z-index: 20; }
  #stage { position: absolute; top: 324px; left: 84px; width: 848px; height: 1044px; z-index: 10; }
  .char-layer {
    position: absolute; top: calc(1364px - var(--char-h)); height: var(--char-h);
    overflow: visible; z-index: 24; pointer-events: none; display: none; transform-origin: center bottom;
  }
  #char-left { left: 44px; }
  #char-right { right: 140px; }
  .char-layer img { height: var(--char-h); width: auto; display: block; }
  #caption-zone {
    position: absolute; top: 1418px; left: 80px; width: 920px; height: 128px; z-index: 30;
    display: flex; align-items: center; justify-content: center;
  }
  #caption-box { text-align: center; padding: 14px 24px; max-width: 900px; white-space: nowrap; }
  .cap-word { display: inline-block; padding: 4px 8px; margin: 0 4px; border: 2.5px solid transparent; }
  .cap-word.active { padding: 4px 12px; border: 2.5px solid currentColor; }
  /* AGENT: Add CSS typography, colors, backgrounds, cards & caption styles derived from Inspiration/ here while keeping universal safe zones intact. Zero SVG! */
</style>
<link rel="stylesheet" href="/stage_rules.css" />
</head>
<body>
<div id="canvas">
  <div id="bg-montage-wrap"><img id="bg-montage-img" src="" alt="" /></div>
  <div id="hud" data-edit-id="hud"></div>
  <div id="stage"></div>
  <div id="char-left" class="char-layer" data-edit-id="char"><img id="char-left-img" src="" alt="" /></div>
  <div id="char-right" class="char-layer" data-edit-id="char"><img id="char-right-img" src="" alt="" /></div>
  <div id="caption-zone" data-edit-id="caption"><div id="caption-box"></div></div>
</div>
<script>
(() => {
  const params = new URLSearchParams(window.location.search);
  let PROJECT_NAME = params.get("project") || "";
  if (params.get("workspace") === "1") document.body.classList.add("workspace-mode");

  let PROJECT_CFG = null, WORDS_DATA = null, CLIPS_MANIFEST = null;
  let OVERRIDES = { texts: {}, transforms: {}, captions: {}, poses: {}, charClips: [] };
  let OVERRIDES_VER = 0, lastStageKey = "", lastCapKey = "";

  const pad4 = n => String(n).padStart(4, "0");
  const clamp01 = v => Math.max(0, Math.min(1, v));
  const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const txt = (k, fb) => (OVERRIDES?.texts && Object.prototype.hasOwnProperty.call(OVERRIDES.texts, k)) ? OVERRIDES.texts[k] : fb;
  const editAttr = (sceneId, editId) => `data-edit-id="${editId}" data-scene-id="${sceneId}"`;

  function getTransformOverride(sceneId, editId) {
    return OVERRIDES?.transforms?.[sceneId]?.[editId] || OVERRIDES?.transforms?.__global?.[editId] || null;
  }

  function applyElementOverride(el, sceneId, editId, baseTransform = "", directOv = null) {
    if (!el) return;
    const ov = directOv || getTransformOverride(sceneId, editId);
    if (!ov) {
      el.style.transform = baseTransform || "";
      el.style.clipPath = "";
      if (!el.classList.contains("char-layer")) { el.style.width = ""; el.style.height = ""; }
      return;
    }
    const dx = Number(ov.dx || 0), dy = Number(ov.dy || 0);
    const sc = ov.scale != null ? Number(ov.scale) : 1;
    const rot = Number(ov.rotate || 0);
    const ct = Math.max(0, Math.min(95, Number(ov.cropT || 0)));
    const cr = Math.max(0, Math.min(95, Number(ov.cropR || 0)));
    const cb = Math.max(0, Math.min(95, Number(ov.cropB || 0)));
    const cl = Math.max(0, Math.min(95, Number(ov.cropL || 0)));
    if (ov.w) el.style.width = `${Number(ov.w)}px`;
    if (ov.h && !el.classList.contains("char-layer")) el.style.height = `${Number(ov.h)}px`;
    el.style.clipPath = (ct || cr || cb || cl) ? `inset(${ct}% ${cr}% ${cb}% ${cl}%)` : "";
    el.style.transform = `${baseTransform} translate(${dx}px, ${dy}px) scale(${sc}) rotate(${rot}deg)`.trim();
  }

  function clipIdxFor(name, localT, loop = true) {
    const info = CLIPS_MANIFEST && CLIPS_MANIFEST[name];
    if (!info || !info.frames) return 0;
    const idx = Math.floor(Math.max(0, localT) * ((PROJECT_CFG && PROJECT_CFG.fps) || 30)) + 1;
    return loop ? ((idx - 1) % info.frames) + 1 : Math.min(info.frames, idx);
  }

  async function setImgSrcSafe(img, url) {
    if (!img || !url || img.dataset.curUrl === url) return;
    img.dataset.curUrl = url;
    img.src = url;
    try { await img.decode(); } catch (_) {}
  }

  const findScene = t => (window.PROJECT_SCENES || []).find(s => t >= s.start && t < s.end) || (window.PROJECT_SCENES || []).slice(-1)[0];

  function getCharState(scene, t) {
    if (!scene) return null;
    const clips = Array.isArray(OVERRIDES?.charClips) ? OVERRIDES.charClips : [];
    for (let i = clips.length - 1; i >= 0; i--) {
      const c = clips[i];
      if (c && Number.isFinite(Number(c.start)) && Number.isFinite(Number(c.end)) && (t + 0.006) >= Number(c.start) && t < Number(c.end)) {
        return { side: c.side || "left", src: c.src || "", pose: c.pose || c.src || "", slideAt: Number(c.start) - 1, clipId: c.id || "", clipOv: c };
      }
    }
    let ch = (scene.charAfter && t >= scene.charAfter.slideAt) ? scene.charAfter : scene.char;
    const pOv = OVERRIDES?.poses?.[scene.id];
    if (pOv) {
      if (pOv.pose === "none") return null;
      const isDirect = pOv.pose && String(pOv.pose).startsWith("/");
      ch = ch ? { ...ch, pose: pOv.pose || ch.pose, src: isDirect ? pOv.pose : ch.src, side: pOv.side || ch.side }
              : (pOv.pose ? { side: pOv.side || "left", pose: pOv.pose, src: isDirect ? pOv.pose : "", slideAt: scene.start - 1 } : ch);
    }
    return ch || null;
  }

  function getCaptionState(t) {
    const chunk = (WORDS_DATA?.chunks || []).find(c => t >= c.start - 0.04 && t <= c.end + 0.14) || null;
    if (!chunk) return { chunkIdx: -1, wordIdx: -1, chunk: null };
    let wordIdx = chunk.words.findIndex(w => t >= w.start && t <= w.end);
    if (wordIdx === -1) wordIdx = Math.max(0, chunk.words.map(w => t >= w.start).lastIndexOf(true));
    return { chunkIdx: chunk.index, wordIdx, chunk };
  }

  // Extend stampWrap / windowCardHtml here tailored to your Inspiration/ style
  const HELPERS = { txt, esc, editAttr };

  function getFrameKey(frameIdx) {
    const t = frameIdx / ((PROJECT_CFG && PROJECT_CFG.fps) || 30);
    const scene = findScene(t);
    const dyn = window.getProjectSceneDynamicInfo ? window.getProjectSceneDynamicInfo(scene, t) : { discreteKey: scene.id, animKey: String(frameIdx), clips: [] };
    const cap = getCaptionState(t);
    const bgIdx = scene.bgMontage ? clipIdxFor("bg_montage", t - scene.start, true) : 0;
    const clipSig = (dyn.clips || []).map(([id, cname, lt]) => `${id}:${clipIdxFor(cname, lt, false)}`).join(",");
    const ch = getCharState(scene, t);
    const chSig = ch ? `${ch.clipId || ""}:${ch.side}:${ch.src || ch.pose}:${(t >= ch.slideAt && t <= ch.slideAt + 0.24) ? frameIdx : "landed"}` : "none";
    return `${OVERRIDES_VER}|${dyn.discreteKey}|${dyn.animKey}|c${cap.chunkIdx}:${cap.wordIdx}|bg:${bgIdx}|${clipSig}|ch:${chSig}`;
  }

  async function renderFrame(frameIdx) {
    const t = frameIdx / ((PROJECT_CFG && PROJECT_CFG.fps) || 30);
    const scene = findScene(t);
    if (!scene) return;
    const dyn = window.getProjectSceneDynamicInfo ? window.getProjectSceneDynamicInfo(scene, t) : { discreteKey: scene.id, animKey: "0", clips: [] };

    const stageEl = document.getElementById("stage");
    const stageKey = `${OVERRIDES_VER}|${dyn.discreteKey}`;
    if (stageKey !== lastStageKey) {
      lastStageKey = stageKey;
      stageEl.innerHTML = window.renderProjectScene ? window.renderProjectScene(scene, t, HELPERS) : "";
      stageEl.querySelectorAll("[data-edit-id]").forEach(el => {
        el.dataset.baseTransform = el.style.transform || "";
        applyElementOverride(el, scene.id, el.dataset.editId, el.dataset.baseTransform);
      });
    }

    applyElementOverride(document.getElementById("hud"), scene.id, "hud");

    const cap = getCaptionState(t);
    const zone = document.getElementById("caption-zone");
    const box = document.getElementById("caption-box");
    const capKey = `${OVERRIDES_VER}|${cap.chunkIdx}|${cap.wordIdx}`;
    if (capKey !== lastCapKey) {
      lastCapKey = capKey;
      if (!cap.chunk) {
        zone.style.visibility = "hidden";
      } else {
        zone.style.visibility = "visible";
        const ovText = OVERRIDES?.captions?.[String(cap.chunk.index)];
        const words = ovText ? ovText.trim().split(/\s+/).map(w => ({ clean: w.toUpperCase() })) : cap.chunk.words;
        const totalChars = words.map(w => w.clean).join(" ").length;
        const fontSize = totalChars > 22 ? 36 : totalChars > 17 ? 41 : 46;
        const activeW = Math.min(cap.wordIdx, words.length - 1);
        box.innerHTML = words.map((w, i) => `<span class="cap-word ${i === activeW ? "active" : i < activeW ? "spoken" : "upcoming"}" style="font-size:${fontSize}px">${esc(w.clean)}</span>`).join("");
      }
    }
    applyElementOverride(zone, scene.id, "caption");

    const pendingDecodes = [];
    const bgWrap = document.getElementById("bg-montage-wrap");
    if (scene.bgMontage) {
      bgWrap.style.display = "block";
      const idx = clipIdxFor("bg_montage", t - scene.start, true);
      if (idx) pendingDecodes.push(setImgSrcSafe(document.getElementById("bg-montage-img"), `/projects/${PROJECT_NAME}/clips/bg_montage/f_${pad4(idx)}.jpg`));
    } else {
      bgWrap.style.display = "none";
    }

    for (const [elId, cname, localT] of (dyn.clips || [])) {
      const idx = clipIdxFor(cname, localT, false);
      if (idx) pendingDecodes.push(setImgSrcSafe(document.getElementById(elId), `/projects/${PROJECT_NAME}/clips/${cname}/f_${pad4(idx)}.jpg`));
    }

    const ch = getCharState(scene, t);
    const cL = document.getElementById("char-left"), cR = document.getElementById("char-right");
    cL.style.display = "none"; cR.style.display = "none";
    if (ch) {
      const isLeft = ch.side !== "right";
      const wrap = isLeft ? cL : cR;
      wrap.style.display = "block";
      wrap.dataset.charClipId = ch.clipId || "";
      const p = ch.clipOv ? 1 : clamp01((t - ch.slideAt) / 0.22);
      const tx = (isLeft ? -440 : 440) * (1 - (1 - Math.pow(1 - p, 3)));
      applyElementOverride(wrap, scene.id, "char", `translateX(${tx.toFixed(1)}px)`, ch.clipOv || null);
      const src = ch.src || (ch.pose && String(ch.pose).startsWith("/") ? ch.pose : PROJECT_CFG?.poses?.[ch.pose]);
      pendingDecodes.push(setImgSrcSafe(document.getElementById(isLeft ? "char-left-img" : "char-right-img"), src));
    } else {
      cL.dataset.charClipId = ""; cR.dataset.charClipId = "";
    }
    if (pendingDecodes.length) await Promise.all(pendingDecodes);
  }

  const loadScript = src => new Promise((res, rej) => {
    const s = document.createElement("script"); s.src = src; s.onload = res; s.onerror = rej; document.head.appendChild(s);
  });

  window.__setOverrides = async ov => { OVERRIDES = ov || { texts: {}, transforms: {}, captions: {}, poses: {}, charClips: [] }; OVERRIDES_VER++; lastStageKey = ""; lastCapKey = ""; };
  window.__reloadProjectData = async () => {
    const b = Date.now();
    const [cfg, words, man, ov] = await Promise.all([
      fetch(`/projects/${PROJECT_NAME}/project.json?v=${b}`).then(r => r.json()),
      fetch(`/projects/${PROJECT_NAME}/audio/words.json?v=${b}`).then(r => r.json()),
      fetch(`/projects/${PROJECT_NAME}/clips/manifest.json?v=${b}`).then(r => r.json()),
      fetch(`/projects/${PROJECT_NAME}/overrides.json?v=${b}`).then(r => r.ok ? r.json() : null).catch(() => null)
    ]);
    PROJECT_CFG = cfg; WORDS_DATA = words; CLIPS_MANIFEST = man;
    if (ov) OVERRIDES = ov;
    document.documentElement.style.setProperty("--char-h", `${Number(cfg?.char_height || 520)}px`);
    OVERRIDES_VER++; lastStageKey = ""; lastCapKey = "";
  };
  window.__initStage = async () => {
    await loadScript(`/projects/${PROJECT_NAME}/scenes.js?v=${Date.now()}`);
    await window.__reloadProjectData();
    await document.fonts.ready;
    const fps = PROJECT_CFG?.fps || 30;
    return { totalDuration: WORDS_DATA.total_duration, totalFrames: Math.ceil(WORDS_DATA.total_duration * fps), fps };
  };
  window.__getFrameKey = getFrameKey;
  window.__getAllFrameKeys = n => Array.from({ length: n }, (_, i) => getFrameKey(i));
  window.__renderFrame = renderFrame;
  window.__findScene = findScene;
  window.__getSceneInfo = () => ({ scenes: window.PROJECT_SCENES, words: WORDS_DATA, overrides: OVERRIDES });
  window.__collectAllSceneBaseRects = async () => {
    const fps = PROJECT_CFG?.fps || 30, saved = JSON.parse(JSON.stringify(OVERRIDES));
    const bareClips = (saved.charClips || []).map(c => ({ ...c, dx: 0, dy: 0, scale: 1, rotate: 0, cropT: 0, cropR: 0, cropB: 0, cropL: 0 }));
    OVERRIDES = { texts: saved.texts || {}, transforms: {}, captions: saved.captions || {}, poses: saved.poses || {}, charClips: bareClips };
    OVERRIDES_VER++; lastStageKey = ""; lastCapKey = "";
    const out = {};
    for (const sc of (window.PROJECT_SCENES || [])) {
      await renderFrame(Math.max(0, Math.round(Math.min(sc.end - 0.05, sc.start + Math.min(0.9, (sc.end - sc.start) * 0.45)) * fps)));
      const rects = {};
      document.querySelectorAll("[data-edit-id]").forEach(el => {
        if (getComputedStyle(el).display === "none") return;
        const r = el.getBoundingClientRect();
        if (r.width >= 4 && r.height >= 4 && !rects[el.dataset.editId]) {
          rects[el.dataset.editId] = { left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height), originBottom: el.classList.contains("char-layer") };
        }
      });
      out[sc.id] = rects;
    }
    OVERRIDES = saved; OVERRIDES_VER++; lastStageKey = ""; lastCapKey = "";
    await renderFrame(0);
    return out;
  };
  window.__auditTimeline = async () => {
    const fps = PROJECT_CFG?.fps || 30, totalDuration = Number(WORDS_DATA?.total_duration || 0), totalFrames = Math.ceil(totalDuration * fps);
    const scenes = window.PROJECT_SCENES || [], sceneBoundaries = scenes.map(s => ({ id: s.id, t: s.start, bgMontage: Boolean(s.bgMontage) }));
    const charAfterSwaps = scenes.filter(s => s.charAfter).map(s => ({ id: s.id, t: s.charAfter.slideAt, pose: s.charAfter.pose }));
    const clipAspectChecks = [], discreteTransitions = [], noopRebuilds = [], staleDiscreteKeys = [], stampTriggers = [];
    const seenClip = new Set();
    let prevId = null, prevKey = null, prevHtml = null;
    for (let f = 0; f < totalFrames; f++) {
      const t = f / fps, sc = findScene(t);
      const dyn = window.getProjectSceneDynamicInfo ? window.getProjectSceneDynamicInfo(sc, t) : { discreteKey: sc.id, animKey: "0", clips: [] };
      const normHtml = (window.renderProjectScene ? window.renderProjectScene(sc, t, HELPERS) : "").replace(/\s+/g, " ").trim();
      if (sc.id === prevId) {
        if (dyn.discreteKey !== prevKey && normHtml === prevHtml) noopRebuilds.push({ sceneId: sc.id, t: Number(t.toFixed(3)), prevKey, key: dyn.discreteKey });
        if (dyn.discreteKey === prevKey && normHtml !== prevHtml) staleDiscreteKeys.push({ sceneId: sc.id, t: Number(t.toFixed(3)), key: dyn.discreteKey });
        if (dyn.discreteKey !== prevKey) discreteTransitions.push({ sceneId: sc.id, t: Number(t.toFixed(3)), key: dyn.discreteKey });
      }
      for (const [elId, cname] of (dyn.clips || [])) {
        const sig = `${sc.id}:${elId}:${cname}`;
        if (seenClip.has(sig)) continue;
        seenClip.add(sig);
        const spec = (PROJECT_CFG?.clip_specs || []).find(c => c.name === cname);
        if (spec) {
          await renderFrame(f);
          const r = document.getElementById(elId)?.getBoundingClientRect();
          if (r && r.width > 0 && r.height > 0) {
            const dAr = r.width / r.height, sAr = spec.w / spec.h;
            clipAspectChecks.push({ sceneId: sc.id, clip: cname, domSize: [Math.round(r.width), Math.round(r.height)], clipSize: [spec.w, spec.h], aspectDiffPct: Number((Math.abs(dAr - sAr) / Math.max(dAr, sAr) * 100).toFixed(1)) });
          }
        }
      }
      prevId = sc.id; prevKey = dyn.discreteKey; prevHtml = normHtml;
    }
    return { scenes, totalDuration, totalFrames, sceneBoundaries, charAfterSwaps, stampTriggers, discreteTransitions, noopRebuilds, staleDiscreteKeys, clipAspectChecks };
  };
})();
</script>
</body>
</html>
```

---

## 5. ElevenLabs & Environment Setup

1. Copy `.env.example` to `.env` in the repo root (or run `npx -y @elevenlabs/cli@latest onboard init`).
2. Verify authentication safely without spending TTS credits:
   ```powershell
   npx -y @elevenlabs/cli@latest auth status
   npx -y @elevenlabs/cli@latest onboard check
   ```
3. Populate `.env` with `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID_CHARACTER_ONE`, and `ELEVENLABS_VOICE_ID_CHARACTER_TWO` (`npx -y @elevenlabs/cli@latest voices` lists IDs).
4. `generate_audio.py` caches each turn MP3 + alignment JSON under `projects/<slug>/audio/turns/`. Always pass `--skip-tts` when only adjusting tempo or caption chunking.

---

## 6. End-to-End Execution Pipeline

1. **Setup:** `pip install -r requirements.txt` and ensure `ffmpeg`, `ffprobe`, `node`, and Chrome/Chromium are installed.
2. **Gate 0 & Gate 1:** Complete asset intake from `Inspiration/`, `Character sheet/`, `characters/`, and `resources/`; analyze `Inspiration/` visual aesthetic; draft `script.json` (`150–240` words) and obtain explicit user approval.
3. **Audio & Alignment:** `python generate_audio.py --project <slug>`
4. **Clip Prep & Built-in `/fun-sfx` Mix:** Inspect `resources/` contact sheet first and populate `project.json`. If transition SFX cues are wanted, read [fun-sfx/SKILL.md](fun-sfx/SKILL.md), search the built-in catalog via `python fun-sfx/scripts/sfx.py search "<keyword>" --json` (and inspect `references/USE_CASES.md` + `ASSET_LICENSE.md` unverified-rights notices), write sparse anchored cues into `projects/<slug>/sfx/cue_sheet.json`, then run `python prepare_clips.py --project <slug>` (automatically trims & mixes cues via `fun-sfx/scripts/sfx.py`) and inspect `projects/<slug>/ref_frames/cropped_clips_sheet.png`.
5. **Stage & Scenes:** Build bespoke `stage.html` (from Section 4 snippet + `Inspiration/` styling) and `projects/<slug>/scenes.js`, then run:
   ```powershell
   python sync_timings.py --project <slug> --write
   python validate_project.py --project <slug> --json
   python render_video.py --project <slug> --mode preview
   ```
6. **Parallel Render & QA:**
   ```powershell
   python render_video.py --project <slug> --mode render --workers 3
   python sound_design.py --project <slug>   # Motion Kit stages only; rerun after voice or timing changes
   python qa_check.py --project <slug> --json
   ```
   Inspect `final_qa_sheet.png` and `qa_transitions_sheet.png`, confirming `-14.0 ± 1.5 LUFS`, `CV <= 0.35`, `0` SVGs, and zero visual overlaps.
7. **Interactive Refinement (`/creator_workspace`):**
   ```powershell
   python server.py --port 8765
   ```
   Open `http://127.0.0.1:8765/creator_workspace` to fine-tune positions/scales/crops (`Crop Subject %`), toggle character presence (`Drop Out` / `+ Drop Char`), tweak copy/captions/SFX cues, and export the final MP4.

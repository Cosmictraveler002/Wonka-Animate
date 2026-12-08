---
name: video-style-to-skill
description: Dissect any video's editing, pacing, cinematography, visual style, animation/acting, captions, sound design and post-production finish, then turn the findings into a reusable, executable "director" skill/prompt with approval gates and measurable QA targets. Use this whenever the user uploads or links a video (or several) and wants to clone, reverse-engineer, analyze, or learn from its style, editing or direction; asks "how was this made", "what makes this look/feel like that", "make a prompt/skill/template/recipe from this video", "recreate this look for my own stories", or wants to study a Shorts/TikTok/YouTube channel's formula. Works for animation, live action, documentary, explainers, ads, music videos, screen recordings, talking heads and AI-generated video. Trigger even if the user never says the word "skill".
---

# Video Style → Director Skill

Turn **any video** into a **standalone, executable director prompt** (role, rules, intake, approval gates, standards, art/camera/sound direction, pipeline, QA) that a fresh Claude can follow to make *new, original* work in the same style.

The hard part is not writing the prompt. It is making every rule **true to the footage** and **testable**. So this skill separates three things you must never blur:

| Layer | Source | Example |
|---|---|---|
| **Measured** | scripts + pixel/audio math | "median shot 2.2 s, p10 1.1, p90 4.0" |
| **Observed** | you looked at named frames/crops | "eyes are small, hooded, lilac whites (frames 14, 31, 55)" |
| **Inferred** | reasoning from the above | "likely cut-out rig; head swaps between frames" |

Anything you could not determine is **Unknown**, and Unknown becomes a question or a clearly-marked default, never a confident rule.

---

## Non-negotiables

1. **Evidence tags on every rule** while drafting: `[M]` measured, `[O]` observed, `[I]` inferred, `[U]` unknown. Cite the metric, timecode or shot number. Strip tags (or move to an appendix) in the final skill, but keep the discipline.
2. **Never claim to "watch" the video.** You inspect metadata, extracted frames, zoomed crops, audio measurements and a transcript. Say so.
3. **Technique, not identity.** Capture how it is made (line weight, rhythm, palette logic, framing cycle), never who is in it. The generated skill must require a fresh cast, sets, music and voice, must not reproduce logos, channel branding, named characters, catchphrases, specific tracks, or any real/living person's likeness, and must say so in its Core Rules.
4. **Distributions, not averages.** Report median and p10-p90. Classify every finding:
   - **Invariant** (holds in ≥80% of shots/instances) → hard rule ("always/never", with tolerance)
   - **Signature** (40-80%) → default ("prefer X, about N% of the time")
   - **One-off** (<40%) → drop, or list as optional flourish
5. **Sample-size honesty.** One video = one sample. Say "this video does X". Only ≥3 videos from one source justify "this channel's style"; then compute cross-video agreement and keep only what agrees.
6. **Approval gates.** Stop and wait for an explicit "yes" after each gate (A dossier, B blueprint, C final skill). Revisions update the same deliverable, then wait again.
7. **Candour over polish.** Report unrounded match numbers, what is weak, what could not be measured.

---

## Phase 0: Intake & pre-flight

In your **first reply**, ask these together, then wait:

1. **Video(s):** Upload the file(s). How many? Same creator/series? (3+ from one source gives a reliable "house style"; 1 is a single sample.)
2. **Goal:** What should the generated skill produce? (same format with new stories, a different topic in this style, ads, explainers...) Roughly how long is a typical piece?
3. **Executor:** What will run the generated skill? (a) procedural code only, no generators (b) AI image/video/voice tools (c) a human or NLE recipe (Premiere, DaVinci, CapCut, ffmpeg) (d) a live-action shoot plan (e) hybrid. Any environment limits (no network, Python only...)?
4. **Fidelity:** Strict technique match, or "inspired by"? Rank what matters most: pacing/editing, visual look, sound, script/narration, captions.
5. **New-work spec:** Aspect ratio, resolution, fps, length. (Default: same as source.)
6. **Extras:** Transcript or captions file? Music/SFX packs? Anything you already know you love or hate about this video?

Silent **pre-flight** before analysis: `ffmpeg`, `ffprobe`, `python3`, `numpy`, `Pillow` (required); `opencv-python` (camera zoom/pan, optional); `whisper` or `faster-whisper` (word timing, optional). Report anything missing at once, with the fallback ("without opencv, camera moves are judged by eye from strips"). If you only have a URL and no file/network, ask for the file.

---

## Phase 1: Extract (run the scripts, then actually look)

Scripts live in `scripts/` next to this file.

```bash
python scripts/analyze_video.py VIDEO --out analysis/<name>
# optional word timing -> speech pacing and cut-to-word sync
python -m whisper VIDEO --word_timestamps True --output_format json   # or faster-whisper
python scripts/analyze_video.py VIDEO --out analysis/<name> --words words.json
# once you have identified the caption fill colour by eye:
python scripts/caption_probe.py VIDEO --color ffe21a --roi 0.60,0.80 --out analysis/<name>
```

What you get: `metrics.json`, `summary.md`, `shots.csv`, and in `qa/`: `contact_sheet_shots.png`, `transition_strips.png`, `palette.png`, `motion_timeline.png`, `grain_triplet.png`; full-res mid-frames in `frames/`.

Tuning: `--sensitivity 1.5` finds more cuts, `0.7` fewer. `--max-seconds` for a quick pass. For long or multi-video work, run each video into its own folder.

### Mandatory inspection protocol

Numbers are only trusted after eyes confirm them.

1. **View** `contact_sheet_shots.png`, `transition_strips.png`, `motion_timeline.png`, `palette.png`.
2. **Audit detection.** Check each transition strip. List corrections (missed cuts, false positives, mislabelled whip/dissolve) and re-run with a different `--sensitivity` if more than ~10% are wrong. Record the correction rate.
3. **Zoom.** For 6+ representative shots (opening hook, a mid shot, climax, a caption shot, a crowd/wide shot, the ending), open the full-res frame and crop 2-4x on: face, hands, a texture area, a line edge, the background. Note what a viewer would never notice at thumbnail size.
4. **Micro-timing.** At one pose change, one transition, and one caption appearance, extract ~12 consecutive frames (`ffmpeg -ss T -i VIDEO -frames:v 12 f_%02d.png`) and measure: snap vs ease, overshoot, hold length, dim-then-snap.
5. **Classify framing by eye** (the scripts cannot): label every shot extreme-close / close / medium / wide / insert / reaction / establishing, plus subject count and whether a second character reacts. Compute shares and the repetition rule (is the same framing ever repeated back-to-back?).
6. **Read the transcript** (if any) for structure; **listen to the numbers** for sound (see Lens 7).

### Reading the numbers (rough descriptors, not laws)

| Metric | Reading |
|---|---|
| avg shot length | <1.5 s frantic · 1.5-3 s brisk · 3-6 s moderate · >6 s contemplative |
| `shot_len_cv` | <0.35 metronomic · 0.35-0.7 natural · >0.7 deliberately uneven |
| `motion_alive_frames_pct` | ≥95 "never still" · 70-95 mostly moving · <70 holds are part of the style |
| `residual_corr_adjacent` (static shot) | ≈0 grain/lines redrawn every frame (boil) · >0.9 static texture · None = flat/no texture |
| `edge_corr_adjacent` (static shot) | <0.9 on a held shot suggests line boil/wobble re-seeded per frame |
| `stroke_width_px_at_1080w` | **underestimates thin anti-aliased lines by ~25%**; confirm on crops; only meaningful for line art |
| `channel_offset` | exact to 1 px; ≥1 px consistently = deliberate misregistration/chromatic aberration |
| `chroma_to_luma_edge_ratio` | <0.85 chroma softer than luma (also true of 4:2:0, so only compare relatively) |
| `cuts_with_audio_onset_within_100ms_pct` vs `chance_expectation_pct` | well above chance = SFX/music hits placed on cuts |
| `cuts_on_beat_grid_R` vs `..._chance_R` | R ≫ chance with N ≥ 8 cuts = cutting to a beat |
| `tempo_guess_bpm` | trust only if `tempo_confidence_0to1` ≥ 0.2 and speech is not dominant |

### What the scripts cannot see

Framing scale, faces/hands drawing conventions, acting, caption font and word counts, set design, lighting logic, story, humour, and anything under 1 frame of timing. Camera labels come from a global fit and can be fooled by layered parallax or flat-colour art. Cuts between near-identical shots can be missed. Grain/sharpness include codec noise. Treat all as hints for your own inspection.

### Contamination checklist

Crop letterbox/pillarbox bars before judging aspect and palette. Exclude platform watermarks, intro/outro bumpers, sponsor segments, and sped-up or slowed sections from style statistics (analyse them separately). Re-encoded uploads add grain and soften lines.

---

## Phase 2: Dissect through ten lenses

Work through every lens. For each, write rule lines in this form:

`RULE: <imperative, quantified, with tolerance>. [M/O/I/U] evidence: <metric/timecode/shot#>. Class: invariant|signature. Confidence: H/M/L`

**Segment first.** If the opening 3-5 s, the body, and the ending behave differently (they usually do), report each separately.

1. **Story & script.** Hook line (position, tense, what it drops us into), beat structure, when the twist lands (% of runtime), ending line length, sentence length, words/sec (from `--words`), person/POV, comedic or emotional register, title formula (pattern, not wording). *Output: Script & Title Standards.*
2. **Editing rhythm.** Shot-length distribution, cuts/10 s, rhythm regularity, "fresh visual beat" cadence, motion-in-frames %, transition vocabulary and *when each is used* (e.g. whip only at location/time jumps), cut-on-action habits, cut-to-word and cut-to-sound sync. *Output: Pacing & Camera.*
3. **Cinematography & staging.** Framing cycle and shares, forced variety (no back-to-back repeats?), reaction-shot share, camera-move vocabulary (push, drift, orbit, punch-in), lens/DoF feel, angle habits, composition, how the frame is kept filled, parallax depth. *Output: Staging, Framing Variety.*
4. **Visual rendering style.** Line/edge treatment (weight, taper, wobble, ink colour), fill/shading model, palette (hex, count, **roles**), lighting logic per time-of-day/location (key vs shadow split, hard or soft edge), texture vocabulary, depth layers per set, prop treatment (glints, defocus), subject/character design language (silhouette variety, proportions, feature placement, aging cues, hands). For photographic sources: lens, light ratio, colour grade, production design instead. *Output: Art Direction.*
5. **Performance & motion language.** Pose changes (snap or ease, overshoot, settle), expression change interval, blink rate, emotion-to-body-language map (calm, smug, shock, anger, grief), secondary motion, idle loops, lip-sync/jaw style. Live action: blocking, delivery cadence, eyelines. *Output: Acting.*
6. **Text & graphics.** Caption colour/outline/weight, chunk length (via `caption_probe`), position and safe zone, entrance animation, emphasis rules, titles, lower thirds, icons, counters. *Output: Captions.*
7. **Sound.** Voice (pace, tone, mic character), music (function, tempo, loudness vs voice, ducking), SFX vocabulary and density per 10 s, which events get which sound, silence as a tool, integrated loudness. Describe sound by *function and texture*, never by the specific track. *Output: Sound & SFX.*
8. **Post finish.** Black lift, white level, vignette, grain (size, animated or static), bloom/halation, tint/grade, saturation, chroma blur, channel offset, sharpening rim, paper/film texture, frame-rate feel (held on 2s/3s?), and the **order** these are applied in. *Output: Finish.*
9. **Production inference.** How could this be made? (cut-out rig vs frame-by-frame; 2D vs 3D; stock vs shot vs generated; which tools). Choose the **closest reproducible method for the user's executor** and state the gap honestly. *Output: Technical Pipeline.*
10. **Constraints & absences.** What the video **never** does (no handheld shake, no zoom-out, no dissolves, no empty frames, no on-screen logos). Absence across the whole video is a style signal and often the cheapest rule to follow. *Output: "Never" rules.*

---

## Phase 3: Gate A — Style Dossier

Deliver, then **stop for "yes"**:

1. **Style thesis**: one paragraph a stranger could picture.
2. **Measurements table**: the numbers, with how each was measured and the detection-correction rate.
3. **Rule inventory**: invariants / signatures / one-offs, with evidence and confidence.
4. **Evidence images**: contact sheet, strips, palette, 3-5 zoomed crops that justify the finish and design rules.
5. **Unknowns & risks**: what could not be determined, and the proposed default for each.
6. **Originality guard**: the identity elements deliberately excluded from the skill.

---

## Phase 4: Gate B — Skill Blueprint

Before writing, **stop for "yes"** on:

- **Target executor and section map** (see `references/medium_adapters.md` for which template sections to keep, merge or drop for this medium).
- **Hard vs default** classification of every rule; which parameters become user-configurable (length, palette swap, caption colour...).
- **Intake questions** the new skill will ask.
- **Gates** the new skill will enforce (script, design sheet, shot list/storyboard, or whatever fits the medium) and its deliverables.
- **Calibration targets**: a table `metric → target → tolerance → how measured` taken straight from Phase 1-2. The new skill's QA step will check its own output against it.

---

## Phase 5: Gate C — Write the skill

Use `references/output_template.md` (section skeleton plus lens-to-section mapping). Deliver one file, `<style-name>_director_prompt.md`, as an artifact/file, then **stop for approval**.

**Writing rules**

- Imperative voice, concrete numbers with tolerances, ordered in the order work happens.
- Match the voice and density of the user's example skill if they gave one; otherwise follow the template.
- **Hard rules** use "always/never"; **defaults** use "prefer/about"; one-offs appear only as optional flourishes.
- Every noun a creator will need must be actionable by the chosen executor. If a rule cannot be executed there, rewrite it or move it to "Known limits".
- No identity leakage: no source names, titles, character names, brand marks, quotes, track names.
- Keep it short enough to be followed (aim ≤350 lines). Put bulky measurements in a separate `style_evidence.md`, not in the skill.
- Include the new skill's own **Automated QA & Delivery** step, wired to the calibration table, with an honest-match report and a "what came out weaker than planned" note.
- End with **Known limits of this skill**: what it cannot reproduce and why.

**Self-check before showing it**: (1) Could a fresh Claude with no access to the source follow it unambiguously? (2) Is every number testable? (3) Are the invariants really invariant? (4) Is anything copied that is identity rather than technique? (5) Does every Unknown have a default or a question?

---

## Phase 6: Validation loop (strongly recommended)

A skill that reads well can still produce the wrong look. Close the loop:

1. Have the new skill make a **≤10 s test piece** (or, if you cannot render in this environment, a **paper test**: shot list + timing sheet for a sample story).
2. Run `analyze_video.py` on the test piece (paper test: compute the same stats from the shot list).
3. Report a table: calibration target · measured · pass/fail. Give an honest, unrounded overall match.
4. Where the miss is systematic (rule says 2.3 s shots, test yields 3.1 s), **fix the rule** (usually: tighten the number, add a counter-example, or add a QA check), not the test.
5. At most two iterations, then deliver with a candid list of what still differs and what was **not** validated.

---

## Multi-video mode

Analyse each video into its own folder. Align on the same metrics, then keep a rule only if it holds across videos (state "agreed in k of n"). Divergence between videos is information: it marks parameters the new skill should expose as options rather than fix. Report cross-video spread for each calibration target.

## Failure modes to watch

- Treating a metric as style when it is a platform/codec artifact (grain, softness, bitrate).
- Over-fitting to one memorable scene. Count instances before ruling.
- Averaging across segments with different behaviour.
- Writing rules the executor cannot perform ("hand-painted texture" for a code-only executor without a procedural recipe).
- Copying identity (a signature character, a catchphrase, a famous track) and calling it style.
- Reporting a detection as certain when the strips show otherwise.
- Skipping the zoomed inspection and inventing detail that is not on screen.

## Reference files

- `references/output_template.md`: section skeleton of the generated skill, with the lens-to-section map and worked observation → rule examples.
- `references/medium_adapters.md`: per-medium guidance (2D/3D animation, live action, documentary, talking head, explainer, screen recording, ads, music video, compilation, AI-generated) on which signals matter and which sections to keep.

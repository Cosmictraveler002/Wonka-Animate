# Wonka-Animate Universal Stage Layout Rules (9:16 `1080×1920`)

Mandatory safe-zone, margin, padding, and element-scaling specification for **every new or updated `stage*.html`** built with Wonka-Animate. Keeping these values global prevents mobile UI clipping on 19.5:9 / 20:9 phones, eliminates Instagram/Shorts/TikTok action-rail overlaps, keeps captions readable without layout bounce, and ensures character cutouts stay uncropped by default.

---

## 1. Canvas & Horizontal Safe Margins

| Region | Required Geometry (`1080×1920`) | Purpose |
| :--- | :--- | :--- |
| Root Canvas (`#canvas`) | `width: 1080px; height: 1920px; overflow: hidden;` | Exact 9:16 render viewport (`30 fps`). |
| Left Margin Floor (`#hud`, `#stage`) | `left >= 80px` (standard `84px`–`88px`) | Clears curved screen edges & 19.5:9 / 20:9 phone horizontal overscan (`left: 48px–56px` clips borders). |
| Right Action-Rail Clearance (`#hud`, `#stage`, primary cards, CTAs) | `right edge <= 940px` (`width <= 848px` when `left >= 84px`; `>= 140px–172px` clear from right edge) | Keeps cards, phones, badges, and buttons out of Instagram's right-side Like/Comment/Share rail. |
| Left Character (`#char-left`) | `left >= 34px` (`40px–44px` standard; never negative `-14px`) | Prevents phone overscan from slicing outer shoes/arms. |
| Right Character (`#char-right`) | `right >= 140px` (or left-anchored cleanly in single-side themes like `left: 34px`) | Keeps right-hand presenter avatars clear of the right-edge action buttons. |

---

## 2. Vertical Zones & Dead-Air Prevention

| Element | Required Geometry (`1080×1920`) | Notes |
| :--- | :--- | :--- |
| Top Progress HUD (`#hud`) | `top: 204px–210px`, `height: 78px–94px`, horizontal padding `18px–22px` | Clears status bar / Reels camera notch & header chrome. |
| Primary Scene Stage (`#stage`) | `top: 308px–340px`, `height: 1028px–1068px` (bottom edge around `1368px–1376px`) | Distribute elements vertically so scenes do not leave dead empty lower voids. |
| Caption Zone (`#caption-zone`) | `top >= 1418px`, height `~128px` (bottom `<= 1560px`, `>= 360px` bottom clearance), `left >= 80px`, `width <= 920px` | Clears bottom caption/username overlays while staying visually anchored below characters and cards. |

---

## 3. Scaling, Padding & Anti-Jump Mechanics

1. **Demo / Screen-Recording Frames (`.window-card` / `.window-body`):**
   - When a beat showcases live UI or 3D footage, size `.window-body` cleanly at `430px–560px` height (`object-fit: cover`) aligned to `clip_specs` aspect ratio (`aspectDiffPct <= 25%` target, hard fail `> 60%`).
2. **Character Sizing & Uncropped Shoes (`.char-layer`):**
   - Default height scales via `--char-h` (`440px–528px`), anchored near the stage floor (`top: calc(1364px - var(--char-h))`), `transform-origin: center bottom`, `width: auto`, `overflow: visible`.
   - Never hard-crop shoes with fixed `overflow: hidden` in CSS; apply waist-up / chest-up framing non-destructively via Director Studio's **Crop Subject (%)** (`clipPath: inset(...)`).
   - Dropped timeline `charClips` appear settled immediately (`offset = 0`) at `start` (`t + 0.006 >= start && t < end`) instead of starting `-440px` off-screen.
3. **Typography, Padding & Contrast:**
   - Card padding: `18px–30px`; vertical stack gap: `14px–22px`; badge/pill text: `>= 18px` (`padding: 4px 12px`–`8px 18px`).
   - Avoid tiny `< 18px` micro-copy on the `1080×1920` canvas.
4. **Caption Stability & Readability (`#caption-box`, `.cap-word`):**
   - Max `1–3` spoken words per chunk (hard limit `<= 4`), `white-space: nowrap`, padding `12px 22px`–`14px 24px`, centered inside `max-width: 900px`.
   - Dynamically scale `.cap-word` font size down for wider chunks (`46px` default, `41px` above `17` chars, `36px` above `22` chars).
   - Give inactive `.cap-word` spans `border: 2.5px solid transparent` matching `.cap-word.active`'s solid `2.5px` border so highlighting the active word adds **0px layout shift**.

---

## 4. How These Rules Stay Synced Across Machines & Pull Requests

- **Tracked Stylesheet (`/stage_rules.css`):** Universal structural defaults loaded right before `</head>` of every `stage*.html`.
- **Automatic Stage Synchronizer (`python sync_stage_rules.py`):** Upgrades existing local (gitignored) `stage*.html` files cleanly to match horizontal/vertical safe zones, caption bounds, and `/stage_rules.css` linking without overwriting custom colors or themes.
  - Runs automatically on `server.py` startup.
  - Runs automatically after `git pull` when `.githooks/post-merge` is enabled (`git config core.hooksPath .githooks`).
- **Pre-Render & CI Gate (`validate_project.py` + `.github/workflows/stage-rules-ci.yml`):**
  - Audits live Chromium rendered rects (`#hud`, `#stage`, `#caption-zone`, `.char-layer`) before export.
  - Runs on every GitHub PR to verify tracked engine scripts, `agent.md`'s Initiation `stage.html` snippet, privacy exclusions, and Zero-SVG rules remain compliant.

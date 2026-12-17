## Summary
<!-- Describe what engine, rule, or documentation change this pull request makes -->

## Universal Stage Rules & Privacy Checklist
- [ ] **No private assets committed:** Verified `stage*.html`, `director_skill.md.md`, `assets/`, `projects/`, `characters/`, `My characters/`, `Character sheet/`, `Inspiration/`, `resources/`, `.env`, and media outputs remain untracked by `.gitignore`.
- [ ] **Universal margins & scaling preserved:** Updated [STAGE_LAYOUT_RULES.md](STAGE_LAYOUT_RULES.md), [stage_rules.css](stage_rules.css), and the Initiation `stage.html` snippet in [agent.md](agent.md) keep `#hud` / `#stage` at `left >= 84px`, `width <= 848px`, `#char-left >= 34px`, `#char-right >= 140px`, `#caption-zone` `top >= 1418px`, uncropped default `.char-layer` (`overflow: visible`), and non-jumping `.cap-word` borders.
- [ ] **Local stage updater tested:** Verified `python sync_stage_rules.py --verify-contract` passes (and running `python sync_stage_rules.py` updates local `stage*.html` cleanly).
- [ ] **Zero SVG & Validation Gate:** Ran `python validate_project.py` cleanly on local test project(s) with `0` SVG hits and `0` JS/Python syntax errors.

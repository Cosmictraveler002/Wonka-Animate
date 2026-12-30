# Wonka-Animate

Read [agent.md](agent.md) before making or changing a video. It holds the full workflow and rules.

## Sound engine
- After rendering a video whose stage exposes Motion Kit scenes (`nodes`), run `python sound_design.py --project <slug>`, then `python qa_check.py --project <slug> --json`.
- Read [sound-kit/README.md](sound-kit/README.md) before directing sound. Per-video choices go in `projects/<slug>/sfx/sound_design.json`, never in `sound_design.py`.
- Run it again if the voice or scene timing changes. The picture is not re-rendered.
- For any other stage, use `/fun-sfx` cues in `cue_sheet.json`.
- Keep background music off unless the user asks for it.
- `--ears` uploads the audio to Google for a listening report. Ask the user first.

import argparse
import base64
import hashlib
import json
import os
import subprocess
import wave
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from elevenlabs import ElevenLabs, VoiceSettings

import sync_timings

ROOT = Path(__file__).resolve().parent


def load_env() -> None:
    load_dotenv(ROOT / ".env", override=True)


def decode_to_wav(mp3_path: Path, wav_path: Path, sr: int = 48000) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(mp3_path), "-ac", "1", "-ar", str(sr), "-sample_fmt", "s16", str(wav_path)],
        check=True,
    )


def apply_tempo(in_wav: Path, out_wav: Path, tempo: float, sr: int = 48000) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(in_wav), "-af", f"atempo={tempo:.4f}", "-ac", "1", "-ar", str(sr), "-sample_fmt", "s16", str(out_wav)],
        check=True,
    )


def read_wav_i16(wav_path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0, sr


def write_wav_i16(wav_path: Path, samples: np.ndarray, sr: int = 48000) -> None:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def detect_speech_bounds(samples: np.ndarray, sr: int, threshold_db: float = -44.0) -> tuple[float, float]:
    win = max(1, int(sr * 0.01))
    n_wins = len(samples) // win
    if n_wins == 0:
        return 0.0, len(samples) / sr
    trimmed = samples[: n_wins * win].reshape(n_wins, win)
    rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-12)
    active = np.where(20.0 * np.log10(rms) > threshold_db)[0]
    if len(active) == 0:
        return 0.0, len(samples) / sr
    return max(0.0, (active[0] * win) / sr - 0.015), min(len(samples) / sr, ((active[-1] + 1) * win) / sr + 0.025)


def chars_to_words(alignment: dict, offset_shift: float) -> list[dict]:
    words, cur_chars, cur_start, cur_end = [], [], None, None
    for ch, s, e in zip(alignment["characters"], alignment["character_start_times_seconds"], alignment["character_end_times_seconds"]):
        if ch.isspace():
            if cur_chars:
                words.append({"word": "".join(cur_chars), "start": max(0.0, cur_start - offset_shift), "end": max(0.0, cur_end - offset_shift)})
                cur_chars, cur_start, cur_end = [], None, None
        else:
            if cur_start is None:
                cur_start = s
            cur_end = e
            cur_chars.append(ch)
    if cur_chars:
        words.append({"word": "".join(cur_chars), "start": max(0.0, cur_start - offset_shift), "end": max(0.0, cur_end - offset_shift)})
    for w in words:
        if w["end"] <= w["start"]:
            w["end"] = w["start"] + 0.04
    return words


def build_caption_chunks(words: list[dict]) -> list[dict]:
    chunks, buf, buf_chars = [], [], 0

    def flush():
        nonlocal buf, buf_chars
        if not buf:
            return
        chunks.append({
            "index": len(chunks),
            "turn_index": buf[0]["turn_index"],
            "speaker": buf[0]["speaker"],
            "start": round(buf[0]["start"], 4),
            "end": round(buf[-1]["end"], 4),
            "words": [{"text": w["word"], "clean": w["word"].upper(), "start": round(w["start"], 4), "end": round(w["end"], 4)} for w in buf],
        })
        buf, buf_chars = [], 0

    for w in words:
        wlen = len(w["word"])
        if buf and (w["turn_index"] != buf[-1]["turn_index"] or len(buf) >= 3 or (buf_chars + 1 + wlen > 19 and len(buf) >= 2)):
            flush()
        buf.append(w)
        buf_chars += (1 if buf_chars else 0) + wlen
        if w["word"][-1] in ".?!,:;":
            flush()
    flush()
    return chunks


def generate_project_audio(project_name: str, skip_tts: bool = False) -> dict:
    load_env()
    proj_dir = ROOT / "projects" / project_name
    script_cfg = json.loads((proj_dir / "script.json").read_text(encoding="utf-8"))
    out_dir = proj_dir / "audio"
    turns_dir = out_dir / "turns"
    turns_dir.mkdir(parents=True, exist_ok=True)

    voice_one = os.environ.get("ELEVENLABS_VOICE_ID_CHARACTER_ONE", "").strip()
    voice_two = os.environ.get("ELEVENLABS_VOICE_ID_CHARACTER_TWO", "").strip()
    tempo = float(script_cfg.get("tempo", 1.22))
    gap_s = float(script_cfg.get("gap_seconds", 0.10))
    lead_s = float(script_cfg.get("lead_silence_seconds", 0.10))
    tail_s = float(script_cfg.get("tail_silence_seconds", 0.30))

    client = None if skip_tts else ElevenLabs(api_key=os.getenv("ELEVENLABS_API_KEY"))
    sr = 48000
    master_parts = [np.zeros(int(lead_s * sr), dtype=np.float32)]
    cursor = lead_s
    all_words, turn_records = [], []

    turns = script_cfg["turns"]
    for idx, turn in enumerate(turns):
        speaker = turn["speaker"]
        voice_id = voice_one if speaker == "one" else voice_two
        stab, sim = (0.45, 0.80) if speaker == "one" else (0.35, 0.80)
        turn_hash = hashlib.sha256(f"{turn['text']}|{voice_id}|{stab}|{sim}".encode("utf-8")).hexdigest()[:12]

        mp3_path = turns_dir / f"turn_{idx:02d}_{speaker}.mp3"
        raw_wav = turns_dir / f"turn_{idx:02d}_{speaker}_raw.wav"
        trim_wav = turns_dir / f"turn_{idx:02d}_{speaker}_trim.wav"
        fast_wav = turns_dir / f"turn_{idx:02d}_{speaker}_fast.wav"
        meta_path = turns_dir / f"turn_{idx:02d}_{speaker}.json"

        use_cache = False
        if meta_path.exists() and mp3_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if not voice_id:
                voice_id = meta.get("voice_id", "")
            if meta.get("text") == turn["text"] and meta.get("voice_id") == voice_id:
                use_cache = True
            elif skip_tts:
                use_cache = True

        if use_cache:
            alignment = meta["alignment"]
        else:
            if client is None:
                raise RuntimeError(f"Missing cached audio for turn {idx} and skip_tts=True")
            if not voice_id:
                env_key = "ELEVENLABS_VOICE_ID_CHARACTER_ONE" if speaker == "one" else "ELEVENLABS_VOICE_ID_CHARACTER_TWO"
                raise RuntimeError(f"Missing {env_key} in .env for speaker '{speaker}'.")
            print(f"[turn {idx:02d}] synthesizing ({speaker}, {voice_id})")
            resp = client.text_to_speech.convert_with_timestamps(
                voice_id=voice_id,
                text=turn["text"],
                model_id="eleven_v4",
                output_format="mp3_44100_128",
                voice_settings=VoiceSettings(stability=stab, similarity_boost=sim),
                apply_text_normalization="on",
            )
            mp3_path.write_bytes(base64.b64decode(resp.audio_base_64))
            align_obj = resp.alignment or resp.normalized_alignment
            alignment = align_obj.model_dump()
            meta_path.write_text(
                json.dumps({
                    "hash": turn_hash,
                    "text": turn["text"],
                    "speaker": speaker,
                    "voice_id": voice_id,
                    "alignment": alignment,
                    "normalized_alignment": resp.normalized_alignment.model_dump() if resp.normalized_alignment else None,
                }, indent=2),
                encoding="utf-8",
            )

        decode_to_wav(mp3_path, raw_wav, sr=sr)
        samples, _ = read_wav_i16(raw_wav)
        trim_start, trim_end = detect_speech_bounds(samples, sr)
        local_words = chars_to_words(alignment, 0.0)
        if local_words:
            trim_start = min(trim_start, max(0.0, local_words[0]["start"] - 0.015))
            trim_end = max(trim_end, min(len(samples) / sr, local_words[-1]["end"] + 0.025))

        seg = samples[int(round(trim_start * sr)):int(round(trim_end * sr))]
        old_dur = len(seg) / sr
        write_wav_i16(trim_wav, seg, sr=sr)
        apply_tempo(trim_wav, fast_wav, tempo, sr=sr)
        fast_seg, _ = read_wav_i16(fast_wav)
        new_dur = len(fast_seg) / sr
        scale = new_dur / old_dur if old_dur > 0 else 1.0

        for w in chars_to_words(alignment, trim_start):
            ws, we = w["start"] * scale, w["end"] * scale
            all_words.append({
                "word": w["word"],
                "start": round(cursor + min(ws, max(0.0, new_dur - 0.03)), 4),
                "end": round(cursor + min(max(we, ws + 0.04), new_dur), 4),
                "turn_index": idx,
                "speaker": speaker,
            })

        turn_records.append({
            "index": idx, "beat": turn["beat"], "speaker": speaker, "pose": turn["pose"],
            "start": round(cursor, 4), "end": round(cursor + new_dur, 4),
            "duration": round(new_dur, 4), "text": turn["text"],
        })

        master_parts.append(fast_seg)
        cursor += new_dur
        if idx < len(turns) - 1:
            master_parts.append(np.zeros(int(gap_s * sr), dtype=np.float32))
            cursor += gap_s

    master_parts.append(np.zeros(int(tail_s * sr), dtype=np.float32))
    cursor += tail_s
    write_wav_i16(out_dir / "voice_dry.wav", np.concatenate(master_parts), sr=sr)

    chunks = build_caption_chunks(all_words)
    for i in range(len(chunks) - 1):
        if chunks[i]["turn_index"] == chunks[i + 1]["turn_index"] and chunks[i + 1]["start"] - chunks[i]["end"] < 0.25:
            chunks[i]["end"] = chunks[i + 1]["start"]

    payload = {
        "total_duration": round(cursor, 4),
        "word_count": len(all_words),
        "wpm": round((len(all_words) / cursor) * 60.0, 1),
        "turns": turn_records,
        "words": all_words,
        "chunks": chunks,
    }
    (out_dir / "words.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        import sync_timings
        timing_res = sync_timings.check_project_timings(project_name, write=False)
        if timing_res.get("drifts"):
            print(f"[timings] {len(timing_res['drifts'])} anchor drift(s) detected; run `python sync_timings.py --project {project_name} --write` to update.")
    except Exception as exc:
        print(f"[timings] Audit warning: {exc}")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate ElevenLabs dialogue audio & word alignment.")
    parser.add_argument("--project", default=None)
    parser.add_argument("--skip-tts", action="store_true")
    args = parser.parse_args()
    project = args.project or sync_timings.find_default_project(ROOT)
    res = generate_project_audio(project, skip_tts=args.skip_tts)
    print(f"Audio ready for '{project}': {res['total_duration']}s, {res['word_count']} words, {res['wpm']} WPM")


if __name__ == "__main__":
    main()

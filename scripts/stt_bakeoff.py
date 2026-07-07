#!/usr/bin/env python3
"""STT bake-off: run Sarvam and Deepgram over a folder of call recordings.

Feeds the AD-5 provider decision (architecture MEMLOG). Makes REAL, PAID API
calls — needs SARVAM_API_KEY and/or DEEPGRAM_API_KEY in the environment (or
apps/api/.env). A provider without a key is skipped with a visible warning.

Run from apps/api/ with >=5 representative recordings (Hindi / Hinglish /
English, phone-quality):

    python ../../scripts/stt_bakeoff.py --dir ~/recordings [--out report.md]

Target to judge latency against: <=20s for a 5-minute call (PRD FR-6).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# Make sure app is importable when run from apps/api/
sys.path.insert(0, ".")

AUDIO_SUFFIXES = {".wav", ".mp3", ".ogg", ".m4a", ".flac"}
CONTENT_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
}
LATENCY_TARGET_NOTE = "Target: <=20s end-to-end for a 5-minute call (FR-6)."


def md_cell(text: str) -> str:
    """Make arbitrary text (transcripts, error messages) safe inside a table cell."""
    return text.replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def main() -> None:
    from app.core.config import settings
    from app.services.transcription import (
        DeepgramTranscriptionProvider,
        SarvamTranscriptionProvider,
        TranscriptionError,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, help="folder of recordings (wav/mp3/ogg)")
    parser.add_argument("--out", default=None, help="write the markdown report here too")
    args = parser.parse_args()

    recordings_dir = Path(args.dir).expanduser()
    if not recordings_dir.is_dir():
        sys.exit(f"Not a directory: {recordings_dir}")
    recordings = sorted(p for p in recordings_dir.iterdir() if p.suffix.lower() in AUDIO_SUFFIXES)
    if not recordings:
        sys.exit(f"No audio files ({', '.join(sorted(AUDIO_SUFFIXES))}) found in {args.dir}")

    providers = {}
    if settings.sarvam_api_key:
        providers["sarvam"] = SarvamTranscriptionProvider(settings.sarvam_api_key)
    else:
        print("WARNING: SARVAM_API_KEY not set — skipping Sarvam", file=sys.stderr)
    if settings.deepgram_api_key:
        providers["deepgram"] = DeepgramTranscriptionProvider(settings.deepgram_api_key)
    else:
        print("WARNING: DEEPGRAM_API_KEY not set — skipping Deepgram", file=sys.stderr)
    if not providers:
        sys.exit("No provider keys configured — nothing to bake off.")

    lines = [
        "# STT bake-off report",
        "",
        f"Recordings: {len(recordings)} from `{args.dir}` · Providers: {', '.join(providers)}",
        "",
        LATENCY_TARGET_NOTE,
        "",
        "| file | provider | latency s | duration s | est. ₹ | language | transcript |",
        "|---|---|---|---|---|---|---|",
    ]

    for recording in recordings:
        audio = recording.read_bytes()
        content_type = CONTENT_TYPES[recording.suffix.lower()]
        for name, provider in providers.items():
            print(f"{recording.name} → {name} ...", flush=True)
            started = time.monotonic()
            try:
                result = provider.transcribe(audio, content_type)
            except TranscriptionError as exc:
                latency = time.monotonic() - started
                failure = md_cell(str(exc))
                lines.append(
                    f"| {recording.name} | {name} | {latency:.1f} | — | — | — | FAILED: {failure} |"
                )
                continue
            latency = time.monotonic() - started
            transcript = md_cell(result.transcript)
            duration = (
                f"{result.duration_seconds:.1f}" if result.duration_seconds is not None else "?"
            )
            cost = f"{result.cost_estimate_inr}" if result.cost_estimate_inr is not None else "?"
            lines.append(
                f"| {recording.name} | {name} | {latency:.1f} | {duration} "
                f"| {cost} | {result.language} | {transcript} |"
            )

    report = "\n".join(lines) + "\n"
    print("\n" + report)
    if args.out:
        Path(args.out).write_text(report)
        print(f"Report written to {args.out}")
    print("Next: judge Hinglish accuracy by ear/eye, then fill the MEMLOG decision record.")


if __name__ == "__main__":
    main()

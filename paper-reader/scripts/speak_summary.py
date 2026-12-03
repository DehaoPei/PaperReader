"""Generate a US English WAV using one of the Paper Reader voices."""
import argparse
import asyncio
from pathlib import Path
import random
import subprocess
import tempfile
import wave

PREFERRED_VOICES = ("Andrew", "Ava")
ONLINE_VOICES = (*PREFERRED_VOICES, "Guy", "Christopher", "Jenny")
LOCAL_VOICES = ("David", "Mark", "Zira")
VOICES = (*ONLINE_VOICES, *LOCAL_VOICES)


def generate(transcript: Path, output: Path, voice: str) -> float:
    if output.suffix.lower() != ".wav":
        raise ValueError("Output must use the .wav extension")
    if output.resolve() == transcript.resolve():
        raise ValueError("Transcript and audio must have different paths")
    text = transcript.read_text(encoding="utf-8-sig").strip()
    if not text:
        raise ValueError("Transcript is empty")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="paper-reader-voice-", dir=output.parent) as folder:
        folder = Path(folder)
        if voice in ONLINE_VOICES:
            from edge_tts import Communicate

            source = folder / "speech.mp3"
            speech = Communicate(text, f"en-US-{voice}Neural", rate="-4%", connect_timeout=15, receive_timeout=25)
            asyncio.run(speech.save(str(source)))
        else:
            source = folder / "speech.wav"
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-File", str(Path(__file__).with_name("speak_summary.ps1")),
                 "-Transcript", str(transcript.resolve()), "-Output", str(source), "-Voice", voice],
                check=True,
            )
        rendered = folder / "summary.wav"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(source),
             "-af", "afade=t=in:d=0.025,loudnorm=I=-19:TP=-2:LRA=7",
             "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(rendered)],
            check=True,
        )
        with wave.open(str(rendered), "rb") as audio:
            duration = audio.getnframes() / audio.getframerate()
            if duration <= 0 or not audio.readframes(1):
                raise ValueError("Synthesizer returned empty WAV")
        rendered.replace(output)
    return duration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--voice", choices=("random", *VOICES), default="random",
        help="Random draws equally from all eight voices. Preferred choices for manual selection: Andrew, Ava.",
    )
    args = parser.parse_args()
    voice = random.choice(VOICES) if args.voice == "random" else args.voice
    print(f"Voice: {voice}", flush=True)
    duration = generate(args.transcript, args.output, voice)
    print(f"Verified WAV: {duration:.1f} seconds")


if __name__ == "__main__":
    main()

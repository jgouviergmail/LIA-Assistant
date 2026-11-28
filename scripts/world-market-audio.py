"""Generate the language quarter's daytime ambience once; the key arrives on stdin.

A popular open-air market on the town's square: a cheerful crowd at varied distances with no
intelligible words, vendors calling out a little way off, crates set down, paper bags, coins,
footsteps on cobbles and the fountain trickling. One provider generation of a seamless
thirty-second loop, mastered like every other ambience of the manifest (owner request,
2026-11-20: "ambiance marché populaire" in the quarter by day).

Never stores or logs credentials. A successful generation's receipt is reused to avoid charging
twice after a later failure. Runtime playback uses only the local asset.
"""

from __future__ import annotations

import argparse
import getpass
import json
import re
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

RATE = 32000
ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "apps/web/public/world/audio/v1"
API = "https://api.elevenlabs.io/v1/sound-generation"
ASSET_ID = "market"
LOOP_SECONDS = 30.0
REQUEST: dict[str, Any] = {
    "text": (
        "Lively open-air street market on a small town square on a sunny morning: a cheerful "
        "crowd chatting at varied distances with no intelligible words, vendors calling out a "
        "little way off, crates set down, paper bags rustling, footsteps on cobblestones, a "
        "fountain trickling. No music, no close voice, no sudden loud event. Seamless evolving "
        "background loop, consistent perspective and loudness."
    ),
    "duration_seconds": LOOP_SECONDS,
    "loop": True,
    "prompt_influence": 0.5,
    "model_id": "eleven_text_to_sound_v2",
}


def generate(key: str, work: Path) -> tuple[Path, dict[str, Any]]:
    """One paid generation, or the receipt of the one already made for the same request."""
    source, receipt = work / "market-source.mp3", work / "market-receipt.json"
    if source.exists() and receipt.exists():
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        if (
            saved["request"] == REQUEST
            and saved["source_sha256"] == sha256(source.read_bytes()).hexdigest()
        ):
            return source, saved
        raise SystemExit("Existing receipt differs; inspect before another paid request")
    request = Request(
        API + "?output_format=mp3_44100_128",
        data=json.dumps(REQUEST).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=240) as response:
            content = response.read(20 * 1024 * 1024 + 1)
            if len(content) > 20 * 1024 * 1024 or not response.headers.get(
                "Content-Type", ""
            ).startswith("audio/"):
                raise SystemExit("Unexpected bounded audio response")
            charged = response.headers.get("character-cost")
            saved = {
                "request": REQUEST,
                "status": response.status,
                "billed_credits": int(charged) if charged and charged.isdigit() else None,
                "source_sha256": sha256(content).hexdigest(),
            }
    except HTTPError as error:
        # The provider says why it refused, in a bounded body that never echoes the credential.
        detail = error.read(600).decode("utf-8", "replace")
        raise SystemExit(
            "ElevenLabs HTTP " + str(error.code) + ": " + detail + "; no automatic paid retry"
        ) from None
    # A lost connection and a read that never ends are both OSErrors.
    except OSError:
        raise SystemExit("ElevenLabs gave no answer; check the account before any retry") from None
    source.write_bytes(content)
    receipt.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    return source, saved


def ffmpeg(*arguments: str) -> str:
    """Run ffmpeg quietly and return what it says on stderr (its measurements live there)."""
    done = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stderr


def duration(path: Path) -> float:
    value = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    )
    return float(value.strip())


def master(source: Path, destination: Path) -> None:
    """Two-pass -22 LUFS / -6 dBTP, like every ambience of the manifest, and no fade: it loops."""
    trim = f"atrim=0:{LOOP_SECONDS},asetpts=PTS-STARTPTS"
    first = ffmpeg(
        "-i",
        str(source),
        "-af",
        trim + ",loudnorm=I=-22:TP=-6:LRA=7:print_format=json",
        "-f",
        "null",
        "-",
    )
    stats, _ = json.JSONDecoder().raw_decode(first[first.rfind("{") :])
    if not re.fullmatch(r"-?\d+(\.\d+)?", stats["input_i"]):
        raise SystemExit("No loudness measured for the market")
    ffmpeg(
        "-i",
        str(source),
        "-af",
        trim
        + ",loudnorm=I=-22:TP=-6:LRA=7:linear=true:measured_I="
        + stats["input_i"]
        + ":measured_TP="
        + stats["input_tp"]
        + ":measured_LRA="
        + stats["input_lra"]
        + ":measured_thresh="
        + stats["input_thresh"]
        + ":offset="
        + stats["target_offset"],
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-c:a",
        "libmp3lame",
        "-b:a",
        "64k",
        str(destination),
    )


def merge_manifest(manifest: dict[str, Any], asset: dict[str, Any]) -> dict[str, Any]:
    """Install the market as a new asset of the next revision."""
    return {
        **manifest,
        "asset_revision": manifest["asset_revision"] + 1,
        "assets": [entry for entry in manifest["assets"] if entry["id"] != ASSET_ID] + [asset],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    print("Ready for one-time credential on stdin", flush=True)
    key = (
        getpass.getpass("One-time credential (not echoed): ")
        if sys.stdin.isatty()
        else sys.stdin.readline().strip()
    )
    if not key.startswith("sk_") or len(key) > 256:
        raise SystemExit("Missing one-time credential")
    source, receipt = generate(key, args.work)
    key = ""
    print("market: generated; credits=" + str(receipt["billed_credits"]), flush=True)
    destination = args.work / (ASSET_ID + ".mp3")
    master(source, destination)
    asset = {
        "id": ASSET_ID,
        "file": destination.name,
        "text": REQUEST["text"],
        "duration_seconds": duration(destination),
        "loop": True,
        "provider": "elevenlabs",
        "model": REQUEST["model_id"],
        "state": "generated",
        "status": receipt["status"],
        "billed_credits": receipt["billed_credits"],
        "bytes": destination.stat().st_size,
        "sha256": sha256(destination.read_bytes()).hexdigest(),
        "source_sha256": receipt["source_sha256"],
        "composition_source": "scripts/world-market-audio.py",
        "encoding": "MP3 mono 32000 Hz 64 kbit/s",
        "normalization": "Two-pass -22 LUFS / -6 dBTP target before MP3 encoding",
    }
    manifest_path = TARGET / "provenance.json"
    manifest = merge_manifest(json.loads(manifest_path.read_text(encoding="utf-8")), asset)
    shutil.copyfile(destination, TARGET / destination.name)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("Market installed; credential discarded", flush=True)


if __name__ == "__main__":
    main()

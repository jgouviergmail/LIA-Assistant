"""Compose the World's terrace ambience once from three generated layers; key arrives on stdin.

A soft original summer tune, small waves on a shore and, now and then, two cocktail
glasses clinking in the background: three provider generations, mixed offline into one
seamless thirty-second loop. It replaces the cicadas, which the owner found stressful
(2026-11-18). Each layer is normalized to its own loudness before the mix, so the waves
and the glasses stay behind the music whatever level the provider returned; the mix is
then mastered like every other ambience of the manifest.

Never stores or logs credentials. Successful generation receipts are reused to avoid
charging twice after a later failure. Runtime playback uses only the local asset.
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
API = "https://api.elevenlabs.io/v1/"
ASSET_ID = "terrace"
REPLACED_ID = "cicadas"
#: The loop's length, and where in the generated tune it is taken: away from any intro
#: or ending, its last seconds folded back over its first so that the loop has no seam.
LOOP_SECONDS = 30.0
MUSIC_FROM = 15.0
FOLD_SECONDS = 6.0
#: Where the glasses clink in the loop, in seconds, and how far below the loop's level.
CLINKS = ((8.6, 0.0), (21.3, -4.0))
#: Each layer's own loudness before the mix (LUFS): the music leads, the rest stays behind.
LEVELS = {"music": -24.0, "waves": -35.0, "clink": -33.0}
LAYERS = {
    "music": (
        "music",
        {
            "prompt": (
                "Soft, warm instrumental for a sunny Mediterranean terrace on a summer "
                "afternoon: a gentle nylon-string acoustic guitar playing a relaxed "
                "bossa-nova-tinged pattern, a light brushed shaker, a mellow upright bass "
                "and a few soft vibraphone notes. Calm, carefree and unhurried, around 90 "
                "BPM, one steady groove from start to end with no intro, no build-up, no "
                "climax and no ending. Entirely original, no recognizable melody, no vocals."
            ),
            "music_length_ms": 60000,
            "force_instrumental": True,
            "model_id": "music_v1",
        },
    ),
    "waves": (
        "sound-generation",
        {
            "text": (
                "Gentle small Mediterranean waves lapping on a sandy shore a little way off: "
                "a soft rhythmic wash and retreat with faint foam fizz, calm and soothing. "
                "No wind roar, gulls, voices or music. Seamless evolving thirty-second "
                "background loop, consistent perspective and loudness, no introduction or "
                "ending."
            ),
            "duration_seconds": LOOP_SECONDS,
            "loop": True,
            "prompt_influence": 0.5,
            "model_id": "eleven_text_to_sound_v2",
        },
    ),
    "clink": (
        "sound-generation",
        {
            "text": (
                "Two cocktail glasses with ice clink together softly in a toast a few metres "
                "away on a terrace: one delicate bright glass tink and a little ice rattle. "
                "Single short sound, no voices, music or ambience."
            ),
            "duration_seconds": 2.0,
            "loop": False,
            "prompt_influence": 0.5,
            "model_id": "eleven_text_to_sound_v2",
        },
    ),
}
DESCRIPTION = (
    "Summer terrace by the sea: a soft original bossa-tinged acoustic tune, small waves "
    "lapping on a shore and, now and then, two cocktail glasses clinking in the "
    "background. Seamless thirty-second loop composed offline from three generated layers."
)


def generate(name: str, key: str, work: Path) -> tuple[Path, dict[str, Any]]:
    """One paid generation, or the receipt of the one already made for the same request."""
    endpoint, body = LAYERS[name]
    source, receipt = work / (name + "-source.mp3"), work / (name + "-receipt.json")
    if source.exists() and receipt.exists():
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        if (
            saved["request"] == body
            and saved["source_sha256"] == sha256(source.read_bytes()).hexdigest()
        ):
            return source, saved
        raise SystemExit("Existing receipt differs; inspect before another paid request: " + name)
    request = Request(
        API + endpoint + "?output_format=mp3_44100_128",
        data=json.dumps(body).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=240) as response:
            content = response.read(20 * 1024 * 1024 + 1)
            if len(content) > 20 * 1024 * 1024 or not response.headers.get(
                "Content-Type", ""
            ).startswith("audio/"):
                raise SystemExit("Unexpected bounded audio response: " + name)
            charged = response.headers.get("character-cost")
            saved = {
                "request": body,
                "endpoint": endpoint,
                "status": response.status,
                "billed_credits": int(charged) if charged and charged.isdigit() else None,
                "source_sha256": sha256(content).hexdigest(),
            }
    except HTTPError as error:
        raise SystemExit(
            "ElevenLabs HTTP " + str(error.code) + " for " + name + "; no automatic paid retry"
        ) from None
    # A lost connection and a read that never ends are both OSErrors.
    except OSError:
        raise SystemExit(
            "ElevenLabs gave no answer for " + name + "; check the account before any retry"
        ) from None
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


def loudness(path: Path) -> float:
    """Integrated loudness of a file, in LUFS."""
    report = ffmpeg("-i", str(path), "-af", "ebur128=framelog=quiet", "-f", "null", "-")
    found = re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", report)
    if not found:
        raise SystemExit("No loudness measured for " + path.name)
    return float(found[-1])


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


def mix(sources: dict[str, Path], work: Path) -> Path:
    """Fold the tune into a seamless loop, lay the waves under it, the glasses at their marks."""
    if duration(sources["music"]) < MUSIC_FROM + LOOP_SECONDS + FOLD_SECONDS:
        raise SystemExit("The tune is shorter than the loop it is folded into")
    gains = {name: LEVELS[name] - loudness(path) for name, path in sources.items()}
    mono = f"aformat=sample_fmts=fltp:sample_rates={RATE}:channel_layouts=mono"
    end = MUSIC_FROM + LOOP_SECONDS
    graph = [
        f"[0:a]{mono},volume={gains['music']:.2f}dB,asplit=2[m1][m2]",
        f"[m1]atrim=start={MUSIC_FROM}:end={end},asetpts=PTS-STARTPTS,"
        f"afade=t=in:st=0:d={FOLD_SECONDS}:curve=qsin[body]",
        f"[m2]atrim=start={end}:end={end + FOLD_SECONDS},asetpts=PTS-STARTPTS,"
        f"afade=t=out:st=0:d={FOLD_SECONDS}:curve=qsin[tail]",
        "[body][tail]amix=inputs=2:duration=first:normalize=0[music]",
        f"[1:a]{mono},volume={gains['waves']:.2f}dB,atrim=0:{LOOP_SECONDS},"
        "asetpts=PTS-STARTPTS[waves]",
        f"[2:a]{mono},volume={gains['clink']:.2f}dB,asplit={len(CLINKS)}"
        + "".join(f"[c{index}]" for index in range(len(CLINKS))),
    ]
    for index, (at, offset) in enumerate(CLINKS):
        graph.append(f"[c{index}]adelay={round(at * 1000)}:all=1,volume={offset}dB[k{index}]")
    graph.append(
        "[music][waves]"
        + "".join(f"[k{index}]" for index in range(len(CLINKS)))
        + f"amix=inputs={2 + len(CLINKS)}:duration=first:normalize=0,"
        f"atrim=0:{LOOP_SECONDS}[mix]"
    )
    mixed = work / "terrace-mix.wav"
    ffmpeg(
        "-i",
        str(sources["music"]),
        "-i",
        str(sources["waves"]),
        "-i",
        str(sources["clink"]),
        "-filter_complex",
        ";".join(graph),
        "-map",
        "[mix]",
        "-c:a",
        "pcm_s16le",
        str(mixed),
    )
    return mixed


def master(mixed: Path, destination: Path) -> None:
    """Two-pass -22 LUFS / -6 dBTP, like every ambience of the manifest, and no fade: it loops."""
    first = ffmpeg(
        "-i",
        str(mixed),
        "-af",
        "loudnorm=I=-22:TP=-6:LRA=7:print_format=json",
        "-f",
        "null",
        "-",
    )
    stats, _ = json.JSONDecoder().raw_decode(first[first.rfind("{") :])
    ffmpeg(
        "-i",
        str(mixed),
        "-af",
        "loudnorm=I=-22:TP=-6:LRA=7:linear=true:measured_I="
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


def composition_digest(path: Path) -> str:
    """SHA-256 of this script as a fresh clone checks it out (LF)."""
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def merge_manifest(manifest: dict[str, Any], asset: dict[str, Any]) -> dict[str, Any]:
    """Install the terrace and keep the cicadas it replaces as a superseded entry."""
    revision = manifest["asset_revision"] + 1
    replaced = [
        {**entry, "replaced_in_revision": revision}
        for entry in manifest["assets"]
        if entry["id"] in (REPLACED_ID, ASSET_ID)
    ]
    return {
        **manifest,
        "asset_revision": revision,
        "superseded_assets": [*manifest.get("superseded_assets", []), *replaced],
        "assets": [
            entry for entry in manifest["assets"] if entry["id"] not in (REPLACED_ID, ASSET_ID)
        ]
        + [asset],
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
    sources: dict[str, Path] = {}
    receipts: dict[str, dict[str, Any]] = {}
    for name in LAYERS:
        sources[name], receipts[name] = generate(name, key, args.work)
        print(name + ": generated; credits=" + str(receipts[name]["billed_credits"]), flush=True)
    key = ""
    destination = args.work / (ASSET_ID + ".mp3")
    master(mix(sources, args.work), destination)
    asset = {
        "id": ASSET_ID,
        "file": destination.name,
        "text": DESCRIPTION,
        "duration_seconds": duration(destination),
        "loop": True,
        "provider": "elevenlabs",
        "model": "music_v1 + eleven_text_to_sound_v2",
        "state": "composed",
        "billed_credits": sum(receipt["billed_credits"] or 0 for receipt in receipts.values()),
        "bytes": destination.stat().st_size,
        "sha256": sha256(destination.read_bytes()).hexdigest(),
        "layers": [
            {
                "id": name,
                "endpoint": receipts[name]["endpoint"],
                "request": receipts[name]["request"],
                "status": receipts[name]["status"],
                "billed_credits": receipts[name]["billed_credits"],
                "source_sha256": receipts[name]["source_sha256"],
            }
            for name in LAYERS
        ],
        "composition_source": "scripts/world-terrace-audio.py",
        "composition_source_sha256": composition_digest(Path(__file__)),
        "encoding": "MP3 mono 32000 Hz 64 kbit/s",
        "normalization": "Layers at their own loudness, then two-pass -22 LUFS / -6 dBTP",
    }
    manifest_path = TARGET / "provenance.json"
    manifest = merge_manifest(json.loads(manifest_path.read_text(encoding="utf-8")), asset)
    shutil.copyfile(destination, TARGET / destination.name)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    retired = TARGET / (REPLACED_ID + ".mp3")
    if retired.exists():
        retired.unlink()
    print("Terrace installed, cicadas retired; credential discarded", flush=True)


if __name__ == "__main__":
    main()

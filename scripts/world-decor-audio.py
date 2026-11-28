"""Generate the World decor cues once, then normalize offline; key arrives on stdin.

Only the cues the manifest does not hold yet are generated: an installed cue is never
paid for twice, unless it is named with ``--replace``. Never stores or logs credentials.
Successful generation receipts are reused to avoid charging twice after a later
encoding failure. Runtime playback uses only local assets.

The provenance records this script's digest as a fresh clone checks it out (LF, the
repository's eol for it), so anyone can reproduce it; the manifest's revision moves on
from its own value, and only when a public file's bytes changed.
"""

from __future__ import annotations
import argparse
import getpass
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

RATE = 32000
ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "apps/web/public/world/audio/v1"
MODEL = "eleven_text_to_sound_v2"
# The one sentence of the manifest-wide licence note this script vouches for. The note
# covers every asset family of the manifest, so it is never rewritten here: the
# sentence is appended only when the note lacks it.
RECEIPTS_NOTE = "Per-asset receipts record actual one-time provider charges."
CUES = {
    "leaves": (
        1.2,
        "One close gentle hand brushing a leafy indoor plant: a rich natural dry leaf rustle and soft foliage swish, quick clear attack followed by a short organic settling tail. Intimate cozy game perspective, not a wind ambience. Isolated single sound effect, no speech, music or other events.",
    ),
    "billiards": (
        1.0,
        "Three clean realistic billiard balls collide: a crisp rounded ivory clack followed by two softer separated pool-ball ticks and a tiny felt-table roll. Close indoor perspective, precise short physical impacts, no metallic ringing, voices, music or room ambience.",
    ),
    "splash": (
        1.1,
        "One small coin drops into a fountain pool: a clear soft plip impact immediately at the start, followed by a tiny natural water splash, delicate droplets and short rippling-water decay. Close gentle physical sound, not a large splash or continuous running water, no voices or music.",
    ),
    "machine-start": (
        2.2,
        "One compact workshop machine starts: a quiet mechanical relay click, a smooth electric motor winding up with subtle gears and rollers engaging, then a short soft whir tapering cleanly away. Detailed satisfying friendly machinery, controlled volume, no alarm, harsh drill, speech or music.",
    ),
    "machine-gantry": (
        2.2,
        "One compact workshop gantry starts and performs a short cycle: two substantial rounded pneumatic piston chuffs, a smooth sliding carriage servo moving sideways, then a soft mechanical stop. Clearly rhythmic air pressure and metal carriage rather than a continuous electric motor. Satisfying detailed close physical machinery at restrained volume. No harsh drill, alarm, speech, music or ambience.",
    ),
    "machine-printer": (
        2.2,
        "One small paper-processing machine starts: a delicate relay click, quick rubber rollers grip a sheet, a distinct fluttering paper feed with little stepper-motor chirrs and a final clean soft paper shuffle. Precise cozy workshop perspective, recognizably paper and rollers, no pneumatic chuff, continuous heavy motor, alarm, voices or music.",
    ),
    "cat-meow": (
        1.0,
        "One natural friendly domestic cat meow, clear recognizable mid-pitched meow with a soft breathy ending. A single short vocalization, close and relaxed, no purr bed, distress, human voice, other animal, background ambience or music.",
    ),
    "workout-effort": (
        0.65,
        "One very short intense deep human exertion grunt from an adult bodybuilder pushing a heavy bar upward: a powerful chesty hnnngh with a sharp effort onset and short breath release. Athletic effort, not pain or a scream. Single isolated nonverbal grunt, no words, counting, panting loop, music or background sound.",
    ),
    # The garden's and the theatre's own turns (g34).
    "flamingo-spin": (
        1.6,
        "A plastic lawn flamingo spun round on its thin metal garden stake: a few quick light squeaky metal creaks and a hollow plastic wobble, ending in a small springy wobbling boing. Playful cartoon garden prop, close and gentle, no voices, music or ambience.",
    ),
    "saucer": (
        3.0,
        "A small cartoon flying saucer arrives and hovers: a soft warbling retro sci-fi theremin-like tone gliding down, a gentle pulsing electronic hum and a light shimmering tractor-beam sparkle. Whimsical and friendly, restrained volume, no explosion, alarm, voices or music.",
    ),
    "raspberry": (
        1.2,
        "One cheeky cartoon raspberry: a small animal blowing a wet playful lip trill, a short phhbbbt with a comic flutter, then silence. Close, funny, not crude, no words, laughter, music or background.",
    ),
    "bees": (
        3.0,
        "A small cloud of angry honeybees takes off from a hive and buzzes around someone's head: agitated overlapping close buzzing that swells, circles left and right, then fades away as the bees fly off. Comic but natural, no human voice, music or other sound.",
    ),
    "crow": (
        2.0,
        "Two hoarse cheeky crow caws about one second apart, from a single crow perched close by in a quiet garden, with a faint wing ruffle after the second caw. No other birds, ambience, voices or music.",
    ),
    "jack-in-the-box": (
        1.4,
        "A jack-in-the-box pops open: one quick latch click, then a big bouncy comic coiled-spring boing with a wobbly vibrating tail that settles. Cartoon toy, close and crisp, no music box melody, voices, laughter or ambience.",
    ),
    "gnome-tumble": (
        1.0,
        "A small ceramic garden gnome tips over onto soft grass: a light hollow ceramic knock, a soft muffled thud on the lawn and a tiny rocking wobble. Close gentle physical sound, nothing breaks, no voices, music or ambience.",
    ),
    "spotlight": (
        1.6,
        "An old theatre spotlight is switched on: a solid heavy mechanical switch clunk followed by a soft rising electric hum and a faint warm buzz that fades. Close stage equipment, restrained volume, no applause, voices or music.",
    ),
    "carrot-crunch": (
        1.4,
        "A small animal bites a fresh carrot and chews: two crisp juicy carrot crunches followed by quick busy nibbling. Close, comic and clean, no voices, music or ambience.",
    ),
    "poke": (
        0.6,
        "A light playful poke: one soft muted wooden tok with a tiny springy wobble after it, like tapping a garden ornament with a finger. Very short, gentle and cartoonish, no voices, music or ambience.",
    ),
    "pinwheel": (
        1.6,
        "A paper garden pinwheel flicked hard: a quick fluttering paper whirr that spins fast and gradually slows down with soft rhythmic flaps. Close, light and airy, no wind ambience, voices or music.",
    ),
    "twinkle": (
        1.8,
        "A string of party fairy lights switches into a playful chase: a short bright twinkling chime arpeggio running up and back down, light and sparkly, ending on a soft shimmer. Original, no recognizable tune, no voices, drums or heavy music.",
    ),
}


def generate(kind: str, key: str, work: Path) -> tuple[Path, dict]:
    seconds, prompt = CUES[kind]
    body = {
        "text": prompt,
        "duration_seconds": seconds,
        "loop": False,
        "prompt_influence": 0.5,
        "model_id": MODEL,
    }
    source, receipt = work / (kind + "-source.mp3"), work / (kind + "-receipt.json")
    if source.exists() and receipt.exists():
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        if (
            saved["request"] == body
            and saved["source_sha256"] == sha256(source.read_bytes()).hexdigest()
        ):
            return source, saved
        raise SystemExit(
            "Existing receipt differs; inspect before another paid request: " + kind
        )
    request = Request(
        "https://api.elevenlabs.io/v1/sound-generation?output_format=mp3_44100_128",
        data=json.dumps(body).encode(),
        headers={
            "xi-api-key": key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=90) as response:
            content = response.read(10 * 1024 * 1024 + 1)
            if len(content) > 10 * 1024 * 1024 or not response.headers.get(
                "Content-Type", ""
            ).startswith("audio/"):
                raise SystemExit("Unexpected bounded audio response: " + kind)
            charged = response.headers.get("character-cost")
            saved = {
                "request": body,
                "status": response.status,
                "billed_credits": (
                    int(charged) if charged and charged.isdigit() else None
                ),
                "source_sha256": sha256(content).hexdigest(),
            }
    except HTTPError as error:
        raise SystemExit(
            "ElevenLabs HTTP "
            + str(error.code)
            + " for "
            + kind
            + "; no automatic paid retry"
        ) from None
    # A lost connection and a read that never ends (2026-11-18) are both OSErrors: a
    # request may have been billed without an answer, so the account is checked first.
    except OSError:
        raise SystemExit(
            "ElevenLabs gave no answer for "
            + kind
            + "; check the account's usage before any retry"
        ) from None
    source.write_bytes(content)
    receipt.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    return source, saved


def encode(source: Path, destination: Path) -> None:
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(source), "-vn"]
    first = subprocess.run(
        command
        + ["-af", "loudnorm=I=-24:TP=-7:LRA=7:print_format=json", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    stats, _ = json.JSONDecoder().raw_decode(first.stderr[first.stderr.rfind("{") :])
    filter_ = (
        "loudnorm=I=-24:TP=-7:LRA=7:linear=true:measured_I="
        + stats["input_i"]
        + ":measured_TP="
        + stats["input_tp"]
        + ":measured_LRA="
        + stats["input_lra"]
        + ":measured_thresh="
        + stats["input_thresh"]
        + ":offset="
        + stats["target_offset"]
    )
    subprocess.run(
        command
        + [
            "-af",
            filter_
            + ",afade=t=in:d=0.008,afade=t=out:st="
            + str(max(0, duration(source) - 0.04))
            + ":d=0.04",
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            str(destination),
        ],
        capture_output=True,
        check=True,
    )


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


def composition_digest(path: Path) -> str:
    """SHA-256 of a source as a fresh clone checks it out (LF, its eol attribute).

    A Windows working copy may carry CRLF: hashing those bytes recorded a digest
    nobody could reproduce from the repository.
    """
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def merge_manifest(manifest: dict, assets: list[dict]) -> dict:
    """Install the generated cues in the manifest and keep everything else as it is.

    The revision moves on from the manifest's own value, and only when a public
    file's bytes changed: it is the cache key of every sound URL, so a change of
    metadata alone must not make clients fetch identical audio again. A cue whose
    provider source changed keeps its former entry, under the revision that
    replaced it. The licence note covers every asset family of the manifest: it is
    never rewritten, only completed with this script's sentence when it lacks it.
    """
    generated = {asset["id"] for asset in assets}
    prior = [asset for asset in manifest["assets"] if asset["id"] in generated]
    revision = manifest["asset_revision"]
    if {asset["id"]: asset["sha256"] for asset in prior} != {
        asset["id"]: asset["sha256"] for asset in assets
    }:
        revision += 1
    replaced = []
    for asset in prior:
        replacement = next(
            (value for value in assets if value["id"] == asset["id"]), None
        )
        if replacement and replacement["source_sha256"] != asset["source_sha256"]:
            replaced.append({**asset, "replaced_in_revision": revision})
    merged = {**manifest}
    if replaced:
        merged["superseded_assets"] = [
            *manifest.get("superseded_assets", []),
            *replaced,
        ]
    merged["assets"] = [
        asset for asset in manifest["assets"] if asset["id"] not in generated
    ] + assets
    merged["asset_revision"] = revision
    note = manifest.get("license_note", "")
    if RECEIPTS_NOTE not in note:
        merged["license_note"] = f"{note} {RECEIPTS_NOTE}".strip()
    return merged


def wanted(manifest: dict, replace: list[str]) -> list[str]:
    """The cues to pay for: those the manifest lacks, and those named to be replaced."""
    unknown = [kind for kind in replace if kind not in CUES]
    if unknown:
        raise SystemExit("Unknown cue: " + ", ".join(unknown))
    installed = {asset["id"] for asset in manifest["assets"]}
    return [kind for kind in CUES if kind not in installed or kind in replace]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument(
        "--replace",
        default="",
        help="Comma-separated installed cues to generate again (paid).",
    )
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    manifest_path = TARGET / "provenance.json"
    kinds = wanted(
        json.loads(manifest_path.read_text(encoding="utf-8")),
        [kind for kind in args.replace.split(",") if kind],
    )
    if not kinds:
        print("Every cue is installed; nothing to generate", flush=True)
        return
    print("Cues to generate: " + ", ".join(kinds), flush=True)
    print("Ready for one-time credential on stdin", flush=True)
    key = (
        getpass.getpass("One-time credential (not echoed): ")
        if sys.stdin.isatty()
        else sys.stdin.readline().strip()
    )
    if not key.startswith("sk_") or len(key) > 256:
        raise SystemExit("Missing one-time credential")
    composition = composition_digest(Path(__file__))
    assets = []
    for kind in kinds:
        source, receipt = generate(kind, key, args.work)
        destination = args.work / (kind + ".mp3")
        encode(source, destination)
        assets.append(
            {
                "id": kind,
                "file": destination.name,
                "text": CUES[kind][1],
                "duration_seconds": duration(destination),
                "loop": False,
                "provider": "elevenlabs",
                "model": MODEL,
                "state": "generated",
                "status": receipt["status"],
                "billed_credits": receipt["billed_credits"],
                "bytes": destination.stat().st_size,
                "sha256": sha256(destination.read_bytes()).hexdigest(),
                "source_sha256": receipt["source_sha256"],
                "composition_source": "scripts/world-decor-audio.py",
                "composition_source_sha256": composition,
                "encoding": "MP3 mono 32000 Hz 64 kbit/s",
                "normalization": "Two-pass -24 LUFS / -7 dBTP target; short fades",
            }
        )
        print(
            kind
            + ": generated and normalized; credits="
            + str(receipt["billed_credits"]),
            flush=True,
        )
    key = ""
    manifest = merge_manifest(
        json.loads(manifest_path.read_text(encoding="utf-8")), assets
    )
    for asset in assets:
        shutil.copyfile(args.work / asset["file"], TARGET / asset["file"])
    # The manifest's eol is LF; Windows text mode would write CRLF.
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(str(len(assets)) + " cues installed; credential discarded", flush=True)


if __name__ == "__main__":
    main()

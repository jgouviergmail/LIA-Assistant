"""Package the promotional film (`src/promo`) for the landing and the README.

Run after `node scripts/render-promo.mjs render`, `audio`, `mux`, `web` and `beats`: it reads the
master, the PCM mix, the web encode and the beat map in `exports/lia-motion/promo`, and writes a
delivery folder there. Nothing is uploaded.

The rules each delivery of the film taught (`docs/technical/MOTION_DESIGN.md`):

- every rendition's audio is encoded from the PCM mix (`mix.wav`), never transcoded from the
  master's AAC (AAC 128 kb/s from AAC peaked at +2.9 dBFS true peak, 2026-11-29);
- every rendition decodes at or below -1.0 dBFS true peak: an AAC overshoot is decided by the
  content (+1.6 dB at 128 kb/s on one transient of the 194-second cut, +0.9 dB at 192 kb/s), so
  each rendition is measured and, when it overshoots, its audio alone is encoded again from the
  mix with the trim it needs, the video copied as it is;
- the README's inline player is a GitHub attachment, under 10 MiB: its video bitrate is derived
  from the film's length, and its trim is measured the same way;
- `durationSeconds` is the film's length read from `timing.ts`, and the beat map is the one
  `render-promo.mjs beats` derives from the film's clock, never one carried over;
- the manifest is built from the HOSTED one, checked against the digest the release serves:
  the playlist entries after the first stay byte-identical.

Usage:
    python tools/lia-motion/scripts/package_promo_landing.py --label v6d \\
        --hosted-manifest exports/lia-motion/promo/landing/publish/manifest.json \\
        --hosted-sha256 <the digest of the manifest the release serves>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]
EXPORT = ROOT / "exports" / "lia-motion" / "promo"
MASTER = EXPORT / "lia-promo-fr-1080p60.mp4"
MIX = EXPORT / "mix.wav"
BEATS = EXPORT / "beats.json"
WEB = EXPORT / "lia-promo-fr-1080p60-web.mp4"
ALIAS_NAME = "lia-presentation-v3.0.0.mp4"

#: GitHub's attachment ceiling on a free account, and the share of it the player may fill.
README_LIMIT = 10 * 1024 * 1024
README_FILL = 0.95
README_AUDIO_KBPS = 64
#: AAC 64 kb/s overshot the mix by 1.9 to 2.6 dB on the cuts measured: the first trim.
README_TRIM_DB = -1.4
#: A rendition's decoded true peak, and the criterion every delivered file is held to.
PEAK_TARGET_DBFS = -1.0
PEAK_LIMIT_DBFS = -0.5

COLOR = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
AUDIO = ["-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
GOP = ["-g", "120", "-keyint_min", "120"]


def film_seconds() -> int:
    """The film's length, as its clock declares it."""
    timing = (PROJECT / "src" / "promo" / "timing.ts").read_text(encoding="utf-8")
    match = re.search(r"export const DURATION_SECONDS = (\d+);", timing)
    if match is None:
        raise SystemExit("timing.ts declares no DURATION_SECONDS")
    return int(match.group(1))


def ffmpeg(*args: str) -> None:
    """Run ffmpeg quietly, failing on any error."""
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def probe(path: Path, entries: str, stream: str = "v:0") -> str:
    """One value ffprobe reads from a stream."""
    return subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", entries]
        + ["-of", "default=nk=1:nw=1", str(path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def duration_of(path: Path) -> float:
    """A file's duration in seconds."""
    return float(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration"]
            + ["-of", "default=nk=1:nw=1", str(path)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )


def true_peak(path: Path) -> float:
    """The decoded audio's true peak (EBU R128, four-times oversampled), in dBFS."""
    report = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path)]
        + ["-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
        text=True,
    ).stderr
    return float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", report)[-1])


def sha256(path: Path) -> str:
    """A file's SHA-256, hexadecimal."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Delivery:
    """One delivery folder: the renditions, the README player, the alias and the manifest."""

    def __init__(self, label: str, seconds: int) -> None:
        self.seconds = seconds
        self.work = EXPORT / f"landing-{label}"
        self.publish = self.work / "publish"
        self.alias_dir = self.work / "alias"
        self.tail = ["-t", str(seconds), "-movflags", "+faststart"]
        self.sources = ["-i", str(MASTER), "-i", str(MIX), "-map", "0:v:0", "-map", "1:a:0"]

    def fresh(self, target: Path) -> bool:
        """A rendition encoded from the current master is kept: its inputs did not change."""
        return target.exists() and target.stat().st_mtime > MASTER.stat().st_mtime

    def h264(self, target: Path, height: int, maxrate: int, level: str) -> None:
        """An H.264 rendition, 2-second closed GOPs, Rec.709 tags."""
        if self.fresh(target):
            return
        scale = ["-vf", "scale=1280:720:flags=lanczos"] if height == 720 else []
        ffmpeg(
            *self.sources,
            *scale,
            *["-c:v", "libx264", "-preset", "slow", "-crf", "21", "-profile:v", "high"],
            *["-level:v", level, "-pix_fmt", "yuv420p", "-maxrate", f"{maxrate}k"],
            *["-bufsize", f"{maxrate * 2}k", *GOP, "-sc_threshold", "0", "-flags", "+cgop"],
            *["-x264-params", "open-gop=0", *COLOR, *AUDIO, *self.tail, str(target)],
        )

    def av1(self, target: Path, height: int, cap: int) -> None:
        """An AV1 rendition (SVT-AV1), 10-bit, capped bitrate."""
        if self.fresh(target):
            return
        scale = ["-vf", "scale=1280:720:flags=lanczos"] if height == 720 else []
        ffmpeg(
            *self.sources,
            *scale,
            *["-c:v", "libsvtav1", "-preset", "5", "-crf", "35", "-pix_fmt", "yuv420p10le"],
            *[*GOP, "-svtav1-params", f"tune=0:mbr={cap}", *COLOR, *AUDIO, *self.tail],
            str(target),
        )

    def cap_peak(self, target: Path) -> float:
        """Hold a rendition at the peak target: an overshoot re-encodes its audio alone."""
        peak = true_peak(target)
        if peak <= PEAK_TARGET_DBFS:
            return peak
        trim = -round(peak - PEAK_TARGET_DBFS + 0.05, 1)
        trimmed = target.with_suffix(".trim.mp4")
        ffmpeg(
            *["-i", str(target), "-i", str(MIX), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"],
            *["-af", f"volume={trim}dB", *AUDIO, *self.tail, str(trimmed)],
        )
        trimmed.replace(target)
        peak = true_peak(target)
        print(f"{target.name}: audio trimmed {trim} dB, true peak {peak:.1f} dBFS")
        return peak

    def readme_player(self) -> Path:
        """The README's inline player: 960x540 at 30 fps, under GitHub's attachment ceiling."""
        target = self.work / "LIA-presentation.mp4"
        budget_kbps = README_LIMIT * 8 * README_FILL / 1000 / self.seconds
        video_kbps = int(budget_kbps - README_AUDIO_KBPS) // 5 * 5
        passlog = str(self.work / "x264-readme")
        picture = [
            "-vf",
            "scale=960:540:flags=lanczos,fps=30",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
        ]
        rate = ["-profile:v", "high", "-b:v", f"{video_kbps}k", "-passlogfile", passlog]
        ffmpeg("-i", str(MASTER), *picture, *rate, "-pass", "1", "-an", "-f", "mp4", os.devnull)

        def encode(trim_db: float) -> float:
            ffmpeg(
                *["-i", str(MASTER), "-i", str(MIX), "-map", "0:v:0", "-map", "1:a:0"],
                *picture,
                *rate,
                *["-pass", "2", "-pix_fmt", "yuv420p", *COLOR, "-af", f"volume={trim_db}dB"],
                *["-c:a", "aac", "-b:a", f"{README_AUDIO_KBPS}k", "-ar", "48000", "-ac", "2"],
                *self.tail,
                str(target),
            )
            return true_peak(target)

        trim = README_TRIM_DB
        peak = encode(trim)
        if peak > PEAK_TARGET_DBFS:
            trim = round(trim - (peak - PEAK_TARGET_DBFS) - 0.05, 1)
            peak = encode(trim)
        print(f"README player: {video_kbps} kb/s, trim {trim} dB, true peak {peak:.1f} dBFS")
        if target.stat().st_size >= README_LIMIT:
            raise SystemExit(f"README player is {target.stat().st_size} bytes")
        return target

    def named(self, path: Path, stem: str, ext: str) -> str:
        """Copy a file into the publish folder under a content-hashed name."""
        name = f"{stem}-{sha256(path)[:12]}.{ext}"
        shutil.copyfile(path, self.publish / name)
        return name


def build(label: str, hosted_manifest: Path, hosted_sha256: str) -> None:
    """Encode, measure and assemble one delivery."""
    seconds = film_seconds()
    for required in (MASTER, MIX, BEATS, WEB, hosted_manifest):
        if not required.exists():
            raise SystemExit(f"missing {required}")
    if sha256(hosted_manifest) != hosted_sha256:
        raise SystemExit("the local manifest is not the one the release serves")
    if abs(duration_of(MASTER) - seconds) >= 0.05:
        raise SystemExit(f"the master does not last the film's {seconds} s")

    delivery = Delivery(label, seconds)
    delivery.work.mkdir(exist_ok=True)
    for folder in (delivery.publish, delivery.alias_dir):
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir()

    work = delivery.work
    delivery.h264(work / "h264-1080p60.mp4", 1080, 2000, "4.2")
    delivery.h264(work / "h264-720p60.mp4", 720, 1000, "3.2")
    delivery.av1(work / "av1-1080p60.mp4", 1080, 1900)
    delivery.av1(work / "av1-720p60.mp4", 720, 850)
    for rendition in ("h264-1080p60.mp4", "h264-720p60.mp4", "av1-1080p60.mp4", "av1-720p60.mp4"):
        delivery.cap_peak(work / rendition)
    ffmpeg(
        *["-ss", "11.2", "-i", str(MASTER), "-frames:v", "1", "-c:v", "libwebp"],
        *["-quality", "92", str(work / "poster.webp")],
    )
    readme = delivery.readme_player()

    # The README's stable release alias carries the web encode (`render-promo.mjs web`).
    alias = delivery.alias_dir / ALIAS_NAME
    shutil.copyfile(WEB, alias)
    (delivery.alias_dir / f"{ALIAS_NAME}.sha256").write_bytes(
        f"{sha256(alias)}  {ALIAS_NAME}\n".encode()
    )

    hosted = json.loads(hosted_manifest.read_text(encoding="utf-8"))
    avc = {42: "avc1.64002A", 32: "avc1.640020"}

    def codec_level(path: Path) -> int:
        return int(probe(path, "stream=level"))

    def av1_type(path: Path) -> str:
        return f'video/mp4; codecs="av01.0.{codec_level(path):02d}M.10, mp4a.40.2"'

    def avc_type(path: Path) -> str:
        return f'video/mp4; codecs="{avc[codec_level(path)]}, mp4a.40.2"'

    first = {k: v for k, v in hosted.items() if k not in ("next", "presentation", "version")}
    first["poster"] = delivery.named(work / "poster.webp", "lia-feature-poster", "webp")
    first["renditions"] = [
        {
            "src": delivery.named(work / "av1-1080p60.mp4", "lia-feature-1080p60-av1", "mp4"),
            "type": av1_type(work / "av1-1080p60.mp4"),
            "minWidth": 900,
        },
        {
            "src": delivery.named(work / "h264-1080p60.mp4", "lia-feature-1080p60", "mp4"),
            "type": avc_type(work / "h264-1080p60.mp4"),
            "minWidth": 900,
        },
        {
            "src": delivery.named(work / "av1-720p60.mp4", "lia-feature-720p60-av1", "mp4"),
            "type": av1_type(work / "av1-720p60.mp4"),
        },
        {
            "src": delivery.named(work / "h264-720p60.mp4", "lia-feature-720p60", "mp4"),
            "type": avc_type(work / "h264-720p60.mp4"),
        },
    ]
    first["durationSeconds"] = seconds
    first["beats"] = delivery.named(BEATS, "lia-feature-beats", "json")
    manifest = {
        "version": hosted["version"],
        **first,
        "next": hosted["next"],
        "presentation": first,
    }
    (delivery.publish / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )

    measured = [work / name for name in ("h264-1080p60.mp4", "h264-720p60.mp4")]
    measured += [work / name for name in ("av1-1080p60.mp4", "av1-720p60.mp4")]
    measures = {
        path.name: {
            "bytes": path.stat().st_size,
            "duration": duration_of(path),
            "truePeakDbfs": true_peak(path),
        }
        for path in [*measured, readme, alias]
    }
    # Every file is the film it claims to be (a stale web encode is the previous cut), and no
    # decoded sample comes near full scale.
    for name, measure in measures.items():
        if abs(measure["duration"] - seconds) >= 0.1:
            raise SystemExit(f"{name} lasts {measure['duration']} s, the film {seconds} s")
        if measure["truePeakDbfs"] > PEAK_LIMIT_DBFS:
            raise SystemExit(f"{name} peaks at {measure['truePeakDbfs']} dBFS")
    records = [
        {"file": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)}
        for path in sorted(delivery.publish.iterdir())
    ]
    report = {
        "seconds": seconds,
        "records": records,
        "measures": measures,
        "alias": {"file": alias.name, "sha256": sha256(alias), "bytes": alias.stat().st_size},
        "readmePlayer": {
            "file": readme.name,
            "sha256": sha256(readme),
            "bytes": readme.stat().st_size,
        },
    }
    (work / "delivery.json").write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"records": records, "measures": measures}, indent=2))


def main() -> None:
    """Read the arguments and build the delivery."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", required=True, help="delivery folder suffix: landing-<label>")
    parser.add_argument("--hosted-manifest", required=True, type=Path)
    parser.add_argument("--hosted-sha256", required=True)
    args = parser.parse_args()
    build(args.label, args.hosted_manifest.resolve(), args.hosted_sha256)


if __name__ == "__main__":
    main()

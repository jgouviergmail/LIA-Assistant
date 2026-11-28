"""Compose the language quarter's cues offline, master them, install them in the manifest.

The shop bell a keeper's door rings when the keeper greets the person: an original procedural
composition. The pieces the square's street musician plays to whoever listens, one after
another, in the language the quarter speaks (`apps/web/src/features/world/audio/street-tunes.ts`):
a whole song everybody knows where that language is spoken, every one of them in the public domain
(traditional, or by a composer dead for more than seventy years), in an original arrangement for a
nylon-string guitar rendered by plucked-string synthesis, no provider involved.
Rendering is deterministic (seeded), so the same script writes the same WAV; the manifest's
revision moves on only when a public file's bytes changed, since it is the cache key of every
sound URL.

Usage: python scripts/world-quarter-audio.py  (needs ffmpeg and ffprobe on the PATH)
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import wave
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from math import exp, log2, pi, sin, tanh
from pathlib import Path
from random import Random

RATE = 32_000
TAU = 2 * pi
ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "apps/web/public/world/audio/v1"
# The sentence of the manifest-wide licence note this script vouches for, and the one it replaces.
NOTE = (
    "The quarter's shop bell is an original procedural composition; its street musician plays "
    "public-domain melodies (traditional, or by composers dead for more than seventy years) in "
    "original procedural arrangements."
)
FORMER_NOTE = "The quarter's shop bell and street guitar are original procedural compositions."
# The manifest-wide claim, true of every other sound, which the musician's tunes now qualify.
CLAIM = "No licensed song or existing melody was used."
QUALIFIED_CLAIM = (
    "No licensed song was used, and no existing melody but the street musician's public-domain "
    "tunes."
)
# Cues this script once composed and no longer does: never shipped, dropped with their file.
RETIRED = ("guitar",)
# A tune is a whole piece: a song through, the length of an ambience at most (the e2e holds it).
TUNE_SECONDS_MAX = 36

# A small brass bell on its spring: partial (ratio of the strike tone, level, decay per second).
# Every partial stays below the Nyquist frequency of 16 kHz, so that none folds back.
BELL_TONE = 1850.0
BELL_PARTIALS = (
    (1.0, 1.0, 3.4),
    (1.004, 0.55, 3.0),
    (2.76, 0.42, 6.0),
    (5.4, 0.2, 10.0),
)
assert max(BELL_TONE * ratio for ratio, _, _ in BELL_PARTIALS) < RATE / 2
# One strike as the door opens, then the spring's two lighter jingles.
BELL_STRIKES = ((0.0, 1.0), (0.12, 0.6), (0.27, 0.35))
BELL_SECONDS = 1.7


def frequency(midi: int) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def bell() -> array:
    """The bell: inharmonic partials struck three times, a tick of the clapper on each."""
    length = round(BELL_SECONDS * RATE)
    out = array("d", bytes(8 * length))
    noise = Random(7)
    for start, level in BELL_STRIKES:
        begin = round(start * RATE)
        for i in range(begin, length):
            t = (i - begin) / RATE
            ring = sum(
                amp * exp(-decay * t) * sin(TAU * BELL_TONE * ratio * t)
                for ratio, amp, decay in BELL_PARTIALS
            )
            out[i] += level * min(1.0, t / 0.002) * ring
        tick = round(0.004 * RATE)
        for i in range(begin, min(length, begin + tick)):
            out[i] += level * 0.3 * noise.uniform(-1, 1) * (1 - (i - begin) / tick)
    return out


# --- The guitar. --------------------------------------------------------------------------------

# Per period, what a string keeps of its ring.
LOSS = 0.9982
# A damped string falls silent over this many seconds (e-folding), its finger lifted.
RELEASE = 0.05


def pluck(
    out: array,
    start: float,
    midi: int,
    level: float,
    random: Random,
    stop: float | None = None,
    smoothing: int = 3,
) -> None:
    """One nylon string plucked (Karplus-Strong), in tune to a cent, damped at `stop` if given.

    The loop's two-point average delays it half a sample and a first-order allpass the fraction
    a whole number of samples misses, so that a melody is in tune with itself and its chords: a
    rounded delay line is up to 30 cents out in the treble. The burst is smoothed (`smoothing`
    passes: the flesh of a finger, not a pick) and centred, so that it carries no offset.
    """
    delay = RATE / frequency(midi) - 0.5
    whole = int(delay - 0.1)
    fraction = delay - whole
    allpass = (1 - fraction) / (1 + fraction)
    burst = [random.uniform(-1, 1) for _ in range(whole)]
    for _ in range(smoothing):
        burst = [(burst[i] + burst[i - 1]) * 0.5 for i in range(whole)]
    mean = sum(burst) / whole
    burst = [value - mean for value in burst]
    begin = round(start * RATE)
    last = len(out) if stop is None else min(len(out), round((stop + 6 * RELEASE) * RATE))
    damped = None if stop is None else round((stop - start) * RATE)
    ring = array("d", bytes(8 * max(0, last - begin)))
    previous_in = previous_out = 0.0
    for k in range(last - begin):
        if k < whole:
            value = burst[k]
        else:
            averaged = 0.5 * (ring[k - whole] + (ring[k - whole - 1] if k > whole else 0.0))
            passed = allpass * averaged + previous_in - allpass * previous_out
            previous_in, previous_out = averaged, passed
            value = LOSS * passed
        ring[k] = value
        gain = level * min(1.0, k / 40)
        if damped is not None and k > damped:
            gain *= exp(-(k - damped) / (RELEASE * RATE))
        out[begin + k] += value * gain


def assert_in_tune() -> None:
    """A string sounds the note asked, within two cents, from the low E to the top of a melody."""
    for midi in (40, 57, 69, 76):
        out = array("d", bytes(8 * round(0.4 * RATE)))
        pluck(out, 0.0, midi, 1.0, Random(1))
        signal = out[round(0.1 * RATE) :]
        expected = RATE / frequency(midi)

        def score(lag: int, signal: array = signal) -> float:
            return sum(signal[i] * signal[i + lag] for i in range(len(signal) - lag))

        lags = range(int(expected * 0.95), int(expected * 1.05) + 2)
        best = max(lags, key=score)
        left, middle, right = score(best - 1), score(best), score(best + 1)
        period = best + 0.5 * (left - right) / (left - 2 * middle + right)
        cents = 1200 * log2(expected / period)
        assert abs(cents) < 2, (midi, cents)


NOTE_NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
TOKEN = re.compile(r"^(r|[A-G][#b]?\d(?:\+[A-G][#b]?\d)*)(?::([\d./]+))?$")


def pitch(name: str) -> int:
    """`C4` is MIDI 60; a sharp or a flat after the letter moves it a semitone."""
    shift = {"#": 1, "b": -1}.get(name[1], 0) if len(name) > 2 else 0
    return 12 * (int(name[-1]) + 1) + NOTE_NAMES[name[0]] + shift


@dataclass(frozen=True)
class Event:
    at: Fraction
    notes: tuple[int, ...]


def line(text: str) -> list[Event]:
    """A line of notes: `G4:1.5`, `A2+E3:1/3`, a rest `r:2`, one unit when no length is given;
    bars `|` are for the reader alone."""
    events, at = [], Fraction(0)
    for token in text.replace("|", " ").split():
        match = TOKEN.match(token)
        assert match, token
        if match.group(1) != "r":
            events.append(Event(at, tuple(pitch(name) for name in match.group(1).split("+"))))
        at += Fraction(match.group(2) or "1")
    return events


def spans(text: str) -> list[tuple[Fraction, Fraction, str | None]]:
    """A line of chords, `G:2 D7:2`, as where each starts, how long it lasts and its name."""
    found, at = [], Fraction(0)
    for token in text.replace("|", " ").split():
        name, _, length = token.partition(":")
        assert name == "r" or name in CHORDS, token
        found.append((at, Fraction(length or "1"), None if name == "r" else name))
        at += found[-1][1]
    return found


# A chord as a guitarist frets it: its bass, the bass it alternates with, the strings above.
CHORDS = {
    "C": (48, 43, (52, 55, 60)),
    "C7": (48, 43, (52, 58, 60)),
    "Cm": (48, 43, (51, 55, 60)),
    "Am": (45, 40, (52, 57, 60)),
    "A7": (45, 40, (52, 55, 61)),
    "Ab": (44, 39, (51, 56, 60)),
    "B7": (47, 42, (51, 57, 59)),
    "Dm": (50, 45, (53, 57, 62)),
    "Gm": (43, 50, (55, 58, 62)),
    "D": (50, 45, (54, 57, 62)),
    "D7": (50, 45, (54, 57, 60)),
    "Em": (40, 47, (55, 59, 64)),
    "E7": (40, 47, (56, 59, 62)),
    "F": (41, 48, (53, 57, 60)),
    "G": (43, 50, (55, 59, 62)),
    "G7": (43, 50, (53, 59, 62)),
    "A": (45, 40, (52, 57, 61)),
    "Bb7": (46, 41, (53, 56, 62)),
    "Eb": (39, 46, (55, 58, 63)),
}
# How a bar is accompanied: its length in units, where the basses fall (the first on the root,
# the next on the alternate), where the strings above sound, together or one by one.
PATTERNS = {
    "4/4": (4, (0, 2), (1, 3), "chord"),
    "3/4": (3, (0,), (1, 2), "chord"),
    "2/4": (2, (0,), (1,), "chord"),
    "6/8": (6, (0,), (3,), "chord"),
    "6/4": (6, (0, 3), (1, 2, 4, 5), "arpeggio"),
    "flowing": (4, (0, 2), (0.5, 1, 1.5, 2.5, 3, 3.5), "arpeggio"),
}
# The strings of a chord an arpeggio walks: the middle one, the top, the lowest, the top.
WALK = (1, 2, 0, 2)
# How loud each part plays against the melody.
LEVELS = {"melody": 1.0, "bass": 0.6, "chord": 0.22, "arpeggio": 0.3, "voice": 0.36, "final": 0.3}


@dataclass(frozen=True)
class Tune:
    id: str
    title: str
    origin: str
    # Seconds a unit of its lines lasts: a quarter, an eighth, a sixteenth or a triplet.
    unit: float
    melody: str
    # Chords by units, accompanied as `pattern` says, its bars starting after `pickup` units.
    chords: str | None = None
    pattern: str = "4/4"
    pickup: Fraction = Fraction(0)
    # A line the piece writes out beside its melody, softer, each note ringing to its bar's end.
    voice: str | None = None
    bar: Fraction = Fraction(4)
    # The chord rolled to close the phrase, `tag` units after its last note.
    final: str | None = None
    tag: Fraction = Fraction(0)
    # Seconds the end rings after the last string struck.
    ring: float = 1.0


# What a pluck is: when, which string, how loud, how bright, when it is damped (None: it rings).
Pluck = tuple[float, int, float, int, float | None]


def accompaniment(tune: Tune, until: Fraction) -> list[tuple[Fraction, str, int]]:
    """The accompaniment's strings before `until`, by its chords and its pattern."""
    if tune.chords is None:
        return []
    bar, basses, strings, style = PATTERNS[tune.pattern]
    chords = spans(tune.chords)
    end = chords[-1][0] + chords[-1][1]
    found: list[tuple[Fraction, str, int]] = []
    walk, start = 0, tune.pickup
    while start < end:
        for position in sorted({*basses, *strings}):
            at = start + Fraction(position)
            name = next((n for s, length, n in chords if s <= at < s + length), None)
            if at >= until or name is None:
                continue
            root, alternate, tones = CHORDS[name]
            if position in basses:
                found.append((at, "bass", root if position == basses[0] else alternate))
            elif style == "chord":
                found.extend((at, "chord", tone) for tone in tones)
            else:
                found.append((at, "arpeggio", tones[WALK[walk % len(WALK)]]))
                walk += 1
        start += bar
    return found


def arrangement(tune: Tune) -> list[Pluck]:
    """Every string the musician plucks for a tune, in seconds."""

    def seconds(units: Fraction) -> float:
        return float(units) * tune.unit

    melody = line(tune.melody)
    plucks: list[Pluck] = []
    for index, event in enumerate(melody):
        # Legato: a melody note rings until the next is struck, then the finger leaves it.
        stop = seconds(melody[index + 1].at) + 0.03 if index + 1 < len(melody) else None
        plucks.extend((seconds(event.at), midi, LEVELS["melody"], 2, stop) for midi in event.notes)
    closing = melody[-1].at + tune.tag
    parts = accompaniment(tune, closing if tune.final else melody[-1].at + Fraction(1, 64))
    for index, (at, role, midi) in enumerate(parts):
        after = [later for later, other, _ in parts[index + 1 :] if later > at]
        if role == "bass":
            following = [later for later, other, _ in parts[index + 1 :] if other == "bass"]
            ends = following[0] if following else closing
        elif role == "chord":
            ends = after[0] if after else closing
        else:
            following = [later for later, other, _ in parts[index + 1 :] if other == "bass"]
            ends = following[0] if following else closing
        plucks.append((seconds(at), midi, LEVELS[role], 3, seconds(ends) + 0.05))
    if tune.voice:
        for event in line(tune.voice):
            bar_end = tune.pickup + tune.bar * ((event.at - tune.pickup) // tune.bar + 1)
            level = LEVELS["bass"] if max(event.notes) < 52 else LEVELS["voice"]
            plucks.extend((seconds(event.at), m, level, 3, seconds(bar_end)) for m in event.notes)
    if tune.final:
        root, _, tones = CHORDS[tune.final]
        at = seconds(closing)
        plucks.append((at, root, LEVELS["bass"], 3, None))
        plucks.extend(
            (at + 0.03 * (index + 1), tone, LEVELS["final"], 3, None)
            for index, tone in enumerate(tones)
        )
    return plucks


def tune_renderer(tune: Tune) -> Callable[[], array]:
    """The tune as a recording: its plucks, a little loose in time, as a hand plays them."""

    def render() -> array:
        plucks = arrangement(tune)
        seconds = max(start for start, *_ in plucks) + tune.ring
        assert seconds <= TUNE_SECONDS_MAX, (tune.id, seconds)
        random = Random(sum(map(ord, tune.id)))
        out = array("d", bytes(8 * round(seconds * RATE)))
        for start, midi, level, smoothing, stop in sorted(plucks, key=lambda p: (p[0], p[1])):
            loose = 0.0 if level == LEVELS["bass"] else random.uniform(-0.006, 0.006)
            pluck(out, max(0.0, start + loose), midi, level, random, stop, smoothing)
        return out

    return render


def bars(*parts: str) -> str:
    """Lines joined at a bar line: the sections of a piece, played one after another."""
    return " | ".join(parts)


FRERE_JACQUES = (
    "G4 A4 B4 G4 | G4 A4 B4 G4 | B4 C5 D5:2 | B4 C5 D5:2 | D5:.5 E5:.5 D5:.5 C5:.5 B4 G4"
    " | D5:.5 E5:.5 D5:.5 C5:.5 B4 G4 | G4 D4 G4:2 | G4 D4 G4:2"
)
CLAIR = "G4 G4 G4 A4 | B4:2 A4:2 | G4 B4 A4 A4 | G4:4"
CLAIR_BRIDGE = "A4 A4 A4 A4 | E4:2 E4:2 | A4 G4 F#4 E4 | D4:4"
CLAIR_CHORDS = "G:4 | G:2 D:2 | G:2 D:2 | G:4"
AVIGNON = (
    "G4:.5 G4:.5 G4 | A4:.5 A4:.5 A4 | B4:.75 C5:.25 D5:.5 G4:.5 | F#4:.75 G4:.25 A4:.5 D4:.5"
    " | G4:.5 G4:.5 G4 | A4:.5 A4:.5 A4 | B4:.75 C5:.25 D5:.5 G4:.5 | A4:.5 F#4:.5 G4"
)
AVIGNON_CHORDS = "G:2 | D:2 | G:2 | D:2 | G:2 | D:2 | G:2 | D7:1 G:1"
AVIGNON_VERSE = (
    "G4:.75 G4:.25 G4:.5 G4:.5 | A4 G4:.5 r:.5 | G4:.75 G4:.25 G4:.5 G4:.5 | A4 G4:.5 r:.5"
)
GREEN_A = "G4:2 A4 B4:1.5 C5:.5 B4 | A4:2 F#4 D4:1.5 E4:.5 F#4"
GREEN_CHORUS = "D5:3 D5:2 C#5:.5 B4:.5 | A4:2 F#4 D4:1.5 E4:.5 F#4"
SAILOR = (
    "B4 B4:.5 B4:.5 B4 B4:.5 B4:.5 | B4 E4 G4 B4 | A4 A4:.5 A4:.5 A4 A4:.5 A4:.5 | A4 D4 F#4 A4"
    " | B4 B4:.5 B4:.5 B4 B4:.5 B4:.5 | B4 C#5 D5 E5 | D5 B4 A4 F#4 | E4:2 E4 r"
)
SAILOR_CHORDS = "Em:4 | Em:4 | D:4 | D:4 | Em:4 | A:4 | D:4 | Em:4"
SAINTS = (
    "D5:2 | r:.5 G4:.5 B4:.5 C5:.5 | D5:2 | r:.5 G4:.5 B4:.5 C5:.5 | D5 B4 | G4 B4 | A4:2"
    " | r:.5 B4:.5 B4:.5 A4:.5 | G4:2 | B4 D5 | D5:.5 C5:1.5 | r B4:.5 C5:.5 | D5 B4 | G4 A4"
    " | G4:2"
)
SAINTS_CHORDS = (
    "G:2 | G:2 | G:2 | G:2 | G:2 | G:2 | D7:2 | G7:2 | C:2 | G:2 | D7:2 | G:2 | G:2 | D7:2 | G:2"
)
CUCARACHA = (
    "D4:.5 D4:.5 D4:.5 | G4 B4:.5 D4:.5 D4:.5 D4:.5 | G4 B4:2"
    " | G4:.5 G4:.5 F#4:.5 F#4:.5 E4:.5 E4:.5 | D4:1.5 D4:.5 D4:.5 D4:.5"
    " | F#4 A4:.5 D4:.5 D4:.5 D4:.5 | F#4 A4:2 | D5:.5 E5:.5 D5:.5 C5:.5 B4:.5 A4:.5 | G4:3"
)
CUCARACHA_VERSE = (
    "D4:.5 D4:.5 G4:.5 G4:.5 B4:.5 B4:.5 | D5 B4:2 | D5:.5 E5:.5 D5:.5 C5:.5 B4:.5 D5:.5"
    " | C5 A4:2 | D4:.5 D4:.5 F#4:.5 F#4:.5 A4:.5 A4:.5 | C5 A4:2"
    " | D5:.5 E5:.5 D5:.5 C5:.5 B4:.5 A4:.5 | B4 G4:.5"
)
JARABE = (
    "E5 C#5 C5 C#5 A4 G#4 | A4 E4:2 r C#4 D4 | E4 F#4 G#4 A4 B4 C#5 | D5 B4:2 r D5 C#5"
    " | D5 B4 A#4 B4 G#4 G4 | G#4 E4:2 r E5 D#5 | E5 F#5 E5 D5 C#5 B4"
)
JARABE_CHORDS = "A:6 | A:6 | E7:6 | E7:6 | E7:6 | E7:6 | E7:6"
ROMANCE = (
    "B4:3 B4:3 B4:3 | B4:3 A4:3 G4:3 | G4:3 F#4:3 E4:3 | E4:3 G4:3 B4:3 | E5:3 E5:3 E5:3"
    " | E5:3 D5:3 C5:3 | C5:3 B4:3 A4:3 | A4:3 B4:3 C5:3 | B4:3 C5:3 B4:3 | D#5:3 C5:3 B4:3"
    " | B4:3 A4:3 G4:3 | G4:3 F#4:3 E4:3 | F#4:3 F#4:3 F#4:3 | F#4:3 G4:3 F#4:3 | E4:3 E4:3 E4:3"
    " | E4:9"
)


def triplets(bass: str, upper: str, lower: str) -> str:
    """A bar of the Romance's left hand and open strings: the bass, then two strings each beat."""
    return f"{bass} {upper} {lower} r {upper} {lower} r {upper} {lower}"


ROMANCE_VOICE = bars(
    *[triplets("E2", "B3", "G3")] * 6,
    *[triplets("A2", "E4", "C4")] * 2,
    *[triplets("B2", "F#4", "D#4")] * 2,
    *[triplets("E2", "B3", "G3")] * 2,
    *[triplets("B2", "B3", "A3")] * 2,
    "E3 B3 G3 B2 B3 G3 G2 B3 G3",
    "E2+B2+E3+G3+B3:9",
)
ELISE = (
    "E5 D#5 E5 B4 D5 C5 | A4:2 r C4 E4 A4 | B4:2 r E4 G#4 B4 | C5:2 r E4 E5 D#5"
    " | E5 D#5 E5 B4 D5 C5 | A4:2 r C4 E4 A4 | B4:2 r E4 C5 B4"
)
ELISE_LEFT = (
    "r:6 | A2 E3 A3 r:3 | E2 E3 G#3 r:3 | A2 E3 A3 r:3 | r:6 | A2 E3 A3 r:3 | E2 E3 G#3 r:3"
)
ODE = (
    "B4 B4 C5 D5 | D5 C5 B4 A4 | G4 G4 A4 B4 | B4:1.5 A4:.5 A4:2 | B4 B4 C5 D5 | D5 C5 B4 A4"
    " | G4 G4 A4 B4 | A4:1.5 G4:.5 G4:2 | A4 A4 B4 G4 | A4 B4:.5 C5:.5 B4 G4"
    " | A4 B4:.5 C5:.5 B4 A4 | G4 A4 D4 B4:2 | B4 C5 D5 | D5 C5 B4 A4 | G4 G4 A4 B4"
    " | A4:1.5 G4:.5 G4:2"
)
ODE_CHORDS = (
    "G:4 | D7:4 | G:4 | D:4 | G:4 | D7:4 | G:4 | D7:2 G:2 | D7:2 G:2 | D7:2 G:2 | D7:4 | G:4"
    " | G:4 | D7:4 | G:4 | D7:2 G:2"
)
ENTCHEN = (
    "G4:.5 A4:.5 B4:.5 C5:.5 D5 D5 | E5:.5 E5:.5 E5:.5 E5:.5 D5:2 | E5:.5 E5:.5 E5:.5 E5:.5 D5:2"
    " | C5:.5 C5:.5 C5:.5 C5:.5 B4 B4 | A4:.5 A4:.5 A4:.5 A4:.5 G4:2"
)
ENTCHEN_CHORDS = "G:4 | C:2 G:2 | C:2 G:2 | D7:2 G:2 | D7:2 G:2"
LUCIA = (
    "G4 G4:1.5 C5:.5 | C5:.5 B4:.5 B4:2 | F4 F4:1.5 A4:.5 | A4:.5 G4:.5 G4:2 | E4 A4 G4"
    " | G4:.5 F#4:.5 F4:2 | F4 E4 D4 | A4 G4:2"
)
LUCIA_REFRAIN = (
    "E5 D5 C5 | B4:.5 A4:.5 D5:2 | D5 C5 A4 | F#4:.5 G4:.5 C5:2"
    " | E5:.5 C5:.5 C5:.5 G4:.5 G4:.5 E4:.5 | F4:.5 D5:.5 D5:2"
)
LUCIA_CHORDS = "C:3 | G7:3 | F:3 | C:3 | A7:3 | Dm:3 | G7:3 | C:3"
LUCIA_REFRAIN_CHORDS = "C:3 | Dm:3 | F:3 | C:3 | C:3 | Dm:3 | G7:3 | C:3"
FUNICULI_VERSE = (
    "Bb4 | Eb5:8 Eb5 D5:2 D5 | Bb4:2 Bb4 C5:2 C5 | G4:3 G4:5 G4 F4:2 Eb4"
    " | Eb4:7 r G4 F4:2 Eb4 | Eb4:8 r:3 Bb4"
)
FUNICULI_CHORUS = (
    "D5:3 C5 r:2 | D5:3 C5 r:2 | Eb5:2 D5 C5:2 Eb5 | D5:5 r | D5:3 C5 r:2 | D5:3 C5 r:2"
    " | Eb5:2 D5 C5:2 Eb5 | Bb4 r G4 G4:2 G4 | G4+F4:2 G4+F4 G4+F4:2 G4+F4"
    " | G4+Eb4:2 G4+Eb4 G4+Eb4:2 G4+Eb4 | G4:2 G4 G4:2 G4 | Eb5:6 | F5:2 Eb5 C5:2 Eb5"
    " | Bb4 r G4 G4:2 Ab4 | Bb4:2 Ab4 G4:2 F4 | Eb4:3"
)
FUNICULI_CHORDS = (
    "r:1 | Eb:6 | Eb:3 Bb7:3 | Eb:3 Ab:3 | Eb:6 | Bb7:3 Eb:3 | Eb:6 | Bb7:6 | Eb:6 | Eb:3 Bb7:3"
    " | Bb7:6 | Bb7:6 | Bb7:6 | Bb7:6 | Bb7:6 | Bb7:6 | Bb7:6 | Eb:6 | G7:6 | Cm:6 | G7:6"
    " | Cm:6 | Ab:6 | Eb:6 | Bb7:6 | Eb:3"
)
DONNA = (
    "A4 A4 A4 | C5:.5 Bb4:.5 G4:2 | G4 G4 G4 | Bb4:.5 A4:.5 F4:2 | A4 G4 F4 | F4:.5 E4:.5 E4:2"
    " | G4 F4 D4 | D4:.5 C4:.5 C4:2"
)
DONNA_CHORDS = "F:3 | C7:3 | C7:3 | F:3 | F:3 | C7:3 | C7:3 | F:3"
DONNA_B = (
    "G4:.5 A4:.5 G4 G4 | C5 G4:2 | A4:.5 Bb4:.5 A4 A4 | D5 A4:2 | C5:.5 D5:.5 C5 C5 | D5:2 C5"
    " | Bb4 A4 G4 | F4:2 C4:.5 C5:.5 | C5:2 C4:.5 C5:.5 | C5:2 C4:.5 C5:.5 | Bb4 A4 G4 | F4:3"
    " | C5:3 | C5:2 C#5 | E5:.5 D5:.5 C5:.5 Bb4:.5 A4:.5 G4:.5 | F4 F4:2"
)
DONNA_B_CHORDS = (
    "G7:3 | C:3 | A7:3 | Dm:3 | C7:3 | F:3 | C7:3 | F:3 | C7:3 | F:3 | C7:3 | F:3 | C7:3 | C7:3"
    " | Gm:1 C7:2 | F:3"
)
MO_LI_HUA = (
    "B4 B4:.5 D5:.5 E5:.5 G5:.5 G5:.5 E5:.5 | D5 D5:.5 E5:.5 D5:2"
    " | B4 B4:.5 D5:.5 E5:.5 G5:.5 G5:.5 E5:.5 | D5 D5:.5 E5:.5 D5:2 | D5 D5 D5 B4:.5 D5:.5"
    " | E5 E5 D5:2 | B4 A4:.5 B4:.5 D5 B4:.5 A4:.5 | G4 G4:.5 A4:.5 G4:2"
    " | B4:.5 A4:.5 G4:.5 B4:.5 A4:1.5 B4:.5 | D5 E5:.5 G5:.5 D5:2"
    " | A4 B4:.5 D5:.5 A4:.5 B4:.5 G4:.5 E4:.5 | D4:2 E4 G4"
    " | A4:1.5 B4:.5 G4:.5 A4:.5 G4:.5 E4:.5 | D4:4"
)
MO_LI_HUA_CHORDS = (
    "G:2 Em:2 | G:4 | G:2 Em:2 | G:4 | G:4 | C:2 G:2 | G:4 | G:4 | Em:2 D:2 | G:4 | D:2 Em:2"
    " | G:4 | D:2 Em:2 | G:4"
)
SONG_BIE_A = "D5 B4:.5 D5:.5 G5:2 | E5 G5 D5:2 | D5 G4:.5 A4:.5 B4 A4:.5 G4:.5 | A4:4"
SONG_BIE_B = "D5 B4:.5 D5:.5 G5:1.5 F#5:.5 | E5 G5 D5:2 | D5 A4:.5 B4:.5 C5:1.5 F#4:.5 | G4:4"
SONG_BIE_C = (
    "E5 G5 G5:2 | F#5 E5:.5 F#5:.5 G5:2 | E5:.5 F#5:.5 G5:.5 E5:.5 E5:.5 D5:.5 B4:.5 G4:.5"
    " | A4:4"
)

TUNES = (
    Tune(
        "tune-frere-jacques",
        "Frère Jacques",
        "traditional French round, 18th century",
        60 / 132,
        FRERE_JACQUES,
        "G:1 D7:1 G:2 | G:1 D7:1 G:2 | G:4 | G:4 | G:4 | G:4 | G:1 D7:1 G:2 | G:1 D7:1 G:2",
        final="G",
        ring=1.2,
    ),
    Tune(
        "tune-au-clair-de-la-lune",
        "Au clair de la lune",
        "traditional French song, 18th century",
        60 / 150,
        bars(CLAIR, CLAIR, CLAIR_BRIDGE, CLAIR),
        bars(CLAIR_CHORDS, CLAIR_CHORDS, "D:4 | A7:4 | D:2 A7:2 | D:2 D7:2", CLAIR_CHORDS),
        final="G",
        ring=1.1,
    ),
    Tune(
        "tune-sur-le-pont-d-avignon",
        "Sur le pont d'Avignon",
        "traditional French song, as Jean-Baptiste Weckerlin (1821-1910) published it in 1870",
        60 / 132,
        bars(AVIGNON, AVIGNON_VERSE, AVIGNON),
        bars(AVIGNON_CHORDS, "G:2 | D7:1 G:1 | G:2 | D7:1 G:1", AVIGNON_CHORDS),
        pattern="2/4",
        final="G",
        ring=1.1,
    ),
    Tune(
        "tune-greensleeves",
        "Greensleeves",
        "traditional English ballad, 16th century",
        60 / 180,
        bars(
            "E4",
            GREEN_A,
            "G4:2 E4 E4:1.5 D#4:.5 E4 | F#4:2 D#4 B3:2 E4",
            GREEN_A,
            "G4:1.5 F#4:.5 E4 D#4:1.5 C#4:.5 D#4 | E4:3 B3:3",
            GREEN_CHORUS,
            "G4:2 E4 E4:1.5 D#4:.5 E4 | F#4:2 D#4 B3:3",
            GREEN_CHORUS,
            "G4:2 E4 D#4:1.5 C#4:.5 D#4 | E4:5",
        ),
        "r:1 | Em:6 | D:6 | Em:6 | B7:6 | Em:6 | D:6 | Em:3 B7:3 | Em:6 | G:6 | D:6 | Em:6"
        " | B7:6 | G:6 | D:6 | Em:3 B7:3 | Em:5",
        pattern="6/4",
        pickup=Fraction(1),
        final="Em",
        ring=1.2,
    ),
    Tune(
        "tune-drunken-sailor",
        "What Shall We Do with the Drunken Sailor",
        "traditional sea shanty, 19th century",
        60 / 176,
        bars(SAILOR, SAILOR),
        bars(SAILOR_CHORDS, SAILOR_CHORDS),
        final="Em",
    ),
    Tune(
        "tune-when-the-saints",
        "When the Saints Go Marching In",
        "traditional American spiritual",
        60 / 184,
        bars("G4:.5 B4:.5 C5:.5", SAINTS, "r:.5 G4:.5 B4:.5 C5:.5", SAINTS),
        bars("r:1.5", SAINTS_CHORDS, "G:2", SAINTS_CHORDS),
        pattern="2/4",
        pickup=Fraction(3, 2),
        final="G",
    ),
    Tune(
        "tune-la-cucaracha",
        "La Cucaracha",
        "traditional Spanish-language folk song, 19th century",
        60 / 160,
        bars(CUCARACHA, CUCARACHA_VERSE, CUCARACHA),
        "r:1.5 | G:3 | G:3 | D7:3 | D7:3 | D7:3 | D7:3 | D7:3 | G:3 | G:3 | G:3 | G:3 | D7:3"
        " | D7:3 | D7:3 | D7:3 | G:3 | G:3 | G:3 | D7:3 | D7:3 | D7:3 | D7:3 | D7:3 | G:3",
        pattern="3/4",
        pickup=Fraction(3, 2),
        final="G",
    ),
    Tune(
        "tune-jarabe-tapatio",
        "Jarabe tapatío",
        "traditional Mexican dance tune, 19th century",
        60 / 132 / 3,
        bars("E5 D#5", JARABE, "A4 r:3 E5 D#5", JARABE, "A4:2"),
        bars("r:2", JARABE_CHORDS, "A:6", JARABE_CHORDS, "A:2"),
        pattern="6/8",
        pickup=Fraction(2),
        final="A",
    ),
    Tune(
        "tune-romance",
        "Romance",
        "anonymous Spanish guitar piece, 19th century",
        60 / 120 / 3,
        ROMANCE,
        # Each beat a triplet: the melody on the first string, then two strings below it, over
        # the bass ringing through the bar, as the piece is written for the guitar.
        voice=ROMANCE_VOICE,
        bar=Fraction(9),
        ring=1.5,
    ),
    Tune(
        "tune-ode-an-die-freude",
        "Ode an die Freude",
        "Ludwig van Beethoven (1770-1827), Symphony No. 9 (1824)",
        60 / 144,
        ODE,
        ODE_CHORDS,
        final="G",
    ),
    Tune(
        "tune-fur-elise",
        "Für Elise",
        "Ludwig van Beethoven (1770-1827), Bagatelle in A minor WoO 59 (1810)",
        60 / 84 / 4,
        bars("E5 D#5", ELISE, "A4:2 r:2 E5 D#5", ELISE, "A4:6"),
        # The left hand's arpeggios between the right hand's notes, as Beethoven wrote them.
        voice=bars("r:2", ELISE_LEFT, "A2 E3 A3 r:3", ELISE_LEFT, "A2 E3 A3:4"),
        pickup=Fraction(2),
        bar=Fraction(6),
        ring=1.3,
    ),
    Tune(
        "tune-alle-meine-entchen",
        "Alle meine Entchen",
        "traditional German children's song, 19th century",
        60 / 168,
        bars(ENTCHEN, ENTCHEN),
        bars(ENTCHEN_CHORDS, ENTCHEN_CHORDS),
        final="G",
    ),
    Tune(
        "tune-santa-lucia",
        "Santa Lucia",
        "Neapolitan song Teodoro Cottrau (1827-1879) published in 1849",
        60 / 138,
        bars(
            LUCIA,
            LUCIA_REFRAIN,
            "D5 A4:1.5 B4:.5 | D5 C5:2",
            LUCIA_REFRAIN,
            "D5 E5:1.5 D5:.5 | D5 C5:2",
        ),
        bars(LUCIA_CHORDS, LUCIA_REFRAIN_CHORDS, LUCIA_REFRAIN_CHORDS),
        pattern="3/4",
        final="C",
        ring=1.1,
    ),
    Tune(
        "tune-funiculi-funicula",
        "Funiculì, funiculà",
        "Luigi Denza (1846-1922), 1880",
        60 / 126 / 3,
        bars(FUNICULI_VERSE, FUNICULI_CHORUS),
        FUNICULI_CHORDS,
        pattern="6/8",
        pickup=Fraction(1),
        final="Eb",
        ring=1.1,
    ),
    Tune(
        "tune-la-donna-e-mobile",
        "La donna è mobile",
        "Giuseppe Verdi (1813-1901), Rigoletto (1851)",
        0.183,
        bars(DONNA, DONNA, DONNA_B),
        bars(DONNA_CHORDS, DONNA_CHORDS, DONNA_B_CHORDS),
        pattern="3/4",
        final="F",
    ),
    Tune(
        "tune-mo-li-hua",
        "Mo Li Hua",
        "traditional Chinese folk song, 18th century",
        60 / 106,
        MO_LI_HUA,
        MO_LI_HUA_CHORDS,
        pattern="flowing",
        final="G",
        ring=1.3,
    ),
    Tune(
        "tune-song-bie",
        "Song Bie",
        "John P. Ordway (1824-1880), Dreaming of Home and Mother (1851), sung in China as Song Bie",
        60 / 112,
        bars(SONG_BIE_A, SONG_BIE_B, SONG_BIE_C, SONG_BIE_B),
        "G:4 | C:2 G:2 | G:4 | D:4 | G:4 | C:2 G:2 | D7:4 | G:4 | C:4 | D:2 G:2 | C:2 G:2 | D:4"
        " | G:4 | C:2 G:2 | D7:4 | G:4",
        pattern="flowing",
        final="G",
        ring=1.3,
    ),
)


def write_wav(samples: array, path: Path) -> None:
    peak = max(1e-9, max(abs(value) for value in samples))
    pcm = array("h", (round(32767 * tanh(1.2 * value / peak) / tanh(1.2)) for value in samples))
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(pcm.tobytes())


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


def encode(source: Path, destination: Path, fade_out: float) -> None:
    """Two-pass loudness to -24 LUFS / -7 dBTP, short fades, MP3 mono 32 kHz 64 kbit/s."""
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(source), "-vn"]
    first = subprocess.run(
        command + ["-af", "loudnorm=I=-24:TP=-7:LRA=7:print_format=json", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    stats, _ = json.JSONDecoder().raw_decode(first.stderr[first.stderr.rfind("{") :])
    measured = (
        "loudnorm=I=-24:TP=-7:LRA=7:linear=true"
        f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
        f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
        f":offset={stats['target_offset']}"
    )
    end = max(0.0, duration(source) - fade_out)
    subprocess.run(
        command
        + [
            "-af",
            f"{measured},afade=t=in:d=0.006,afade=t=out:st={end}:d={fade_out}",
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


def composition_digest(path: Path) -> str:
    """SHA-256 of this script as a fresh clone checks it out (LF)."""
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


# Every cue: how to render it, its closing fade, what it is, and, for a tune, the melody's origin.
CUES: dict[str, tuple[Callable[[], array], float, str, dict[str, str] | None]] = {
    "shop-bell": (
        bell,
        0.05,
        "A small brass shop bell on its spring, rung by an opening door: one bright strike "
        "and two lighter jingles fading away. Original procedural composition.",
        None,
    ),
    **{
        tune.id: (
            tune_renderer(tune),
            0.35,
            f'A street musician\'s nylon-string guitar plays the whole of "{tune.title}" '
            f"({tune.origin}): a melody in the public domain, in an original arrangement "
            "rendered by plucked-string synthesis.",
            {"title": tune.title, "origin": tune.origin, "status": "public domain"},
        )
        for tune in TUNES
    },
}


def compose(kind: str, work: Path) -> dict:
    render, fade_out, text, melody = CUES[kind]
    source = work / f"{kind}.wav"
    write_wav(render(), source)
    destination = TARGET / f"{kind}.mp3"
    encode(source, destination, fade_out)
    data = destination.read_bytes()
    seconds = duration(destination)
    if melody is not None:
        assert seconds <= TUNE_SECONDS_MAX + 0.05, (kind, seconds)
    asset = {
        "id": kind,
        "file": destination.name,
        "text": text,
        "duration_seconds": round(seconds, 3),
        "loop": False,
        "provider": "local",
        "model": "original-procedural-score" if melody is None else "procedural-arrangement",
        "state": "composed",
        "billed_credits": 0,
        "bytes": len(data),
        "sha256": sha256(data).hexdigest(),
        "source_sha256": sha256(source.read_bytes()).hexdigest(),
        "composition_source": "scripts/world-quarter-audio.py",
        "composition_source_sha256": composition_digest(Path(__file__)),
        "encoding": "MP3 mono 32000 Hz 64 kbit/s",
        "normalization": "Two-pass -24 LUFS / -7 dBTP target; short fades",
    }
    if melody is not None:
        asset["melody"] = melody
    return asset


def merge(manifest: dict, assets: list[dict]) -> dict:
    """Install the cues, drop the retired; the revision moves on when a public file changed."""
    ids = {asset["id"] for asset in assets}
    prior = {
        a["id"]: a["sha256"] for a in manifest["assets"] if a["id"] in ids or a["id"] in RETIRED
    }
    changed = prior != {asset["id"]: asset["sha256"] for asset in assets}
    merged = {**manifest}
    merged["assets"] = [
        a for a in manifest["assets"] if a["id"] not in ids and a["id"] not in RETIRED
    ] + assets
    merged["asset_revision"] = manifest["asset_revision"] + (1 if changed else 0)
    note = manifest.get("license_note", "").replace(FORMER_NOTE, "").replace(CLAIM, QUALIFIED_CLAIM)
    note = " ".join(note.split())
    merged["license_note"] = note if NOTE in note else f"{note} {NOTE}".strip()
    return merged


def main() -> None:
    assert_in_tune()
    manifest_path = TARGET / "provenance.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as folder:
        assets = [compose(kind, Path(folder)) for kind in CUES]
    merged = merge(manifest, assets)
    text = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
    json.loads(text)
    manifest_path.write_bytes(text.encode("utf-8"))
    for kind in RETIRED:
        (TARGET / f"{kind}.mp3").unlink(missing_ok=True)
    for asset in assets:
        print(asset["id"], asset["duration_seconds"], "s", asset["bytes"], "bytes")
    print("revision", merged["asset_revision"])


if __name__ == "__main__":
    main()

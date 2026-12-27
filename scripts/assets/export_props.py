#!/usr/bin/env python3
"""Build what surrounds the companions, shared by all of them: the weather and the theatre.

blender --background --factory-startup --python scripts/assets/export_props.py -- \
    --output <folder> weather theatre

Blender is an authoring tool only: nothing here runs in the application.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))

from props import theatre, weather, writer  # noqa: E402

SETS = {"weather": weather.build, "theatre": theatre.build}


def main() -> None:
    """Build the sets asked for."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("sets", nargs="+", choices=tuple(SETS))
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for name in args.sets:
        writer.write(SETS[name](), args.output / f"{name}.bin")


main()

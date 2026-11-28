"""Load the repository's actual revision module for populated PostgreSQL migration proofs."""

import importlib.util
from pathlib import Path
from types import ModuleType


def load_migration(name: str) -> ModuleType:
    """Import one migration by its reviewed filename without changing Alembic state."""
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

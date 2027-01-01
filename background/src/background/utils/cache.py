import os
from pathlib import Path

from platformdirs import user_cache_dir


def ensure_cache_structure() -> None:

    cache_root = Path(os.environ.get("SYFU_HOME") or user_cache_dir("syfu"))

    directories = [
        cache_root / "context",
        cache_root / "brain",
        cache_root / "logs",
    ]

    for d in directories:
        if d.is_symlink() or d.is_junction() or d.resolve() != cache_root.resolve() / d.name:
            raise ValueError("Linked workspace directory")
        d.mkdir(parents=True, exist_ok=True)

    files = [
        cache_root / ".sync_state.json",
        cache_root / "context" / "long-term-context.md",
        cache_root / "context" / "short-term-context.md",
        cache_root / "brain" / "index.md",
    ]

    for f in files:
        if f.is_symlink():
            raise ValueError("Linked workspace file")
        if not f.exists():
            f.touch()

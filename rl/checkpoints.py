"""Resolve a run once, so every seat sees the same published weights."""

from pathlib import Path


def checkpoint(path):
    path = Path(path)
    if not path.is_dir():
        return path
    candidates = (p for p in path.glob("*.safetensors") if p.stem.isdecimal())
    latest = max(candidates, key=lambda p: int(p.stem), default=None)
    if latest is None:
        raise ValueError(f"No numbered checkpoint in {path}")
    return latest

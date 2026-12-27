"""Compiled Wiezen simulation core (built from the Rust crate)."""
try:
    from . import _wiezen_core
except ImportError:  # Source checkout before `uv sync` builds the extension.
    _wiezen_core = None

__all__ = ["_wiezen_core"]

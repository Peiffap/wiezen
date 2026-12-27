"""Compiled Wiezen simulation core (built from the Rust crate)."""

from importlib.util import find_spec

if find_spec(f"{__name__}._wiezen_core") is None:
    _wiezen_core = None
else:
    # An installed extension with a broken ABI must surface its import error.
    from . import _wiezen_core

__all__ = ["_wiezen_core"]

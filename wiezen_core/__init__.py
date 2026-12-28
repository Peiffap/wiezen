"""Compiled Wiezen simulation core (built from the Rust crate)."""

from importlib.util import find_spec
from pathlib import Path


def _stamp(path):
    info = Path(path).stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def binary_changed():
    """Detect replacements even when the new module has the same API number."""
    if _wiezen_core is None:
        return False
    try:
        return _stamp(_wiezen_core.__file__) != _wiezen_core._loaded_stamp
    except OSError:
        return True


if find_spec(f"{__name__}._wiezen_core") is None:
    _wiezen_core = None
else:
    # An installed extension with a broken ABI must surface its import error.
    from . import _wiezen_core

    # Streamlit may reload the Python wrapper while the shared library stays mapped.
    if not hasattr(_wiezen_core, "_loaded_stamp"):
        _wiezen_core._loaded_stamp = _stamp(_wiezen_core.__file__)

__all__ = ["_wiezen_core"]

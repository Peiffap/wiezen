"""One startup setting for local Wiezen data, independent of the working directory."""

import os
from pathlib import Path


def data_directory():
    configured = os.environ.get("WIEZEN_DATA_DIR")
    if configured is None:
        return Path(__file__).resolve().parent
    directory = Path(configured).expanduser()
    if not directory.is_absolute() or not directory.is_dir():
        raise ValueError("WIEZEN_DATA_DIR must point to an existing absolute directory")
    return directory.resolve()


DATA_DIR = data_directory()

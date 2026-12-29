"""Stable measurement identity shared by the standalone and app runners."""

import hashlib
import os
import platform
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


ORDERED_ENGINES = {
    "ordered": ("ORDERED_AUCTION", "ordered_outer_v2"),
    "ordered16": ("ORDERED_16", "ordered_outer_16_v1"),
}


def policy_identity(native, engine):
    if engine not in ORDERED_ENGINES:
        return engine
    marker, identity = ORDERED_ENGINES[engine]
    if getattr(native, marker, None) != identity:
        raise SystemExit("Rebuild the Wiezen extension for ordered auction evidence")
    return identity


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def provenance(native):
    # The checkout alone cannot identify a stale or externally built wheel.
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL, text=True
        ).strip()

    try:
        revision = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain", "--", "experiments", "rl", "rust"))
    except (OSError, subprocess.CalledProcessError):
        revision = dirty = None
    binary = getattr(native, "__file__", None)
    build = dict(
        checkout=revision,
        dirty=dirty,
        native=digest(binary) if binary else None,
        api=getattr(native, "API_VERSION", None),
        auction=getattr(native, "AUCTION_RULES", None),
        scoring="iwwa_piccolo_v1",
        python=platform.python_version(),
        platform=platform.platform(),
        rayon=os.environ.get("RAYON_NUM_THREADS"),
    )
    if hasattr(native, "RANK_GROUPING"):
        build["rank_grouping"] = native.RANK_GROUPING
    if hasattr(native, "AUCTION_POLICY"):
        build["rust_a_auction"] = native.AUCTION_POLICY
    if hasattr(native, "PAIRED_REVIEW"):
        build["paired_review"] = native.PAIRED_REVIEW
    if hasattr(native, "ORDERED_AUCTION"):
        build["ordered_auction"] = native.ORDERED_AUCTION
    if hasattr(native, "ORDERED_16"):
        build["ordered_16"] = native.ORDERED_16
    return build


def valid_scores(contract, scores):
    return (
        len(scores) == 4
        and all(
            type(s) in (float, int) and -90 <= s <= 90 and int(s) == s for s in scores
        )
        and sum(scores) == 0
        and (contract != "Redeal" or not any(scores))
    )

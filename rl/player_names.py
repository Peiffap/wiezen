"""Presentation names only. Stored engine IDs and checkpoint hashes stay stable."""

import json
from pathlib import Path

LABELS = {
    "inference": "Rust · bid and card inference",
    "ordered": "Rust · ordered auction evidence v1",
    "ordered_outer_v2": "Auction-weighted rollouts",
    "follow_count": "Rust · follow-suit counts",
    "uniform": "Rust · uniform legal hands",
    "rust_a": "Private rollouts",
    "fixed_shortlist": "Rust · fixed bid shortlist",
    "incumbent_v1": "Rust · early card pruning",
    "incumbent_v2": "Rust · early bid and card pruning",
    "contract_ranks": "Rust · consecutive rank grouping",
    "paired_v1": "Rust · two-trick screening",
    "adaptive_v2": "Rust · two-trick screening with rechecks",
    "observer_puct_v1": "Network-guided search",
    "policy_only": "Network policy only",
}


DESCRIPTIONS = {
    "rust_a": (
        "The engine samples possible deals and plays them forward. Each player sees only "
        "their hand and public information. Earlier bids and passes influence bidding. "
        "Card play uses known cards and legal constraints."
    ),
    "ordered_outer_v2": (
        "The engine scores how likely other players were to choose their bids "
        "and passes on each possible deal. It uses those weights during bidding and card play."
    ),
}


def player_name(mode, checkpoint=None):
    """Show training progress when a numbered checkpoint has run metadata."""
    name = LABELS[mode]
    if not checkpoint or checkpoint == "live":
        return name
    path = Path(checkpoint)
    if not path.stem.isdecimal():
        return name
    try:
        config = json.loads(path.with_name("settings.json").read_text())
        previous = int(config.get("previous_deals", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return f"{name} · {int(path.stem):,} run deals"
    return f"{name} · {previous + int(path.stem):,} deals"

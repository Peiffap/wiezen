"""Persistence and seat mapping for the Streamlit game log."""

import json
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile

import data_paths
import strategy

HISTORY_FILE = data_paths.DATA_DIR / "wiezen_game_history.json"
_save_lock = threading.Lock()


def load_history():
    try:
        history = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(history, list):
        raise ValueError("The game history must be a list of games.")
    return history


def save_history(previous, updated):
    """Keep the original file and session intact if a save fails."""
    data = json.dumps(updated, ensure_ascii=False, indent=2, allow_nan=False)
    with _save_lock:
        if load_history() != previous:
            raise ValueError(
                "The log changed in another session. Reload before saving."
            )
        with NamedTemporaryFile(
            dir=HISTORY_FILE.parent, mode="w", encoding="utf-8", delete=False
        ) as temp:
            path = Path(temp.name)
            try:
                temp.write(data)
                temp.close()
                path.replace(HISTORY_FILE)
            finally:
                path.unlink(missing_ok=True)
    # Keep tuples and integer keys in sync with their JSON representations.
    return json.loads(data)


def player_names(game):
    names = game.get("players") if isinstance(game, dict) else None
    if (
        isinstance(names, list)
        and len(names) == 4
        and all(isinstance(n, str) and n.strip() for n in names)
        and len({n.strip().casefold() for n in names}) == 4
    ):
        return names
    return None


def scoreboard_start(players, dealer):
    """Remember the selected seats and next dealer even before Game 1 is scored."""
    return {"type": "scoreboard_start", "players": players, "dealer": dealer}


def is_scoreboard_start(entry):
    return isinstance(entry, dict) and entry.get("type") == "scoreboard_start"


def _current_games(history):
    for entry in reversed(history):
        if is_scoreboard_start(entry):
            break
        yield entry


def next_table(history):
    numbers = [
        game["game_no"]
        for game in _current_games(history)
        if isinstance(game, dict) and type(game.get("game_no")) is int
    ]
    number = max([0, *numbers]) + 1
    for game in reversed(history):
        names = player_names(game)
        if names and type(game.get("dealer")) is int and game["dealer"] in range(4):
            dealer = game["dealer"]
            return (
                number,
                names,
                dealer if is_scoreboard_start(game) else (dealer + 1) % 4,
            )
    return number, ["You", "Left", "Across", "Right"], 0


def leaderboard(history, players):
    totals = {name.strip().casefold(): 0 for name in players}
    for game in _current_games(history):
        names = player_names(game)
        if not names:
            continue
        for name, points in zip(names, strategy.cumulative_scores([game])):
            key = name.strip().casefold()
            if key in totals:
                totals[key] += points
    return list(totals.values())

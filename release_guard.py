"""Coordinate local UI releases without exporting any session or hand data."""

import os
from contextlib import contextmanager
from pathlib import Path


def _unfinished(state):
    match = state.get("practice_match")
    return bool(
        (match is not None and not match.get("saved"))
        or state.get("phase", "players") not in ("players", "hand")
        or state.get("draft_hand")
        or state.get("hidden_inputs", {}).get("draft_hand")
        or state.get("your_hand")
    )


def render(state, main):
    """Hold a shared lock during a rerun and across reruns with unsaved play."""
    path = os.environ.get("WIEZEN_HAND_GUARD")
    if not path:
        main()
        return True

    import fcntl

    key = "_release_guard"
    if key not in state:
        # Keep the open file in this session. Streamlit also retains it through
        # a temporary disconnect. Session disposal releases its lock.
        lease = Path(path).open("ab")
        try:
            fcntl.flock(lease, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            lease.close()
            return False
        state[key] = lease
    # Interrupted runs (including st.rerun) retain the lock until a complete
    # render confirms both tables are safe, even on the Review page.
    main()
    if not _unfinished(state):
        state.pop(key).close()
    return True


@contextmanager
def between_hands(path):
    """Hold across worker checks and server shutdown to prevent a new deal."""
    import fcntl

    with Path(path).open("rb") as gate:
        try:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


if __name__ == "__main__":
    import sys

    with between_hands(sys.argv[1]) as safe:
        print("between hands" if safe else "busy")
        sys.exit(0 if safe else 1)

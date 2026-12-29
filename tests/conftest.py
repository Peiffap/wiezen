"""Keep app tests independent of the playing table and local worker processes."""

from importlib import import_module

import pytest


@pytest.fixture(autouse=True, scope="module")
def streamlit_dependencies(request):
    if hasattr(request.module, "AppTest"):
        # Streamlit lazily imports the favicon and dataframe stacks in its
        # script thread. A cold environment can spend the entire interaction
        # timeout loading their native libraries. Keep the actual timeout.
        for module in ("PIL.ImageFile", "pandas", "pyarrow"):
            import_module(module)


@pytest.fixture(autouse=True)
def isolate_histories(request, tmp_path, monkeypatch):
    import data_paths
    import practice_review

    monkeypatch.setenv("WIEZEN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(data_paths, "DATA_DIR", tmp_path)
    monkeypatch.setattr(practice_review, "HISTORY", tmp_path / "practice.db")
    if hasattr(request.module, "AppTest"):
        monkeypatch.setattr(practice_review, "engine_build", lambda: "test")
        monkeypatch.setattr(practice_review, "_start", lambda db, path: None)


@pytest.fixture
def review_report():
    """Exercise Rust record validation, worker inputs and the shared export projection."""
    import game_review
    import practice_review
    import rules
    import strategy

    def report(record, *, seconds=0.1):
        # Submit the last play to the same ownership, turn and settlement
        # checks as Assist, even in tests that replace the advice call.
        plays = [tuple(play) for play in record["played_records"]]
        contract, declarer = record["contract"], record["declarer"]
        partner = record.get("partner")
        target = rules.contract_info(record)["target"]
        rules.validate_play(
            record["hand"],
            plays[:-1],
            *plays[-1],
            record["dealer"],
            record.get("turned_card"),
            contract,
            declarer,
            partner,
            record.get("declaration"),
            {int(p): cards for p, cards in record.get("open_hands", {}).items()},
            record.get("exchange"),
            record.get("refused"),
        )
        prefix = strategy.require_native().replay_prefix(
            strategy.codec.records(plays),
            record.get("opening_leader", plays[0][0]),
            record["trump"],
            contract,
            target,
            declarer,
            partner,
            miserie_players=record.get("miserie_players"),
        )
        strategy.score_game(
            contract,
            target,
            prefix["won"],
            declarer,
            partner,
            record.get("miserie_players"),
        )
        view = practice_review.manual_view(record)
        raw = []
        for i, turn in enumerate(practice_review.decisions(view)):
            budget = seconds if turn.card else 1
            entry = dict(rows=practice_review._evaluate(turn, i, budget), seed=i)
            if practice_review.fixed_available(view):
                fixed = practice_review._fixed_turn(view, turn)
                entry.update(
                    fixed=practice_review._evaluate(fixed, i, budget), fixed_seed=i
                )
            raw.append(entry)
        settings = dict(
            fixed_deal=practice_review.fixed_available(view),
            completed_utc="today",
            bid_seconds=1,
            move_seconds=seconds,
        )
        index = practice_review.DecisionIndex(view)
        return dict(record, **game_review.personal_report(view, settings, raw, index))

    return report


@pytest.fixture
def component_click():
    """Submit a real Streamlit v2 trigger through AppTest, including its fragment."""
    import json

    from streamlit.components.v2.bidi_component.main import _make_trigger_id

    def send(app, name, event, value):
        component = next(
            e for e in app.get("bidi_component") if e.proto.component_name == name
        )
        states = app._tree.get_widget_states()
        states.widgets.add(
            id=_make_trigger_id(component.proto.id, "events"),
            json_trigger_value=json.dumps([dict(event=event, value=value)]),
        )
        fragment = next(
            (
                m.delta.fragment_id
                for m in app._last_run_msgs
                if m.delta.new_element.bidi_component.id == component.proto.id
            ),
            "",
        )
        app._run(states, fragment_id=fragment)
        assert not app.exception

    return send


@pytest.fixture
def archive(component_click):
    """Read the actual searchable card data or choose one of its saved IDs."""
    import json

    def cards(app, key=None):
        data = next(
            json.loads(e.proto.json)
            for e in app.get("bidi_component")
            if e.proto.component_name == "wiezen_archive"
        )
        if key is not None:
            component_click(
                app, "wiezen_archive", "select", dict(key=key, token=data["token"])
            )
            assert app.session_state["review_key"] == key
            assert not any(
                e.proto.component_name == "wiezen_archive"
                for e in app.get("bidi_component")
            )
            return
        return data

    return cards


@pytest.fixture
def auction_projections(monkeypatch):
    """Count real public auction projections by prefix length."""
    import strategy

    native = strategy.require_native()
    project = native.auction_view
    lengths = []

    def observe(bids, *args, **kwargs):
        lengths.append(len(bids))
        return project(bids, *args, **kwargs)

    monkeypatch.setattr(native, "auction_view", observe)
    return lengths

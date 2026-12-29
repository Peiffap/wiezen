"""Integrity checks use synthetic ledgers, never the active league or personal logs."""

import json
from types import SimpleNamespace

import pytest

from experiments import duel_report, monitor, position_data, position_report, positions
from rl.measurement import provenance
from rl.rotations import rotations


def match_games():
    for index, seats in enumerate(rotations(0)):
        trace = [[0, 52 if 0 in seats[:2] else 53, 27, 15000001, 7, 1.5]]
        yield dict(
            seed=123,
            board=0,
            rotation=index,
            mask=sum(1 << p for p in seats[:2]),
            scores=[0] * 4,
            contract="Redeal",
            visits=[7, 0, 0, 0],
            seconds=[15, 0, 0, 0],
            workers=1,
            candidate="live",
            reference="live",
            candidate_mode="inference",
            reference_mode="rust_a",
            card_ms=1000,
            bid_ms=15000,
            reference_card_ms=1000,
            reference_bid_ms=15000,
            trace=trace,
        )


def test_paired_diagnostics_count_each_prefix_once_and_keep_zero_redeals(tmp_path):
    games = list(match_games())
    path = tmp_path / "games.jsonl"
    content = (
        "".join(json.dumps(g) + "\n" for g in games).encode() + b'{"unfinished":"\xe2'
    )
    path.write_bytes(content)
    result = duel_report.audit(tmp_path, 102)
    assert path.read_bytes() == content
    assert result["total"] == 0 and result["wdl"] == [0, 1, 0]
    assert len(result["changes"]) == 1
    assert result["changes"][0]["different"] == 4
    assert result["work"][0]["over"] == 2
    assert "probabilities" not in result["work"][0]
    assert "unavailable" in result["points"]
    (tmp_path / "build.json").write_text('{"seed":234}')
    with pytest.raises(ValueError, match="Manifest mismatch"):
        duel_report.audit(tmp_path, 102)


def test_trace_filters_exchanges_counts_forced_cards_and_scores_positive_event():
    game = next(match_games())
    game.update(contract="Miserie", scores=[21, -7, -7, -7], visits=[10, 0, 0, 0])
    game["trace"] += [
        [0, 3, 40, 1200, 0, None],
        [0, 5, 3, 100, 3, 4, "play", 0.75],
        *[[seat, 6 + seat, 1, 0, 0, None] for seat in (1, 2, 3)],
    ]
    rows = duel_report.diagnostics([[game]])["work"]
    play = next(x for x in rows if x["stage"] == "Trick 01" and x["side"] == 0)
    assert play["forced"] == 1 and play["choices"] == 1 and play["actual"] == 21
    assert play["brier"] == 0.0625 and play["gained"] == 1
    game["visits"][0] += 1
    with pytest.raises(ValueError, match="trace totals"):
        list(duel_report.trace_rows(game))


def test_monitor_isolates_failed_inputs_and_tracks_stale_logs(tmp_path, monkeypatch):
    folder = tmp_path / "league" / "bad"
    folder.mkdir(parents=True)
    file = folder / "games.jsonl"
    file.write_bytes(b"bad\n")
    output = tmp_path / "reports"
    output.mkdir()
    args = SimpleNamespace(
        league=folder.parent,
        library=None,
        output=output,
        verify=False,
        watch=False,
        boards=102,
    )
    report = monitor.snapshot(args, {}, {})
    assert "error" in report["jobs"][0]
    assert "Failed audit" in (output / "index.html").read_text()
    assert file.read_bytes() == b"bad\n"
    monkeypatch.setattr(monitor.time, "time", lambda: file.stat().st_mtime + 1400)
    assert monitor.progress(file, 1, 102, 100)["eta"] is None
    assert "stalled" in monitor.progress(file, 1, 102, 100)["status"]
    assert monitor.progress(file, 102, 102, 100)["status"] == "Completed"


def test_validation_is_new_and_does_not_move_legacy_positions():
    original = list(positions.schedule())
    expanded = list(positions.with_validation())
    assert expanded[: len(original)] == original
    assert len(expanded) - len(original) == 600
    assert all(split == "validation" for split, _ in expanded[len(original) :])


def test_corrupt_rows_cannot_enter_review_results():
    case = dict(id=5, phase="bid", legal=[52, 53])
    spec = dict(total=1, workers=1, native="a", engine="review", library="abc", fixed=0)
    row = dict(
        id=5,
        choice=52,
        value=2,
        positive=0.5,
        search_seed=(41 << 56) + 5,
        ms=60000,
        fixed=0,
        elapsed_ms=100,
        wall_ms=100,
        visits=1,
        draws=3,
        full=6,
        actions=[[52, 2, 3], [53, 1, 3]],
        positive_actions=[0.5, 0.2],
        gap_se=[0, 0.2],
    )

    def check(r):
        position_data.validate_rows(
            spec, dict(library="abc", auction="v1"), [case], {5: r}, "review"
        )

    check(row)
    for change in (
        dict(search_seed=5),
        dict(choice=53),
        dict(ms=15000),
        dict(actions=[[53, 2, 3]]),
        dict(gap_se=[]),
        dict(positive=float("nan")),
    ):
        with pytest.raises(ValueError):
            check(row | change)


def test_review_shares_card_estimates_in_legal_order_and_counts_work_once(monkeypatch):
    case = dict(
        id=5, seed=10, prefix=[], observation="private", phase="play", legal=[0, 2, 13]
    )
    row = dict(
        choice=13,
        value=2,
        positive=0.8,
        draws=3,
        full=6,
        grouped=1,
        representatives=[0, 0, 13],
        actions=[[0, 1, 3], [2, 1, 3], [13, 2, 3]],
        positive_actions=[0.6, 0.6, 0.8],
        gap_se=[0.2, 0.2, 0],
    )
    monkeypatch.setattr(positions, "verify", lambda c: None)
    monkeypatch.setattr(
        positions, "native", SimpleNamespace(position_search=lambda *args: row)
    )
    result = positions.search(case, "review", "review", 3)
    board = position_report._review_board(case, result, "Card")
    assert board["options"] == [("♣2", 2, 0.8, 3), ("♥2", 1, 0.6, 3), ("♥4", 1, 0.6, 3)]
    assert board["aliases"] == {"♥4": "♥2"}
    assert position_report._work([result])[3:6] == ("3", "6", "1")
    for change in (
        dict(full=9),
        dict(draws=4),
        dict(grouped=0, full=9),
        dict(actions=[row["actions"][1], row["actions"][0], row["actions"][2]]),
        dict(actions=[[0, 1, 3], [2, 1.1, 3], [13, 2, 3]]),
        dict(positive_actions=[0.6, 0.7, 0.8]),
        dict(gap_se=[0.2, 0.3, 0]),
        dict(representatives=[0, 2, 2]),
        dict(representatives=[2, 2, 13]),
    ):
        with pytest.raises(ValueError):
            position_data.validate_estimates(case, result | change, review=True)
    position_data.validate_estimates(case, dict(result, full=4), review=False)
    with pytest.raises(ValueError, match="card work"):
        position_data.validate_estimates(case, dict(result, full=9), review=False)
    # A numerical tie in an archived ungrouped review implies no shared work.
    old = dict(result, full=9, grouped=0)
    del old["representatives"]
    position_data.validate_estimates(case, old, review=True)
    assert position_report._review_board(case, old, "Card")["aliases"] == {}


def test_auction_description_uses_the_recorded_reference():
    old = provenance(SimpleNamespace())
    new = provenance(
        SimpleNamespace(AUCTION_POLICY="paired_screen_v2", PAIRED_REVIEW=1)
    )
    reference = dict(new, rust_a_auction="vraag_signal_v1")
    assert "Vraag suggests" in position_report.method("rust_a", reference)[1]
    assert "Vraag suggests" not in position_report.method("rust_a", new)[1]
    assert "Vraag suggests" not in position_report.method("ordered", reference)[1]
    assert new["paired_review"] == 1
    assert "rust_a_auction" not in old
    assert "three leading" in position_report.method("rust_a", old)[1]
    assert "up to three survivors" in position_report.method("rust_a", new)[1]
    assert "three leading" in position_report.method("fixed_shortlist", new)[1]
    assert "every legal" in position_report.method("review", new)[1]


def test_grouping_description_uses_recorded_native_capability():
    old = provenance(SimpleNamespace())
    new = provenance(SimpleNamespace(RANK_GROUPING="completed_tricks_v1"))
    signals = provenance(SimpleNamespace(RANK_GROUPING="winning_signals_v2"))
    assert "Winning replies" in position_report.method("rust_a", signals)[1]
    assert "rank_grouping" not in old
    assert "completed tricks" not in position_report.method("rust_a", old)[1]
    assert "completed tricks" in position_report.method("rust_a", new)[1]
    assert "completed tricks" not in position_report.method("contract_ranks", new)[1]


def test_hide_cross_policy_comparison_on_mismatched_builds(tmp_path):
    case = dict(
        id=0, phase="bid", seed=100, legal=[52, 53], split="dev", source="ordinary"
    )
    (tmp_path / "cases.jsonl").write_text(json.dumps(case) + "\n")
    for mode in ("rust_a", "contract_ranks"):
        folder = tmp_path / "runs" / mode
        folder.mkdir(parents=True)
        (folder / "settings.json").write_text(
            json.dumps(dict(name=mode, native=mode, engine=mode))
        )
        row = dict(id=0, choice=52, ms=15000, elapsed_ms=100)
        (folder / "results.jsonl").write_text(json.dumps(row) + "\n")
    page = position_report.render(tmp_path)
    assert "Different native builds" in page
    assert "Change from matched baseline" not in page


def test_fixed_pair_alternates_and_withholds_speed_after_work_mismatch():
    from experiments import fixed_pair

    seen = []

    class Channel:
        def __init__(self, label, visits=15):
            self.label = label
            self.visits = visits

        def send(self, request):
            seen.append((self.label, request))

        def recv(self):
            return dict(
                visits=self.visits,
                choice=52,
                draws=3,
                full=9,
                grouped=0,
                eliminated=1,
                elapsed_ms=2 if self.label == "A" else 1,
            )

    cases = [dict(id=i, phase="bid") for i in [3, 5]]
    channels = {"A": Channel("A"), "B": Channel("B")}
    pairs = list(fixed_pair.compare(channels, cases, 3, 2))
    assert "".join(label for label, _ in seen) == "ABBABAAB"
    assert all(seen[i][1] == seen[i + 1][1] for i in range(0, len(seen), 2))
    assert fixed_pair.summarize(pairs)["phases"]["bid"]["median"] == 2
    channels["B"] = Channel("B", 16)
    mismatch = fixed_pair.summarize(fixed_pair.compare(channels, cases, 3, 2))
    assert mismatch == {"parity": False, "case": 3, "fields": ["visits"]}


def test_fixed_pair_rejects_different_classes_even_with_identical_work():
    from experiments import fixed_pair

    def channel(reps):
        return SimpleNamespace(
            send=lambda _: None,
            recv=lambda: dict(
                choice=0, draws=3, full=6, grouped=1, representatives=reps
            ),
        )

    channels = {"A": channel([0, 0, 3]), "B": channel([0, 2, 2])}
    pairs = fixed_pair.compare(channels, [dict(id=4, phase="play")], 3, 2)
    assert fixed_pair.summarize(pairs) == dict(
        parity=False, case=4, fields=["representatives"]
    )

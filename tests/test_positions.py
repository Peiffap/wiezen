"""Private-position sampling, score units, evidence, and resumable output."""

import json
from collections import Counter

import pytest

from experiments import positions as bench

native = bench.native
compiled = pytest.mark.skipif(
    not hasattr(native, "position_search"), reason="requires the position benchmark"
)


def test_position_players_include_the_research_samplers():
    assert set(bench.ENGINES) == {
        "rust_a",
        "fixed_shortlist",
        "contract_ranks",
        "uniform",
        "inference",
        "follow_count",
        "ordered",
        "stratified",
        "stratified_ranks",
    }


def test_quota_and_split_are_reproducible():
    schedule = list(bench.schedule())
    assert schedule == list(bench.schedule())
    assert Counter(s for s, _ in schedule) == dict(
        dev=2000, holdout=1000, diagnostic=48
    )
    assert (
        Counter(k for _, k in schedule) == bench.BIDS | bench.CARDS | bench.DIAGNOSTICS
    )
    assert sum(k in bench.BIDS for _, k in schedule) == 1000
    assert set(k for _, k in schedule[:25]) == set(bench.BIDS | bench.CARDS)


def test_recover_only_incomplete_tail_and_reject_duplicates(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b'{"id":1}\n{"id":')
    assert bench.history(path) == {1: {"id": 1}}
    assert path.read_bytes() == b'{"id":1}\n'
    path.write_bytes(path.read_bytes() * 2)
    with pytest.raises(ValueError, match="Duplicate"):
        bench.history(path)


def test_confirmation_samples_are_independent_of_players():
    row = dict(id=4, value=2, actions=[[53, 2, 8], [52, 1, 8]], gap_se=[0.0, 0.6])
    assert bench.needs_confirmation(row)
    assert not bench.needs_confirmation(dict(row, gap_se=[0, 0.3]))
    assert bench.needs_confirmation(dict(row, id=10, gap_se=[0, 0.3]))
    assert not bench.needs_confirmation(dict(row, id=10, actions=[]))


@compiled
@pytest.mark.parametrize(
    "scenario",
    [
        "opening",
        "alone",
        "reopened",
        "multi",
        "late",
        "swapped",
        "open",
        "forced_open",
        "exchange",
    ],
)
def test_review_all_actions_in_legal_order_and_validate_observation(scenario):
    for seed in range(1000):
        v = native.position_case(seed, scenario)
        if v:
            break
    assert v
    case = dict(seed=seed, id=19, **dict(zip(bench.FIELDS, v, strict=True)))
    result = bench.search(case, "review", "review", 3)
    assert result["choice"] in case["legal"]
    if scenario in ("exchange", "forced_open"):
        assert not result["actions"] and result["ms"] == 0
        return
    assert result["draws"] == 3 and result["full"] >= 3
    # A late hand can finish entirely by forced replies without a tree.
    if scenario == "opening":
        assert result["visits"] > 0
    assert [a for a, _, _ in result["actions"]] == case["legal"]
    best = case["legal"].index(result["choice"])
    assert result["gap_se"][best] == 0
    assert all(0 <= p <= 1 for p in result["positive_actions"])
    assert result["positive"] == result["positive_actions"][best]
    assert result["value"] == max(x[1] for x in result["actions"])
    if scenario == "alone":
        assert result["actions"][1] == (81, 0.0, 3)
        assert result["positive_actions"][1] == 0
    with pytest.raises(ValueError, match="changed position"):
        native.position_search(seed, v[0], "bad", "review", 100, 1234, 3)


@compiled
def test_driver_resumes_and_detects_changed_inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("RAYON_NUM_THREADS", "1")
    folder = tmp_path / "sample"
    monkeypatch.setattr(
        bench, "schedule", lambda: iter([("dev", "opening"), ("holdout", "late")])
    )
    bench.main(["generate", str(folder)])
    args = ["run", str(folder), "--name", "test", "--fixed", "3"]
    bench.main(args)
    out = folder / "runs/test/results.jsonl"
    original = out.read_text()
    assert len(original.splitlines()) == 1
    assert json.loads(original)["draws"] == 3
    bench.main(args)
    assert out.read_text() == original
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main([*args, "--engine", "contract_ranks"])
    (folder / "cases.jsonl").write_text("")
    with pytest.raises(ValueError, match="library"):
        bench.main(args)


@compiled
def test_extend_keeps_completed_rows_and_rejects_changed_settings(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("RAYON_NUM_THREADS", "1")
    folder = tmp_path / "longer"
    monkeypatch.setattr(
        bench,
        "schedule",
        lambda: iter([("dev", "opening"), ("dev", "late"), ("holdout", "open")]),
    )
    bench.main(["generate", str(folder)])
    args = ["run", str(folder), "--name", "sample", "--workers", "1", "--fixed", "3"]
    bench.main([*args, "--limit", "1"])
    path = folder / "runs/sample/results.jsonl"
    before = path.read_bytes()
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main([*args, "--extend", "--engine", "contract_ranks"])
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main(args)
    bench.main([*args, "--extend"])
    assert path.read_bytes().startswith(before)
    assert list(bench.history(path)) == [0, 1]
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main([*args, "--extend", "--limit", "1"])


@compiled
@pytest.mark.parametrize("engine", ["stratified", "stratified_ranks"])
@pytest.mark.parametrize(
    "scenario", ["opening", "alone", "swapped", "late", "troel", "open"]
)
def test_stratified_search_is_repeatable_and_keeps_actions_legal(engine, scenario):
    for seed in range(1000):
        v = native.position_case(seed, scenario)
        if v:
            break
    assert v

    def run():
        row = native.position_search(seed, v[0], v[-1], engine, 15000, 99211, 16)
        row.pop("elapsed_ms")
        return row

    first = run()
    assert first == run()
    assert first["choice"] in v[2]
    assert 0 < first["draws"] <= 16
    assert 0 <= first["positive"] <= 1
    if scenario == "opening":
        assert first["confirmations"] == 8


@compiled
@pytest.mark.parametrize("engine", ["inference", "uniform", "follow_count", "ordered"])
@pytest.mark.parametrize("scenario", ["reopened", "ordinary_play", "swapped", "open"])
def test_opponent_inference_receives_the_recorded_private_position(engine, scenario):
    for seed in range(300):
        row = native.position_case(seed, scenario)
        if row:
            break
    assert row and row[0]

    def run():
        r = native.position_search(seed, row[0], row[-1], engine, 15000, 77821, 12)
        r.pop("elapsed_ms")
        return r

    a = run()
    assert a == run() and a["choice"] in row[2]
    assert 0 < a["draws"] <= 12
    assert 0 <= a["positive"] <= 1
    with pytest.raises(ValueError):
        native.position_search(seed, [], row[-1], engine, 15000, 77821, 12)


@compiled
@pytest.mark.parametrize(
    "engine", ["inference", "follow_count", "ordered", "rust_a", "review"]
)
def test_overcalled_piccolo_changes_miserie_estimates_with_identical_cards(engine):
    # The first bidder leads the same two of hearts in both histories.
    # The second bidder won the auction and now decides what to discard.
    def estimate(first, engine):
        prefix = [first, 72, 52, 52, 52, 0]
        view = native.position_view(0, prefix)
        assert view[3:6] == ("play", "Miserie", 1)
        result = native.position_search(0, prefix, view[-1], engine, 1000, 5231, 32)
        return view[1:6], (result["value"], result["positive"])

    control = [estimate(first, "uniform") for first in (52, 55)]
    weighted = [estimate(first, engine) for first in (52, 55)]
    assert control[0] == control[1]
    assert weighted[0][0] == weighted[1][0] == control[0][0]
    assert weighted[0][1] != weighted[1][1]


@compiled
@pytest.mark.parametrize(
    "scenario", ["opening", "join", "alone", "early", "late", "forced"]
)
def test_profile_preserves_fixed_work_and_accounts_for_individual_actions(scenario):
    for seed in range(300):
        if view := native.position_case(seed, scenario):
            break
    assert view
    prefix, _, legal, _, _, _, fingerprint = view
    args = seed, prefix, fingerprint, "rust_a", 1_000, 42_000, 20
    normal = native.position_search(*args)
    profile = native.SearchProfile()
    measured = native.position_search(*args, profile=profile)
    for field in normal:
        if field != "elapsed_ms":
            assert normal[field] == measured[field]
    labels, frames = profile.read()
    if len(legal) == 1:
        assert not frames and not labels and not measured["visits"]
        return
    assert len(labels) == len(set(labels)) == len(legal) - (scenario == "alone")
    elapsed, recheck, last = frames[-1]
    assert 0 < sum(row[4] for row in last) <= elapsed <= measured["elapsed_ms"]
    assert sum(row[5] for row in last) <= measured["visits"]
    if recheck:
        first = [frame for frame in frames if not frame[1]][-1][2]
        assert all(row[0] == 10 for row in first)
        assert sum(row[0] > 0 for row in last) <= 4
        assert last[labels.index("Pass")][0] == 10
    else:
        assert all(row[0] == 20 for row in last)
    if measured["choice"] != 81:
        assert last[legal.index(measured["choice"])][2] == pytest.approx(
            measured["value"]
        )
    with pytest.raises(ValueError, match="new profile"):
        native.position_search(*args, profile=profile)


@compiled
@pytest.mark.parametrize(
    "i,offset,scenario,prefix,fingerprint,choice,value,visits",
    [
        (
            0,
            1,
            "ordinary_play",
            [55, 52, 52, 52, 17, 25, 20, 22, 1, 0, 3, 2],
            "da174c99d2afacf3",
            30,
            3.75,
            655_792,
        ),
        (11, 19, "opening", [], "74d7541d4bed4ae9", 52, -1.0, 2_083_224),
    ],
)
def test_archived_deals_and_fixed_draws(
    i, offset, scenario, prefix, fingerprint, choice, value, visits
):
    """Archived bec929d7473b prefixes, with winning_signals_v2 and vraag_signal_v1."""
    seed = (1 << 60) + offset
    view = native.position_view(seed, prefix)
    assert view[-1] == fingerprint
    assert native.position_case(seed, scenario) == view
    result = native.position_search(
        seed, prefix, fingerprint, "signal_only", 15000, (43 << 56) + i, 16
    )
    assert (result["choice"], result["value"], result["visits"]) == (
        choice,
        value,
        visits,
    )


@compiled
@pytest.mark.parametrize("engine", ["rust_a", "review", "contract_ranks"])
def test_one_private_group_uses_every_fixed_draw_and_replays_both_ids(engine):
    assert native.RANK_GROUPING == "winning_signals_v2"
    prefix = [79, 30]
    view = native.position_view(15, prefix)
    assert view[2] == [33, 34]
    row = native.position_search(15, prefix, view[-1], engine, 1, 789, 3)
    assert row["representatives"] == [33, 33]
    assert row["choice"] == 33 and row["grouped"] == 1
    assert row["draws"] == row["full"] == 3
    if engine == "review":
        assert row["actions"] == [(c, row["value"], 3) for c in view[2]]
        assert row["positive_actions"] == [row["positive"]] * 2
        assert row["gap_se"] == [0, 0]
    else:
        assert row["actions"] == []
    assert [native.position_view(15, prefix + [c])[-1] for c in view[2]] == [
        "d07299bcb5602950",
        "9f31e293513bcdd7",
    ]


@compiled
def test_aliases_share_paired_errors_but_never_charge_profile_work():
    prefix = [53, 54, 52, 52]
    view = native.position_view(0, prefix)
    legal = view[2]
    profile = native.SearchProfile()
    row = native.position_search(0, prefix, view[-1], "review", 1, 789, 5, profile)
    labels, frames = profile.read()
    stats = frames[-1][2]
    reps = row["representatives"]
    assert len(legal) == len(labels) == len(stats) == len(reps)
    assert [r[0] for r in row["actions"]] == legal
    assert row["full"] == len(set(reps)) * row["draws"]
    assert row["grouped"] == len(legal) - len(set(reps)) > 0
    assert row["choice"] in reps
    assert any(err > 0 for err in row["gap_se"])
    for i, card in enumerate(legal):
        j = legal.index(reps[i])
        assert row["actions"][i][1:] == row["actions"][j][1:]
        assert row["positive_actions"][i] == row["positive_actions"][j]
        assert row["gap_se"][i] == row["gap_se"][j]
        assert stats[i][:4] == stats[j][:4]
        if card != reps[i]:
            assert stats[i][4:] == (0, 0)


@compiled
def test_adaptive_auction_charges_only_survivors_and_leaves_review_complete():
    seed, prefix = 0, []
    _, _, legal, _, _, _, fingerprint = native.position_view(seed, prefix)

    def run(engine, profile=None, trace=True):
        result = native.position_search(
            seed,
            prefix,
            fingerprint,
            engine,
            1,
            20261228,
            96,
            profile,
            trace_bids=trace,
        )
        result.pop("elapsed_ms")
        return result

    joint = run("rust_a")
    assert joint["full"] == 96 * len(legal)
    assert all(r["screen_n"] == 96 and not r["confirm_n"] for r in joint["bid_trace"])
    profile = native.SearchProfile()
    trial = run("signal_only", profile)
    plain = run("signal_only")
    assert {k: trial[k] for k in plain} == plain
    labels, frames = profile.read()
    assert len(labels) == len(legal) == 27
    first = next(values for _, confirm, values in reversed(frames) if not confirm)
    last = frames[-1]
    trace = trial["bid_trace"]
    assert [r["action"] for r in trace] == legal
    assert sum(r["screen_n"] + r["confirm_n"] for r in trace) == trial["full"]
    assert trial["draws"] == 96
    assert 0 < trial["eliminated"] == sum(r["reason"] == "gap" for r in trace)
    assert min(r["screen_n"] for r in trace) < 48
    for i, row in enumerate(trace):
        assert first[i][0] == row["screen_n"]
        assert (last[2][i][0] if last[1] else 0) == row["confirm_n"]
        if row["reason"] == "gap":
            assert row["action"] not in (52, trial["choice"])
            assert row["gap"] > row["threshold"] and row["screen_ess"] >= 16
            assert row["confirm_n"] == 0 and row["confirm_ev"] is None
        else:
            assert row["screen_n"] == 96 - trial["confirmations"]
            if row["reason"] == "rank":
                assert row["confirm_n"] == 0
            else:
                assert row["confirm_n"] == trial["confirmations"]
    assert sum(bool(r["confirm_n"]) for r in trace) == 4

    assert native.AUCTION_POLICY == "joint_auction_play_v3"
    control = run("fixed_shortlist")
    control_rows = control.pop("bid_trace")
    assert control == run("fixed_shortlist", trace=False)
    assert sum(bool(r["confirm_n"]) for r in control_rows) == 4
    # More than four bids can survive. Only the capped list is confirmed.
    assert sum(r["screen_n"] for r in trace) < sum(r["screen_n"] for r in control_rows)
    review = run("review")
    assert review["full"] == 96 * len(legal)
    assert all(r["screen_n"] == 96 and not r["confirm_n"] for r in review["bid_trace"])
    for row, original in zip(trace, control_rows, strict=True):
        if row["screen_n"] == original["screen_n"]:
            assert row["screen_ev"] == original["screen_ev"]


@compiled
def test_only_pass_gets_deeper_confirmation_and_profile_omits_partner():
    prefix = [74, 52, 52]
    view = native.position_view(0, prefix)
    # Keep the original confirmation fixture on the original proposal weights.
    args = 0, prefix, view[-1], "signal_only", 1, 7134, 96
    row = native.position_search(*args, profile=native.SearchProfile(), trace_bids=True)
    assert row["declaration"] is None
    assert row["choice"] == 52 and row["confirmations"] == 48
    slim, passed = row["bid_trace"]
    assert slim["reason"] == "gap" and slim["confirm_n"] == 0
    assert passed["confirm_n"] == passed["screen_n"] == 48
    assert passed["confirm_ev"] == row["value"]
    assert row["full"] == 96 + slim["screen_n"]

    seed = (87 << 56) + 12
    view = native.position_view(seed, [])
    args = seed, [], view[-1], "rust_a", 1, 922, 2
    assert "declaration" not in native.position_search(*args)
    profile = native.SearchProfile()
    name, caller = native.position_search(*args, profile=profile)["declaration"]
    assert name == "Troel" and caller in range(4)


@compiled
def test_final_leader_uses_each_common_prefix_and_focus_cannot_win_by_recheck():
    view = native.position_view(0, [])
    args = 0, [], view[-1], "signal_only", 1, 20261228, 96
    ordinary = native.position_search(*args, comparisons=True, trace_bids=True)
    assert ordinary["allocation"] == "paired"
    focus = next(r["action"] for r in ordinary["bid_trace"] if r["reason"] == "rank")
    extra = native.position_search(
        *args, comparisons=True, trace_bids=True, focus=focus
    )
    assert (ordinary["choice"], ordinary["value"]) == (extra["choice"], extra["value"])
    i = view[2].index(focus)
    assert extra["bid_trace"][i]["reason"] == "focus"
    assert extra["comparisons"][i]["paired_stage"] == "confirm"
    assert extra["comparisons"][i]["paired_samples"] == extra["full"] - ordinary["full"]
    assert sum(r["reason"] == "confirmed" for r in extra["bid_trace"]) == 4
    for trace, gap in zip(ordinary["bid_trace"], ordinary["comparisons"], strict=True):
        assert gap["paired_samples"] == (trace["confirm_n"] or trace["screen_n"])
        assert gap["paired_stage"] == ("confirm" if trace["confirm_n"] else "screen")
    cut = next(i for i, t in enumerate(ordinary["bid_trace"]) if t["reason"] == "gap")
    gap = ordinary["comparisons"][cut]
    oracle = native.position_search(
        0,
        [],
        view[-1],
        "signal_only_review",
        1,
        20261228,
        gap["paired_samples"],
        comparisons=True,
    )
    assert oracle["allocation"] == "exhaustive"
    winner = view[2].index(ordinary["choice"])
    assert gap["paired_gap"] == pytest.approx(
        oracle["actions"][winner][1] - oracle["actions"][cut][1]
    )
    with pytest.raises(ValueError, match="illegal focus"):
        native.position_search(*args, focus=0)


@compiled
def test_paired_card_cut_matches_replay_at_overlap_and_preserves_equivalence():
    # Frozen synthetic history keeps the test independent of future generators.
    prefix = list(
        map(
            int,
            (
                "52 52 53 52 52 52 80 0 7 2 3 21 23 25 14 10 1 8 9 44 49 39 42 11 4 "
                "46 6 26 27 38 29 24 16 17 18 34 37 32 31 51 28 43 47 40 22 45 50 12 5 19 41"
            ).split(),
        )
    )
    view = native.position_view(2, prefix)
    args = 2, prefix, view[-1]
    row = native.position_search(*args, "rust_a", 1, 20261228, 160, focus=36)
    best, other = row["actions"]
    gap = row["comparisons"][1]
    assert row["choice"] == best[0] == 20
    assert 0 < gap["paired_samples"] == other[2] < best[2] == 160
    assert gap["paired_stage"] == "play" and not gap["contender"]
    assert row["full"] == best[2] + other[2]
    oracle = native.position_search(*args, "review", 1, 20261228, other[2])
    assert gap["paired_gap"] == pytest.approx(oracle["value"] - other[1])
    assert gap["paired_gap"] != pytest.approx(best[1] - other[1])
    assert gap["paired_se"] == pytest.approx(oracle["gap_se"][1])
    prefix = [79, 30]
    v = native.position_view(15, prefix)
    row = native.position_search(15, prefix, v[-1], "rust_a", 1, 789, 3, focus=34)
    a, b = row["comparisons"]
    assert a == b and a["paired_gap"] == a["paired_se"] == 0
    assert a["paired_samples"] == row["full"] == 3


@compiled
@pytest.mark.parametrize(
    "seed,prefix",
    [(1152921504606847399, []), (0, [53]), (0, [74, 52, 52]), ((87 << 56) + 12, [])],
)
def test_bounded_private_replies_preserve_every_fixed_bid_price(seed, prefix):
    view = native.position_view(seed, prefix)

    def run(engine):
        row = native.position_search(
            seed,
            prefix,
            view[-1],
            engine,
            1,
            3170534137668829394,
            24,
            comparisons=True,
            trace_bids=True,
        )
        row.pop("elapsed_ms")
        return row.pop("visits"), row

    control, exact = run("rust_a")
    visits, bounded = run("bounded_replies")
    assert bounded == exact
    assert visits <= control
    if not prefix and view[-1] == "8807f87a4c8bddc1":
        assert visits < control


@compiled
@pytest.mark.parametrize("prefix", [[], [53], [53, 54, 52, 52]])
def test_ordered_allocation_and_opening_vraag_difference(prefix):
    _, _, legal, *_, fingerprint = native.position_view(0, prefix)

    def run(engine):
        row = native.position_search(
            0, prefix, fingerprint, engine, 1, 501, 16, comparisons=True
        )
        row.pop("elapsed_ms")
        return row

    for policy, control in [
        ("ordered", "signal_only"),
        ("ordered_review", "signal_only_review"),
    ]:
        result = run(policy)
        assert result.pop("policy") == native.ORDERED_AUCTION == "ordered_outer_v2"
        assert [r[0] for r in result["actions"]] == legal
        assert len(result["comparisons"]) == len(legal)
        assert result["allocation"] == (
            "paired" if policy == "ordered" else "exhaustive"
        )
        if not prefix:
            # No previous bids to price. On this fixture both models keep
            # the same finalists. Only the opening Vraag forecasts differ.
            reference = run(control)
            assert result["visits"] < reference["visits"]
            assert result["choice"] == reference["choice"] == 52
            assert [
                left[0]
                for left, right in zip(
                    result["actions"], reference["actions"], strict=True
                )
                if left != right
            ] == [53]
        if policy == "ordered_review":
            assert {r[2] for r in result["actions"]} == {16}
            assert result["full"] == 16 * (len(legal) - result["grouped"])


@compiled
def test_ordered_position_identity_is_explicit(tmp_path, monkeypatch):
    monkeypatch.setenv("RAYON_NUM_THREADS", "1")
    monkeypatch.setattr(bench, "schedule", lambda: iter([("dev", "opening")]))
    folder = tmp_path / "ordered"
    bench.main(["generate", str(folder)])
    args = [
        "run",
        str(folder),
        "--engine",
        "ordered",
        "--fixed",
        "2",
        "--name",
        "candidate",
    ]
    bench.main(args)
    run = folder / "runs" / "candidate"
    spec = json.loads((run / "settings.json").read_text())
    row = json.loads((run / "results.jsonl").read_text())
    assert (
        spec["engine"]
        == row["policy"]
        == spec["build"]["ordered_auction"]
        == "ordered_outer_v2"
    )
    assert spec["native"] == spec["build"]["native"]
    monkeypatch.setattr(native, "ORDERED_AUCTION", "ordered_outer_v1")
    with pytest.raises(SystemExit, match="Rebuild"):
        bench.main(args)

import pytest

from experiments.mechanism.panel import designs, parse, position, search
from experiments.mechanism.scoring import count_score, payoff, sensitivity


def test_teacher_and_selection_seed_domains():
    records = list(designs(0, 1, 2))
    assert len(records) == 6
    assert len({r["token"] for r in records}) == 2
    assert records[0]["token"] == records[1]["token"] == records[2]["token"]
    assert records[0]["token"] != records[3]["token"]
    cases = [dict(r, turn=2, prefix=[52, 53]) for r in records]
    assert len({search(c, "A", "select", 96, 9).split()[4] for c in cases}) == 1
    assert position(cases[0], 0) != position(cases[0], 1)
    assert (
        len(
            {
                search(cases[0], "B", "select", 96, w).split()[4]
                for w in (4, 5, 6, 7, 8, 9, 10)
            }
        )
        == 7
    )


def test_preserve_first_voluntary_and_after_void_only_once():
    rows = """observer 0 2 3 19 - -
step 0 0 Auction a 0 2 10 53 99 192 0 Auction 53,52 2 0 0 0 0
step 0 1 Auction b 2 2 11 54 99 192 0 Auction 54,52 2 0 0 0 0
step 0 2 Play c 2 2 12 6 80 12 0 C 6,7 1 0 0 0 0
step 0 3 Play d 2 2 16 0 80 12 4 C 0,7 2 1 0 0 0
end 0 Done C"""
    req = [dict(next(designs(0, 1, 1)), bid=10, play=12)]
    _, cases = parse(rows, req)
    assert [c["stages"] for c in cases] == [["later"], ["first", "void"]]
    assert cases[-1]["prefix"] == [53, 54, 6]
    with pytest.raises(ValueError):
        parse(rows.split("end")[0], req)
    with pytest.raises(ValueError):
        parse(rows.replace("6,7", "8,7"), req)


def test_ranked_probability_score():
    assert count_score(["0:0.25", "1:0.5", "2:0.25"], 1, 2) == dict(
        rps=0.125, error=0.0
    )
    with pytest.raises(ValueError):
        count_score(["1:1"], 1, 1)


def test_cross_stream_price_can_reverse_apparent_sensitivity():
    rows = [
        dict(
            rep=k,
            alternate=j,
            reps={"0": 0, "1": 1},
            choice=j ^ k,
            values={str(j ^ k): 1, str(1 - (j ^ k)): 0},
        )
        for j in (0, 1)
        for k in (0, 1)
    ]
    assert sensitivity(rows) == dict(transfer=-1, changed=1, noise=1, sensitive=False)


def test_price_both_frozen_choices_including_agreements():
    choices = [
        dict(rep=k, arm=a, choice=int(k == 0 and a == "B"), visits=40, n=8, pricing=1)
        for k in (0, 1)
        for a in "AB"
    ]
    reviews = [
        dict(rep=k, values={"0": 3, "1": k}, reps={"0": 0, "1": 1}) for k in (0, 1)
    ]
    output = payoff(choices, reviews)
    assert output["gain"] == -1.25 and output["flips"] == 0.5
    with pytest.raises(ValueError):
        payoff(choices, reviews[:1])


def test_conditional_cross_prediction_excludes_test_world_and_preserves_no_support():
    from experiments.mechanism.signal import conditional, hand_signal

    cases = []
    for i, channel in enumerate([0, 0, 1, 1]):
        cases.append(
            dict(
                cluster=1,
                world=i,
                actor=0,
                context="same",
                prefix=[channel],
                legal=[5, 6],
                values=[{"5": channel, "6": 0}] * 2,
                facts={1: {"T": channel, "H": channel}},
            )
        )
    assert conditional(cases)["squared_error_reduction"]["mean"] == pytest.approx(4 / 9)
    assert hand_signal(cases)["T"]["mean"] == pytest.approx(4 / 9)
    assert conditional(cases[:2])["n"] == 0
    assert hand_signal(cases[::2])["n"] == 0


def test_alternate_must_match_every_select_field(tmp_path, monkeypatch):
    from experiments.mechanism import runner

    path = tmp_path / "bank.out"
    monkeypatch.setattr(runner, "job", lambda *args: path)
    rows = [f"case {i} Auction v\ndecision {i // 2} 123" for i in range(4)]
    path.write_text("\n".join(rows))
    assert runner.invariance(tmp_path, tmp_path, [dict(stages=["later"])]) == 2
    path.write_text("\n".join(rows).replace("123", "122", 1))
    with pytest.raises(ValueError, match="Hidden redraw"):
        runner.invariance(tmp_path, tmp_path, [dict(stages=["later"])])


def test_zero_visit_cases_have_no_matching_denominator():
    from experiments.mechanism.runner import effort

    assert effort(0, 35000) == effort(145, 0) == effort(0, 0) == 96
    assert effort(75, 100) == 72
    with pytest.raises(ValueError):
        effort(-1, 15)
    choices = [
        dict(rep=k, arm=a, choice=0, visits=0 if a == "A" else 300, n=96, pricing=1)
        for k in (0, 1)
        for a in "AB"
    ]
    reviews = [dict(rep=k, values={"0": 3}, reps={"0": 0}) for k in (0, 1)]
    assert payoff(choices, reviews)["ratio"] is None


def test_report_preserves_control_coverage_and_no_ratio():
    from experiments.mechanism.panel import GENERATORS
    from experiments.mechanism.report import render, summarize

    games = [
        dict(generator=a, cluster=256, world=1, contract="C", stages=["later"])
        for a in GENERATORS
    ]
    result = dict(
        gain=0,
        worst=0,
        flips=0,
        va=0,
        vb=12,
        ratio=None,
        pricing=12,
        sweeps=96,
        repeat_A=0,
        repeat_B=0,
    )
    forecast = dict(log=-1, brier=0.5, T=2, H=3, ess=64)
    rows = [
        dict(
            **g,
            actor=0,
            observation="one",
            turn=2,
            context="same",
            prefix=[52, 52],
            facts={0: {"T": 3, "H": 4}},
            choices=[],
            scores={"A": forecast, "B": forecast, "U": forecast},
            sensitivity=dict(changed=0, noise=0, transfer=0, sensitive=False),
            outcome=result,
        )
        for g in games
    ]
    out = summarize(games, rows)
    assert out["stages"]["later"]["strong"]["matched_5"]["n"] == 0
    assert "1 / 1" in render(out)
    with pytest.raises(ValueError):
        summarize(games[:2], rows)


def test_snapshot_does_not_read_raw_decisions(tmp_path):
    import json

    from experiments.mechanism.progress import overview

    (tmp_path / "probe.json").write_text(json.dumps(dict(revision="id", sha="abc")))
    panel = tmp_path / "pilot"
    folder = panel / "choices"
    folder.mkdir(parents=True)
    (panel / "requests.jsonl").touch()
    (folder / "bank.in").write_text("one\ntwo")
    (folder / "bank.out").write_text("secret")
    overview(tmp_path, "Started", "A & B")
    text = (tmp_path / "index.html").read_text()
    assert "secret" not in text and "A &amp; B" in text
    assert "0 / 8" in text and "<td>2</td>" in text


def test_physical_aliases_never_count_as_choice_changes():
    choices = [
        dict(rep=k, arm=a, choice=4 + (k ^ (a == "B")), visits=24, n=8, pricing=1)
        for k in (0, 1)
        for a in "AB"
    ]
    reviews = [
        dict(rep=k, values={"4": 2, "5": 2}, reps={"4": 4, "5": 4}) for k in range(2)
    ]
    data = payoff(choices, reviews)
    assert data["flips"] == data["repeat_A"] == data["repeat_B"] == data["gain"] == 0
    alt = [
        dict(r, alternate=j, choice=4 + (j ^ r["rep"])) for j in (0, 1) for r in reviews
    ]
    result = sensitivity(alt)
    assert result["changed"] == result["noise"] == result["transfer"] == 0

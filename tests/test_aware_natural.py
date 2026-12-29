import pytest

from experiments.aware_study.panel import LAYOUTS, panel, requests, teacher, trajectory
from experiments.aware_study.run import verify
from experiments.ordered_study.files import put
from rl.measurement import digest


def test_disjoint_deals_and_reserved_streams():
    a, b, c = [
        set(r[0] for r in teacher(i, k, 0)) for i, k in enumerate(("G0", "G1", "G2"))
    ]
    assert len(a | b | c) == 24
    assert len(LAYOUTS) == 9
    for name in LAYOUTS:
        assert c == {r[0] for r in teacher(2, name, 1)}
    seeds = [r[1] for rep in range(2) for r in teacher(2, "A", rep)]
    assert len({seed + i for seed in seeds for i in range(256)}) == 256 * 16
    with pytest.raises(ValueError):
        list(teacher(1, "G2", 0))


def test_matched_review_and_forecast_streams_separate():
    views = {(i, "52"): None for i in range(8)}
    cases = [s.split() for s in requests(views, 2)]
    reviews = [s.split() for s in requests(views, 2, True)]
    assert len({v for c in cases + reviews for v in c[2:4]}) == 64
    assert all(c[-2:] == ["128", "4"] for c in reviews)
    with pytest.raises(ValueError):
        list(requests(views, 1, True))


def test_trajectory_reconciles_every_visit_arm_and_forced_step():
    data = """step 0 0 Auction a 2 2 100 53 5 8 0 Auction 53,52 2 G0 7.5
step 0 1 Auction b 3 2 101 54 7 8 0 Auction 54,52 2 G1 6
step 0 2 Play c 1 1 - 4 0 0 0 C 4 1 - -
end 0 lead C 12
done 1 8"""
    rows = [(9, 100, "A", "A", "G0", "G1")]
    games = trajectory(data, rows, 20)
    assert list(panel(games, True)) == [(9, "53")]
    assert len(panel(games, False)) == 2
    for broken in (
        data.replace("G0", "A"),
        data.replace("101 ", "100 "),
        data.replace("C 12", "C 11"),
        data[:-1],
    ):
        with pytest.raises(ValueError):
            trajectory(broken, rows, 20)


def test_sealed_fit_is_checked_before_reuse(tmp_path):
    p = tmp_path / "fit0"
    p.mkdir()
    f = p / "G0.out"
    f.write_text("test")
    put(p / "complete.json", dict(sha="binary", files={f.name: digest(f)}))
    verify(tmp_path, "fit0", "binary")
    f.write_text("changed")
    with pytest.raises(ValueError, match="Changed"):
        verify(tmp_path, "fit0", "binary")


def test_rates_count_forced_leads_and_include_all_redeals():
    from experiments.aware_study.summary import rates

    data = []
    for layout in LAYOUTS:
        for rep in (0, 1):
            for i in range(8):
                steps = [
                    dict(phase="Auction", action="52", menu=["52", "53"], groups=2)
                ]
                if rep:
                    steps.append(
                        dict(phase="Play", action="4", menu=["4", "5"], groups=1)
                    )
                data.append(
                    dict(
                        deal=i,
                        rep=rep,
                        steps=steps,
                        visits=4,
                        layout=layout,
                        status="lead" if rep else "redeal",
                    )
                )
    out = rates(data)
    assert out["G2"]["n"] == 8 and out["G2"]["mean"] == [0.5, 0, 0, 0, 0, 0.5, 4]
    with pytest.raises(ValueError):
        rates(data[:-1])


def test_generation_drift_counts_only_displaced_returns():
    from experiments.aware_study.summary import drift

    view = dict(
        deal="1",
        prefix="52",
        view="v",
        actor="1",
        prices={"53": -1, "52": 1},
        proxies={4: {"p": {"53": 0.3, "52": 0.7}}},
    )
    choices = {
        k: [dict(view, choice=v)]
        for k, v in zip(("G0", "G1", "G2"), ("52", "53", "52"), strict=True)
    }
    assert drift(choices)["mean"] == [1, 1, 1, 0, 0]
    choices["G1"][0]["choice"] = "52"
    assert drift(choices)["mean"] == [0, 0, 0, 0, 0]


def test_review_ranking_is_independent_of_legal_order():
    from experiments.aware_study.run import legal_menu

    row = dict(prices={"52": 2, "53": -1}, proxies={4: {"p": {"53": 0.3, "52": 0.7}}})
    assert legal_menu(row) == ("53", "52")
    row["prices"] = {"53": 1, "52": -3}
    assert legal_menu(row) == ("53", "52")
    del row["prices"]["52"]
    with pytest.raises(ValueError, match="Missing review"):
        legal_menu(row)

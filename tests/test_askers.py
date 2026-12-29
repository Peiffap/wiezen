import pytest

from experiments.mechanism.askers import openings, redraws, screen, support


def test_consecutive_openings_and_fixed_asker():
    jobs = screen()
    assert len(jobs) == 32
    text = "".join(
        f"step {i} 0 Auction aa 2 2 {r.split()[1]} {52 if i % 2 else 53} 45 192 0 Auction 53,52 2\nend {i} Auction\n"
        for i, r in enumerate(jobs)
    )
    selected, visits = openings(text, jobs)
    assert len(selected) == 16 and visits == 32 * 45
    draws = list(redraws(selected, jobs))
    assert [r["cluster"] for r in draws] == [0] * 4 + [2] * 4 + [4] * 4 + [6] * 4
    assert len({r["play"] for r in draws}) == len({r["token"] for r in draws}) == 16
    assert len({r["bid"] for r in draws}) == 4
    assert all("@2@" in r["token"] for r in draws)
    with pytest.raises(ValueError):
        openings(text.replace("192", "12", 1), jobs)


def test_support_keeps_displaced_and_declined():
    def game(contract, choice):
        return dict(
            cluster=1,
            contract=contract,
            steps=[dict(phase="bid", legal=[54, 52], choice=choice)],
            stages=["first"],
            visits=8,
        )

    games = [
        game("Redeal", 52),
        game("Piccolo", 54),
        game("Vraag_+_meegaan", 54),
        game("Vraag_+_meegaan", 54),
    ]
    assert support(games) == dict(
        games=4,
        exits={"Redeal": 1, "Piccolo": 1, "Vraag_+_meegaan": 2},
        opportunities=4,
        joins=3,
        standing=2,
        askers=1,
        voluntary=2,
        visits=32,
    )
    assert support([])["standing"] == 0


def test_worlds_repeat_only_first_choice_seed():
    from experiments.mechanism.asker_panel import offer_input, requests, screens
    from experiments.mechanism.panel import search_seed

    jobs = list(requests(dict.fromkeys(range(50))))
    assert len(screens()) == 64 and len(jobs) == 192
    assert len({r["opening"] for r in jobs}) == 32
    assert len({r["bid"] for r in jobs} | {r["play"] for r in jobs}) == 384
    cases = [dict(r, turn=2, prefix=[53, 52]) for r in jobs]
    assert (
        len({search_seed(c, w) for c in cases for w in range(6, 13)}) == len(cases) * 7
    )
    assert (
        len({offer_input(c, k).split()[5] for c in cases for k in range(3)})
        == len(cases) * 3
    )
    assert len(list(requests({7: None}))) == 6


def test_pre_action_history_and_first_eligible_card():
    from experiments.mechanism.asker_panel import views

    game = dict(cluster=2, world=1, token="1@5@2", opening=12, observer=0)

    def step(t, actor, choice, legal, groups, phase="bid"):
        return dict(
            turn=t,
            actor=actor,
            choice=choice,
            phase=phase,
            legal=legal,
            groups=groups,
            contract="Vraag + meegaan" if phase == "play" else "Auction",
        )

    game["steps"] = [
        step(0, 0, 53, [53, 52], 2),
        step(1, 1, 54, [54, 52], 2),
        step(2, 2, 52, [52], 1),
        step(3, 3, 52, [52], 1),
    ]
    for i in range(4):
        game["steps"].append(step(4 + i, i, i, [i], 1, "play"))
    game["steps"].append(step(8, 0, 4, [4, 5], 2, "play"))
    offers, roles, choices = views([game])
    assert [c["prefix"] for c in offers] == [[53]]
    assert [c["stages"] for c in roles] == [["turn"], ["first"]]
    assert choices == roles[1:]
    assert choices[0]["prefix"] == [53, 54, 52, 52, 0, 1, 2, 3]


def test_only_opposite_labels_in_same_prefix_and_other_hands_rank():
    from experiments.mechanism.asker_report import calibration

    def make(i, prior, p, joined):
        return dict(
            cluster=i,
            prefix=prior,
            legal=[54, 52],
            p=p,
            ps=[p] * 3,
            margin=0,
            ms=[0] * 3,
            joined=joined,
        )

    offers = [
        make(1, [53], 0.6, 1),
        make(1, [53], 0.7, 0),
        make(2, [53], 0.4, 0),
        make(3, [53, 52], 0.9, 1),
    ]
    results = calibration(offers)
    assert results["rank"]["probability_margin"] == [1, 0.5]
    assert results["rank"]["comparisons"] == results["rank"]["pairs"] == 1
    assert results["unsupported"] == 1
    assert [r["base"] for r in offers] == [0.25, 0.25, 0.5, 0.5]
    assert results["p_sd"]["mean"] == 0 and results["joined"]["mean"] == 0.5
    assert calibration([]) is None


def test_native_prices_must_match_action_and_actor():
    from experiments.mechanism.asker_checks import volunteer

    c = dict(actor=1, phase="bid", observation="abc", legal=[54, 52])
    rows = [
        r.split()
        for r in (
            "case 0 Auction abc",
            "price 1 54 2 .7",
            "price 1 52 1 .3",
            "volunteer 1 .7 1",
        )
    ]
    assert volunteer(c, rows) == (0.7, 1)
    rows[-1][-1] = "-1"
    with pytest.raises(ValueError, match="Inconsistent"):
        volunteer(c, rows)
    rows[-1][1] = "0"
    with pytest.raises(ValueError, match="Missing volunteer"):
        volunteer(c, rows)


def test_histogram_bias_and_trial_counts():
    from experiments.mechanism.asker_report import role_errors

    def pred():
        return dict(
            asker=2,
            volunteer=1,
            p=0.75,
            visits=300,
            ess=50,
            hist={2: [0] * 4 + [1] + [0] * 9, 1: [0] * 3 + [1] + [0] * 10},
        )

    pair = dict(A=pred(), B=pred())
    label = dict(asker=2, volunteer=1, won=[3, 4, 3, 3], made=0)
    out = role_errors(
        dict(id="1", cluster=1, stages=["turn"], forecasts=[pair, pair]), label
    )
    assert out["A"]["volunteer_bias"] == -1
    assert out["B"]["asker_bias"] == 1
    assert out["B"]["asker_rps"] == 1 and out["B"]["volunteer_rps"] == 1
    assert out["A"]["brier"] == 0.75**2


def test_screen_required_before_labels(tmp_path):
    from experiments.mechanism.asker_checks import folders

    with pytest.raises(ValueError, match="Missing screen"):
        folders(tmp_path)
    assert not list(tmp_path.iterdir())


def test_rank_unsupported_without_another_opener():
    from experiments.mechanism.asker_report import discrimination

    offers = [
        dict(cluster=1, joined=j, prefix=[53], legal=[54, 52], p=0.5, margin=0)
        for j in (0, 1)
    ]
    assert discrimination(offers) is None


def test_replay_labels_use_native_settlement():
    import strategy
    from experiments.mechanism.asker_report import actual

    pytest.importorskip("wiezen_core._wiezen_core")
    strategy.require_native()
    games = [
        dict(cluster=2, world=i, observer=0, contract="Vraag_+_meegaan")
        for i in range(2)
    ]
    report = actual(games, "actual 0 joined 0 1 4 3 3 3\nactual 1 joined 0 2 4 3 4 2\n")
    assert report[2, 0]["made"] == 0 and report[2, 1]["made"] == 1
    with pytest.raises(ValueError):
        actual(games[:1], "actual 0 joined 1 0 4 3 3 3")

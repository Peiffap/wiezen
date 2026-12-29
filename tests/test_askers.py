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

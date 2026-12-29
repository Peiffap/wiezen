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

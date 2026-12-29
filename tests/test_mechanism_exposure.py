"""Support accounting on frozen observations, with no simulation."""

from experiments.mechanism.exposure import distribution


def test_overlapping_stages_preserve_clusters_and_repeat_counts():
    games = [dict(steps=[dict(phase="play", played=0, groups=n)]) for n in (1, 3)]

    def first(flips, visits):
        return dict(
            stages=["first", "void"],
            played=0,
            cluster=270,
            outcome=dict(vb=visits, pricing=1, flips=flips),
            scores=dict(A=dict(zeros=1), B=dict(zeros=0), observer="volunteer"),
            sensitivity=dict(sensitive=bool(flips)),
        )

    result = distribution(games, [first(0.5, 2), first(1, 6)])
    assert result["forced"] == 1
    assert result["observer_leads"] == 2
    stage = result["first"]
    assert stage == result["void"]
    assert stage["n"] == 2 and stage["changed_repeats"] == 3
    assert stage["changed_clusters"] == [270]
    assert stage["roles"]["volunteer"] == dict(views=2, clusters=1)
    assert stage["roles"]["asker"] == dict(views=0, clusters=0)
    assert stage["zero_support"] == dict(A=2, B=0)
    assert stage["pricing"] == 0.25
    assert result["alone"]["n"] == 0 and result["alone"]["pricing"] is None

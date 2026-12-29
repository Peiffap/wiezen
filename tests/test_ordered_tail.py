from collections import Counter

from experiments.ordered_study.tail import plan, report


def test_repeated_streams_and_independent_reviews():
    jobs = list(plan())
    assert len(set(jobs)) == 82
    assert jobs[-2:] == [("B", k, 512, "review") for k in (0, 1)]
    assert Counter(n for _, _, n, m in jobs if m == "select") == {
        100: 32,
        96: 32,
        400: 8,
        384: 8,
    }
    stat = dict(n=48, ess=39.5, value=-1)
    rows = [
        dict(
            arm=a,
            n=n,
            choice=52 if k else 72,
            actions={52: {0: stat, 1: stat}, 72: {0: stat}},
            visits=1,
        )
        for a, k, n, m in jobs[:-2]
    ]
    reviews = [
        dict(actions={52: {0: dict(value=1)}, 72: {0: dict(value=y)}})
        for y in (-7, -11)
    ]
    groups = report(rows, reviews)
    assert groups[0]["mean_loss_to_pass"] == 10 / 32
    assert groups[1]["survived"] == {52: 8, 72: 0}
    assert groups[0]["allocation"][72][0]["ess"] == 39.5
    assert len(groups[1]["allocation"][52]) == 2

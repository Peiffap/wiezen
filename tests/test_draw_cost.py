from experiments.mechanism.draw_cost import components, selected, summarize


def test_retain_all_exposed_views_and_separate_stages():
    assert selected(dict(generator="strong", stages=["first", "void"]))
    assert selected(dict(generator="shallow", stages=["first"]))
    assert not selected(dict(generator="strong", stages=["first"]))
    assert not selected(dict(generator="public", stages=["void"]))


def test_opposing_changes_reconcile_on_both_seeds_including_aliases():
    choices = {
        (k, a): dict(
            draws=96 if a == "A" else 60, choice=c, visits=500, cost={"outer": [12]}
        )
        for k, selected_ids in enumerate(((3, 4, 7), (3, 2, 4)))
        for a, c in zip("ANB", selected_ids, strict=True)
    }
    review = [
        dict(
            rep=k,
            reps={"2": 2, "3": 2, "4": 4, "7": 7},
            values={"2": 2, "3": 2, "4": 0, "7": 4 + k},
        )
        for k in range(2)
    ]
    result = components(choices, review)
    assert result["count"]["gains"] == [-2, 0]
    assert result["count"]["flips"] == 0.5
    assert result["evidence"]["gains"] == [4.5, -2]
    assert result["total"]["gains"] == [2.5, -2]
    s = summarize([dict(cluster=10, **result)])
    assert s["reduced"] == 1 and s["total"]["gain"]["mean"] == 0.25

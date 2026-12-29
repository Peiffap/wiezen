import pytest

from experiments.ordered_study.depth import save, search
from experiments.ordered_study.depth_report import paired, summarize


def test_effort_changes_worlds_and_budget_only():
    root = dict(id="view", seed=35, prefix=[52, 53])
    a, b = [search(root, 1, n, e, 0xD9A1).split() for n, e in ((96, 4), (67, 16))]
    assert [i for i in range(len(a)) if a[i] != b[i]] == [3, 6]
    assert a[7] == b[7] == "2"
    assert a[-3:] == b[-3:] == ["4", "0", "0"]
    assert a[4] != search(root, 1, 96, 4, 0xD9A0).split()[4]


def test_lock_allocated_work_before_decisions(tmp_path):
    p = tmp_path / "allocation.jsonl"
    save(p, [dict(id="one", count=48)])
    save(p, [dict(id="one", count=48)])
    with pytest.raises(ValueError, match="Changed allocation"):
        save(p, [dict(id="one", count=49)])


def test_paired_search_ratio_and_deal_uncertainty():
    def records(seed):
        rows = {}
        for policy in ("four", "sixteen", "fixed"):
            for i in range(2):
                new = policy == "sixteen"
                gain = float(i * 2 * seed) if new else 0
                price = dict(prices=[0, gain * 2], loss=2 - gain)
                rows[i, policy] = dict(
                    seed=seed,
                    played=0,
                    contract="Auction",
                    visits=110 if new else 100,
                    pricing=40,
                    full=12,
                    n=72 if new else 96,
                    ess=36,
                    final_n=48,
                    choice=55 if new and i else 52,
                    bank=dict(ess=60, log=-1.0 + i),
                    A=price,
                    B=price,
                )
        return rows

    groups = {("natural", "later", str(k)): records(k) for k in (1, 2)}
    groups["natural", "alone", "extra"] = records(1)
    summary = summarize(list(paired(groups, "sixteen")))
    assert summary["roots"] == 3 and summary["deals"] == 2
    assert summary["pooled_interval"] == dict(mean=1.1, low=1.1, high=1.1)
    assert summary["change"]["mean"] == 0.5
    assert summary["diff_flip"]["mean"] == 1
    assert summary["gain_A"]["mean"] == 1.5
    assert summary["gain_B"]["low"] == 1
    assert summary["a_log_var"]["mean"] == 0.5
    del groups["natural", "alone", "extra"][1, "sixteen"]
    with pytest.raises(ValueError, match="Missing depth"):
        list(paired(groups, "sixteen"))

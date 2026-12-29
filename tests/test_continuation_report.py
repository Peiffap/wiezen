import json
from math import log

import pytest

from experiments.mechanism import continuation_report as cr


def case(cluster, y, turn=1):
    streams = []
    for p in (0.25, 0.5, 0.75):
        menus = {arm: {52: 0.5, 54: 0.5} for arm in cr.ARMS}
        menus["A-continue"] = {52: 1 - p, 54: p}
        streams.append(
            dict(
                menus=menus,
                visits=dict(A=4, U=3, shadow=5, extra_in_shadow=1, proxy=1),
                mechanism={
                    a: dict(
                        ess=16, displaced=0, changed=0, seat_delta=0, gain=0, loss=0
                    )
                    for a in "AU"
                },
            )
        )
    return dict(
        cluster=cluster,
        turn=turn,
        choice=y,
        labels=[52, 52, 54],
        legal=[52, 54],
        prefix=[53],
        streams=streams,
    )


def test_separate_single_streams_and_independent_labels():
    c = case(2, 54)
    a = cr.by_offer(c, False)
    assert a["A-continue"]["brier"] == pytest.approx((0.25**2 + 0.5**2 + 0.75**2) / 3)
    assert a["A-stand"]["brier"] == 0.25
    assert a["A-stand"]["full"] == pytest.approx(log(2))
    c["streams"][0]["menus"]["A-continue"] = {52: 0.9, 54: 0.1}
    fresh = cr.by_offer(c, True)["A-continue"]
    assert fresh["brier"] == pytest.approx(
        sum((p - y) ** 2 for p in (0.1, 0.5, 0.75) for y in (0, 0, 1)) / 9
    )


def test_hand_weighting_and_tail():
    cases = [case(0, 52), case(0, 52, 2), case(2, 54)]
    for s in cases[-1]["streams"]:
        s["menus"]["A-continue"] = {52: 0.95, 54: 0.05}
    s = cr.summarize(
        [dict(actions=[53], retained=True, end="Play", exchanges=0)] * 3,
        cases,
        [dict(name="stage", spent=22)],
    )
    assert s["original"]["rate"]["mean"] == 0.5
    assert s["original"]["offers"][0]["cluster"] == 2
    expected = [(0.25**2 + 0.5**2 + 0.75**2) / 3 - 0.25, 0.95**2 - 0.25]
    d = s["original"]["contrasts"]["A-continue minus A-stand"]["brier"]
    assert d["mean"] == pytest.approx(sum(expected) / 2)
    assert d["leave_one"] == pytest.approx(expected)
    assert s["fresh"]["joins"] == 3
    assert s["visits"]["shadow"]["total"] == 45
    json.dumps(s, allow_nan=False)
    assert "Deal 2, turn 1" in "\n".join(cr.table(s))


def test_all_unchanged_and_zero_support():
    assert "unavailable" in "\n".join(cr.table(cr.summarize([], [], [])))
    c = case(3, 52)
    for stream in c["streams"]:
        stream["menus"]["A-continue"] = stream["menus"]["A-stand"]
    s = cr.compare([c], False)
    assert s["rank"] is None
    assert s["offers"][0]["delta"] == 0


def test_reject_pilot_before_any_scores(tmp_path):
    p = tmp_path / "freeze.json"
    p.write_text(
        json.dumps(
            dict(
                design=dict(
                    base=0xDCC0, deals=16, limit=8, repeats=1, cap=4_000_000_000
                )
            )
        )
    )
    t = tmp_path / "complete.json"
    t.write_text("{}")
    with pytest.raises(ValueError, match="pilot"):
        cr.report(tmp_path, tmp_path, cr.digest(p), cr.digest(t), tmp_path / "dest")
    assert not (tmp_path / "dest").exists()


def test_reconcile_weights_and_extra_work():
    c = dict(actor=0, legal=[52, 54], phase="bid", observation="abc")
    block = [
        r.split()
        for r in [
            "case 0 Auction abc",
            "continuation 0 16 20 18 25 5 1 1 15 1",
            "join 0 1 0 0 0 -2 1 5",
            *[f"join {i} 1 1 1 1 2 2 0" for i in range(1, 16)],
            *[
                f"forecast {arm} {mode} 16 {action} {0 if action == 52 else (1.75 if mode == 'continue' else 1.9375)} 0.5"
                for arm in "AU"
                for mode in ("continue", "stand")
                for action in (52, 54)
            ],
        ]
    ]
    result = cr.paired(c, block)
    assert result["mechanism"]["A"]["seat_delta"] == -3 / 16
    assert result["mechanism"]["U"]["displaced"] == 1 / 16
    block[2][2] = "5"
    with pytest.raises(ValueError, match="effective"):
        cr.paired(c, block)

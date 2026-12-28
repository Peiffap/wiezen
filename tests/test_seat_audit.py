import pytest

from experiments.seat_audit import metrics, parse


def rows():
    for seat in (0, 1):
        for stream in (0, 1):
            action = seat * stream
            yield (
                f"seatrow play 0 42 Troel {stream} {seat} {action} 100 8 64 "
                f"{2 + seat} 3 0 {stream * 4} {action * 2} {action * -1}"
            )


def test_pair_fixed_margin_and_actor_points_by_deal():
    (game,) = parse("\n".join(rows()), counts=(0, 1)).values()
    assert metrics(game[0, 0], game[0, 1]) == (0, 4, 8, 0, 0, 0)
    assert metrics(game[1, 0], game[1, 1]) == (1, 4, 8, 1, -0.5, 0.25)


def test_require_aligned_replies_and_identical_work_schedule():
    data = list(rows())
    with pytest.raises(ValueError, match="Incomplete"):
        parse("\n".join(data[:-1]), (0, 1))
    with pytest.raises(ValueError, match="Incomplete"):
        parse("\n".join(data).replace("64", "32", 1), (0, 1))
    with pytest.raises(ValueError, match="Misaligned"):
        parse("\n".join(data).replace("64 3 3", "64 2 3"), (0, 1))
    with pytest.raises(ValueError, match="Inconsistent"):
        parse("\n".join(data).replace("0 4 0 0", "0 4 1 0"), (0, 1))

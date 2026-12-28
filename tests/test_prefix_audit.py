import pytest

from experiments.prefix_audit import MODES, paired, parse


def rows():
    for tag in [131, 137]:
        for stream in range(2):
            for i, mode in enumerate(MODES):
                action = 1 if i and not stream else 0
                yield (
                    f"audit {tag} 0 {tag << 56} 15 Troel 2 0.1 {stream} {mode} "
                    f"{action} {4 * action} {-2 * action} 13 3 11 0 999"
                )


def test_prefix_comparison_keeps_both_streams_with_the_deal():
    games = parse("\n".join(rows()), size=1)
    assert paired(games, "prefix", "inference", "review") == [2, 2]
    assert paired(games, "prefix", "inference", "hindsight") == [-1, -1]
    assert paired(games, "online", "prefix", "review") == [0, 0]


def test_prefix_comparison_rejects_unpaired_data():
    data = list(rows())
    with pytest.raises(ValueError, match="Repeated"):
        parse("\n".join(data + data), size=1)
    with pytest.raises(ValueError, match="incomplete"):
        parse("\n".join(data[:-1]), size=1)
    data[-1] = data[-1].replace("13 3 11", "10 3 11")
    with pytest.raises(ValueError, match="root"):
        parse("\n".join(data), size=1)

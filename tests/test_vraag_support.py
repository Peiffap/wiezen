"""Small hand-written wire records. No probe, search, or game fixture."""

import pytest

from experiments.vraag_support import completed

REQUEST = (1, 100, 200, 4, 4, 8)
TEST = "test table::ordered_fixtures::support::vraag_support ... "
SUMMARY = "test result: ok. 1 passed; 0 failed; 0 ignored"
LOG = TEST + "charged 17 0\nok\n" + SUMMARY + "\n"
ROWS = """deal 0 1 3 19 - - 53 100 200 4 4 8
step 0 0 Auction 000000000000abcd 0 3 100 52 7 4 0 Auction 79,53,52 3 0 0 0 0
support 0 0 0 000000000000000a 0 200
work 0 0 D 100 52 3 1 7 10 1 1 4 2 3 0 0 0 0 12 1111111111111111
work 0 0 E 200 53 4 0 0 0 0 0 0 0 0 0 0 0 0 0 2222222222222222
step 0 1 Auction 000000000000abce 1 3 101 79 6 4 0 Auction 79,53,52 3 0 0 0 0
support 0 1 1 000000000000000b 1 201
work 0 1 D 101 79 3 1 6 10 1 1 4 2 3 0 0 0 0 12 3333333333333333
work 0 1 E 201 52 4 0 4 6 0 0 0 0 0 1 2 3 2 8 4444444444444444
end 0 Play Solo_slim 2 13 4
"""
SKIP = """deal 1 2 0 12 Troel 2 53 300 400 4 4 8
step 1 0 Auction 000000000000abcd 1 1 - 52 0 0 0 Auction 52 1 0 0 0 0
support 1 0 0 000000000000000d - 400
skip 1 0 D
skip 1 0 E
end 1 Done Redeal 0 0 0
"""
SECOND = (2, 300, 400, 4, 4, 8)


def test_paired_non_asks_zero_visit_call_and_skipped_tail():
    a, b = completed([REQUEST, SECOND], ROWS + SKIP, LOG, cap=17, returncode=0)
    assert a["visits"] == {"D": 13, "E": 4}
    assert [s["choice"] for s in a["steps"]] == [52, 79]
    assert [s["E"]["choice"] for s in a["steps"]] == [53, 52]
    assert a["steps"][0]["E"]["visits"] == 0
    assert a["steps"][1]["menu"] == (79, 53, 52)
    assert b["steps"][0]["E"] is b["steps"][0]["D"] is None
    separate = "charged 17 1\n" + TEST + "ok\n" + SUMMARY + "\n"
    assert completed([REQUEST], ROWS, separate, cap=18, returncode=0) == [a]


@pytest.mark.parametrize(
    ("old", "bad"),
    [
        ("deal 0 1", "deal 0 2"),
        (" - - 53", " - - 54"),
        ("step 0 1", "step 0 2"),
        ("79,53,52", "79,53,53"),
        (" 101 79 6", " 101 53 6"),
        ("E 200 53", "E 200 54"),
        ("E 200 53", "E 100 53"),
        ("E 201 52 4", "E 201 52 3"),
        ("D 100 52 3 1 7", "D 100 52 3 1 8"),
        ("support 0 1 1", "support 0 1 2"),
        ("b 1 201", "b 0 201"),
        ("b 1 201", "b 1 202"),
        ("1 4 2 3", "1 4 8 3"),
        ("1 4 2 3", "0 4 2 3"),
        ("1 4 2 3", "1 13 2 3"),
        ("1 4 2 3", "1 4 2 11"),
        ("end 0 Play", "end 0 Auction"),
        ("2 13 4", "2 14 3"),
        ("2 13 4", "1 13 4"),
        ("2222222222222222", "0"),
        ("work 0 0 E", "skip 0 0 E"),
    ],
)
def test_corrupt_rows(old, bad):
    assert old in ROWS
    with pytest.raises(ValueError):
        completed([REQUEST], ROWS.replace(old, bad, 1), LOG, cap=17, returncode=0)


@pytest.mark.parametrize(
    "log",
    [
        LOG + "charged 17 0\n",
        LOG.replace("17 0", "16 1"),
        LOG.replace(TEST, ""),
        LOG.replace("charged", "missing"),
        LOG.replace(SUMMARY, ""),
        LOG + 'Error: "stopped 0 1 E 4 17 1 overrun"\n',
    ],
)
def test_only_completed_charge(log):
    with pytest.raises(ValueError):
        completed([REQUEST], ROWS, log, cap=17, returncode=0)


def test_reject_incomplete_or_extra_and_overlapping_unused_slots():
    for output in (ROWS[:-1], ROWS.split("end")[0], ROWS + SKIP):
        with pytest.raises(ValueError):
            completed([REQUEST], output, LOG, cap=17, returncode=0)
    with pytest.raises(ValueError, match="overlap"):
        completed(
            [REQUEST, (2, 107, 400, 4, 4, 8)], ROWS + SKIP, LOG, cap=17, returncode=0
        )
    with pytest.raises(ValueError, match="budget"):
        completed([REQUEST], ROWS, LOG, cap=13, returncode=0)
    with pytest.raises(ValueError, match="Incomplete"):
        completed([REQUEST], ROWS, LOG, cap=17, returncode=1)


def test_paid_alone_and_skip_without_recycling_a_key():
    rows = ROWS.replace(
        "end 0 Play Solo_slim 2 13 4",
        """step 0 2 Alone 000000000000aaaa 0 2 102 81 3 4 0 Auction 80,81 2 0 0 0 0
support 0 2 0 000000000000000a - 202
work 0 2 D 102 81 4 0 3 1 0 0 0 0 0 0 0 0 0 1 5555555555555555
skip 0 2 E
end 0 Done Redeal 2 16 4""",
    )
    # These are wire-only tokens. Legality of the transition belongs to Rust.
    log = LOG.replace("17 0", "20 0")
    (game,) = completed([REQUEST], rows, log, cap=20, returncode=0)
    assert game["steps"][-1]["E"] is None
    for altered in (
        rows.replace("a - 202", "b - 202"),
        rows.replace("skip 0 2 E", "skip 0 2 D"),
        rows.replace("80,81", "79,81"),
    ):
        with pytest.raises(ValueError):
            completed([REQUEST], altered, log, cap=20, returncode=0)

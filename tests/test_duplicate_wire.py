"""Invented trace rows for the parser. Legality and execution stay in Rust."""

from io import StringIO

import pytest

from experiments.duplicate_wire import TEST, completed, validate

LOW = (6, 20, 16, 4, 3, 6, 12, 9)
HIGH = (6, 20, 32, 8, 3, 6, 12, 9)
LOG = f"test {TEST} ... charged 40 0\nok\ntest result: ok. 1 passed; 0 failed;\n"


def example(i=0, request=LOW):
    _, _, bids, cards, *masks = request
    half = bids // 2
    lines = [f"board {i} {' '.join(map(str, request))} 2 7 - - ordered_outer_v2 rust_a"]
    for r, mask in enumerate(masks):
        key = f"{i} {r}"
        player = "ordered_outer_v2" if r in (0, 3) else "rust_a"
        choice = 53 if r in (0, 3) else 52
        score = "3 -1 -1 -1" if choice == 53 else "-1 1 1 -1"
        lines.extend(
            [
                f"game {key} {mask}",
                f"step {key} 0 auction 0 2 {choice} 5 0.1 0.5",
                f"call {key} 0 {player} 77 0123456789abcdef 53,52 {choice} {half} {half}",
                f"step {key} 1 exchange 0 40 82 2 - -",
                f"call {key} 1 {player} 78 0123456789abcdee {','.join(map(str, range(39)))},82 82 0 0",
                f"step {key} 2 play 0 2 34 3 -0.5 0.25",
                f"call {key} 2 {player} 79 0123456789abcded 33,34 33 {cards} 0",
                f"step {key} 3 play 1 1 5 0 - -",
                f"step {key} 4 play 2 1 6 0 - -",
                f"step {key} 5 play 3 1 7 0 - -",
                f"end {key} Solo {score} 10 0 0 0",
                f"seat {key} 0 1 5 {half} {half} {2 * bids} 1 3 {cards} 1 {cards} 0",
            ]
        )
        for p in (1, 2, 3):
            lines.append(f"seat {key} {p} 0 0 0 0 0 0 0 0 0 0 0")
    lines.append(f"total {i} 40 {40 * (i + 1)}")
    return "\n".join(lines) + "\n"


def read(text, requests=(LOW,), log=LOG, cap=40, rc=0):
    return completed(requests, StringIO(text), log, cap=cap, returncode=rc)


def test_paired_tiers_exact_charge_and_candidate_orientation():
    receipt = LOG.replace("40 0", "80 0")
    rows = read(example() + example(1, HIGH), (LOW, HIGH), receipt, 80)
    for k in (LOW[:1] + LOW[2:4], HIGH[:1] + HIGH[2:4]):
        # Candidate totals by mask are +2,+2,0,+2.
        assert rows[k] == dict(seed=20, visits=40, gap=1.5)


def test_all_six_native_orders_and_no_subset_renumbering():
    orders = [
        (3, 6, 12, 9),
        (3, 10, 12, 5),
        (5, 6, 10, 9),
        (5, 12, 10, 3),
        (9, 10, 6, 5),
        (9, 12, 6, 3),
    ]
    requests = [(12 + b, 100 + b, 2, 1, *order) for b, order in enumerate(orders)]
    validate(requests)
    validate([requests[5], requests[2]])
    for wrong in [
        (17, 105, 2, 1, *orders[0]),
        LOW,
        (6, 21, *HIGH[2:]),
        (12, 20, *HIGH[2:]),
    ]:
        with pytest.raises(ValueError):
            validate([LOW, wrong])


@pytest.mark.parametrize(
    ("old", "bad"),
    [
        ("6 20 16", "6 21 16"),
        ("game 0 1 6", "game 0 1 9"),
        ("call 0 1 0 rust_a", "call 0 1 0 ordered_outer_v2"),
        ("53,52 53", "53,52 54"),
        ("53,52 53", "52,53 53"),
        ("3 -1 -1 -1", "2 -1 -1 0"),
        ("89abcdef", "89abcde1"),
        ("53,52 53", "53,53 53"),
        (" 77 0123", " 78 0123"),
        ("0123456789abcdee", "!"),
        ("53 8 8", "53 7 9"),
        ("33 4 0", "33 3 1"),
        ("exchange 0 40 82 2", "exchange 0 40 82 0"),
        ("play 1 1 5 0", "play 1 1 5 1"),
        (" 0.25", " nan"),
        ("play 0 2 34", "play 0 2 35"),
        ("3 -1 -1 -1", "2 -1 -1 -1"),
        ("Solo 3", "Redeal 3"),
        ("10 0 0 0", "8 2 0 0"),
        ("1 5 8 8 32", "1 5 9 7 32"),
        ("1 3 4 1 4 0", "1 3 4 2 4 0"),
        ("40 40", "40 39"),
    ],
)
def test_bad_row(old, bad):
    assert old in example()
    with pytest.raises(ValueError):
        read(example().replace(old, bad, 1))


def test_exact_completion_required():
    for text in (example()[:-1], example() + "extra\n", example().split("seat 0 3")[0]):
        with pytest.raises(ValueError):
            read(text)
    with pytest.raises(ValueError, match="budget"):
        read(example(), cap=39)
    with pytest.raises(ValueError):
        read(example(), log=LOG + "charged 40 0\n")
    with pytest.raises(ValueError):
        read(example(), rc=1)
    with pytest.raises(ValueError):
        read(example(), log=LOG.replace("40 0", "39 1"))


def test_redeal_forced_zero_still_counts():
    text = "board 0 6 20 16 4 3 6 12 9 2 7 - - ordered_outer_v2 rust_a\n"
    for r, mask in enumerate(LOW[4:]):
        text += f"game 0 {r} {mask}\nstep 0 {r} 0 auction 0 1 52 0 - -\nend 0 {r} Redeal 0 0 0 0 0 0 0 0\n"
        for p in range(4):
            text += f"seat 0 {r} {p} " + "0 " * 10 + "0\n"
    result = read(text + "total 0 0 0\n", log=LOG.replace("40 0", "0 40"))
    assert result[6, 16, 4]["gap"] == 0


def test_progress_handles_partial_replaced_and_truncated_files(tmp_path):
    from experiments.duplicate_progress import Progress

    raw = tmp_path / "out"
    index = tmp_path / "index.html"
    progress = Progress(raw, [LOW], 40)
    progress.update()
    assert "Waiting" in index.read_text()
    raw.write_text(example().split("game 0 1")[0][:-1])
    progress.update()
    assert progress.games == 0 and progress.used == 10
    with raw.open("a") as out:
        out.write("\n")
    progress.update()
    progress.update()
    assert progress.games == 1 and progress.used == 10
    raw.write_text("board ")
    progress.update()
    assert progress.games == progress.used == 0
    raw.write_text(example())
    progress.update()
    assert "Pending audit" in index.read_text()
    replacement = tmp_path / "new"
    replacement.write_text(
        example().replace("0.25", "0.1", 1) + "stopped 0 0 0 0 77 41 41 1 overrun\n"
    )
    replacement.replace(raw)
    progress.update()
    assert "Stopped" in index.read_text() and progress.used == 41
    with pytest.raises(ValueError):
        progress.finish("", 1)
    assert "Failed" in index.read_text()


def test_index_requires_independent_audit(tmp_path):
    from experiments.duplicate_progress import Progress

    raw = tmp_path / "out"
    progress = Progress(raw, [LOW], 40)
    raw.write_text(example())
    progress.update()
    raw.write_text(example().replace("53,52", "53,53", 1))
    with pytest.raises(ValueError):
        progress.finish(LOG, 0)
    raw.write_text(example())
    assert progress.finish(LOG, 0) == read(example())
    assert "Verified" in (tmp_path / "index.html").read_text()


def test_joint_reuse_and_tier_rollover():
    with pytest.raises(ValueError, match="Repeated paid key"):
        read(example().replace(" 79 01", " 78 01"))
    receipt = LOG.replace("40 0", "80 0")
    for wrong in (" 2 7 - -", " 77 0123", " 53,52 "):
        bad = {" 2 7 - -": " 1 7 - -", " 77 0123": " 70 0123", " 53,52 ": " 52,53 "}[
            wrong
        ]
        with pytest.raises(ValueError):
            read(
                example() + example(1, HIGH).replace(wrong, bad),
                (LOW, HIGH),
                receipt,
                80,
            )

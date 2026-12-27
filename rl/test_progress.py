"""Protect the benchmark recommendation when combining separate batches."""

import json

import progress
import pytest
from evaluate import rotations


def board(seed, order=0, clock=100):
    for i, seats in enumerate(rotations(order)):
        yield (
            json.dumps(
                dict(
                    reference="live",
                    reference_mode="rust_a",
                    candidate_mode="observer_puct_v1",
                    candidate="0016384.safetensors",
                    simulations=0,
                    card_ms=100,
                    bid_ms=2500,
                    reference_card_ms=clock,
                    reference_bid_ms=25 * clock,
                    board=order,
                    seed=seed,
                    rotation=i,
                    mask=sum(1 << p for p in seats[:2]),
                    scores=[5 if p in seats[:2] else -5 for p in range(4)],
                    contract="Piccolo",
                )
            )
            + "\n"
        )


def test_append_separate_batches_and_split_by_clock(tmp_path):
    (tmp_path / "settings.json").write_text(
        json.dumps(dict(search="observer_puct_v1", parameters=71060, simulations=24))
    )
    (tmp_path / "training.jsonl").write_text(
        '{"games":2,"decisions":12,"seconds":0.5,"contracts":{"Redeal":1,"Troel":1}}\n'
    )
    (tmp_path / "first.jsonl").write_text("".join(board(1)))
    (tmp_path / "second.jsonl").write_text("".join(board(2)) + next(board(3)) + '{"see')
    (tmp_path / "tougher.jsonl").write_text("".join(board(1, clock=250)))
    assert [gaps for _, _, gaps, _, _ in progress.matches(tmp_path)] == [[10, 10], [10]]
    page = progress.render(tmp_path, True)
    assert 'http-equiv="refresh"' in page and "16,384 run deals" in page
    assert page.count("Against Rust A") == 2 and "250 ms per card" in page
    assert "50.0% redeals" in page
    (tmp_path / "repeat.jsonl").write_text("".join(board(1)))
    with pytest.raises(ValueError, match="Duplicate rotation"):
        list(progress.matches(tmp_path))


def test_only_balanced_seating_can_recommend_a_challenger(tmp_path):
    (tmp_path / "settings.json").write_text('{"search":"observer_puct_v1"}')
    (tmp_path / "training.jsonl").touch()
    path = tmp_path / "match.jsonl"
    path.write_text("".join(line for i in range(60) for line in board(i)))
    page = progress.render(tmp_path)
    assert "unbalanced" in page and "Add a longer" not in page
    path.write_text("".join(line for i in range(60) for line in board(i, i)))
    assert "Add a longer" in progress.render(tmp_path)

"""Cancellation crosses the real Python / Rayon boundary on both advice paths."""

import time
from concurrent.futures import CancelledError, ThreadPoolExecutor

import pytest

import strategy

native = pytest.mark.skipif(
    strategy._rust_core is None, reason="Native extension required"
)


def auction(**options):
    return strategy.auction_tree_advice(
        strategy.DECK[:13], turned_card="D7", time_budget=30, **options
    )


def cards(**options):
    return strategy.recommend(
        strategy.DECK[::4],
        [],
        [],
        [],
        [0] * 4,
        0,
        0,
        "H",
        {},
        time_budget_seconds=30,
        **options,
    )


def test_stale_extension_rejects_token_creation(monkeypatch):
    monkeypatch.setattr(strategy, "require_native", lambda: object())
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.search_cancel_token()


@native
@pytest.mark.parametrize("search", [auction, cards])
def test_cancel_before_start_and_after_completed_sweeps(search):
    token = strategy.search_cancel_token()
    profile = strategy.require_native().SearchProfile()
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(search, cancel=token, profile=profile)
        # Read real progress from Python while the native search is detached.
        # Wait for a complete sweep so an erroneous partial return is observable.
        deadline = time.monotonic() + 5
        try:
            while (
                not profile.read()[1]
                and not future.done()
                and time.monotonic() < deadline
            ):
                time.sleep(0.005)
            assert profile.read()[1] and not future.done()
        finally:
            token.cancel()
        with pytest.raises(CancelledError):
            future.result(timeout=2)
    assert token.cancelled()
    token.cancel()
    with pytest.raises(strategy.SearchCancelled):
        search(cancel=token)


@native
def test_parallel_requests_cancel_independently():
    first = strategy.search_cancel_token()
    second = strategy.search_cancel_token()
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(auction, cancel=first)
        b = pool.submit(cards, cancel=second)
        try:
            time.sleep(0.1)
            assert a.running() and b.running()
            first.cancel()
            with pytest.raises(CancelledError):
                a.result(timeout=2)
            assert b.running() and not second.cancelled()
        finally:
            first.cancel()
            second.cancel()
        with pytest.raises(CancelledError):
            b.result(timeout=2)
    # Subsequent ordinary requests reuse Rayon workers.
    assert strategy.auction_tree_advice(
        strategy.DECK[:13], turned_card="D7", time_budget=0.25
    )


@native
def test_cancelled_forced_discard_cannot_publish_an_exact_answer():
    records = [
        (p, strategy.SUITS[p] + r) for r in strategy.RANKS for p in (1, 2, 3, 0)
    ][:-1]
    args = (
        ["HA"],
        [c for _, c in records],
        records,
        records[-3:],
        [0, 12, 0, 0],
        0,
        1,
        None,
        {},
    )
    token = strategy.search_cancel_token()
    options = dict(
        contract="Miserie", declarer=1, dealer=0, turned_card="HA", cancel=token
    )
    (row,) = strategy.recommend(*args, **options)
    assert row["card"] == "HA" and row["exact"]
    token.cancel()
    with pytest.raises(CancelledError):
        strategy.recommend(*args, **options)

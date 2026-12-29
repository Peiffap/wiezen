import pytest

from experiments.mechanism.dashboard import check_exposure, compact, render
from experiments.mechanism.panel import designs


def test_a_partial_or_duplicate_batch_cannot_emit_a_decision_dashboard():
    panel = list(designs(256, 16, 8))
    check_exposure(panel)
    with pytest.raises(ValueError, match="four ordinary"):
        check_exposure(panel[:-1])
    with pytest.raises(ValueError, match="four ordinary"):
        check_exposure(panel[:-1] + panel[:1])


def test_synthetic_cases_display_both_review_streams_and_exclude_labels():
    c = dict(
        phase="bid",
        id="case",
        generator="strong",
        actor=0,
        stages=["later"],
        played=0,
        groups=2,
        prefix=[53, 52],
        contract="</script>",
        legal=[54, 52],
        choices=[dict(choice=52)],
        values=[{"54": -2, "52": 1}, {"54": 0, "52": 2}],
        scores={a: {} for a in "ABU"},
        facts={"private": "secret"},
        token="token-secret",
        outcome={},
        sensitivity={},
    )
    row = compact(c)
    assert row["seat"] == 1 and row["history"] == ["Vraag", "Pass"]
    assert row["alternatives"][1]["reviews"] == [1, 2]
    page = render({}, [c])
    assert "secret" not in page and page.count("</script>") == 1

import json

import pytest

from experiments.position_report import compare, render


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def case(i, **kwargs):
    return (
        dict(
            id=i,
            seed=100 + i,
            phase="bid",
            source="ordinary",
            split="dev",
            legal=[0, 1],
            observation="private-fingerprint",
        )
        | kwargs
    )


def result(i, choice):
    return dict(
        id=i, choice=choice, ms=100, elapsed_ms=120, visits=240, draws=36, full=12
    )


def review(i, choice=0):
    return dict(
        id=i,
        choice=choice,
        ms=500,
        elapsed_ms=480,
        visits=960,
        actions=[[0, 1.5, 50], [1, 0.5, 50]],
    )


def test_review_only_and_interrupted_tail(tmp_path):
    assert "0 cases" in render(tmp_path)
    write(tmp_path / "cases.jsonl", [case(1), case(2)])
    path = tmp_path / "reviews.jsonl"
    write(path, [review(1)])
    with path.open("ab") as stream:
        stream.write(b'{"id":2,"note":"\xe2')
    html = render(tmp_path)
    assert 'http-equiv="refresh"' in html
    assert 'aria-label="Deep review" value="1" max="2"' in html
    assert "Sample pending" in html
    assert "private-fingerprint" not in html
    assert "Search work and timing" in html
    assert "Against deeper review" not in html
    with path.open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError):
        render(tmp_path)


def test_missing_values_are_unresolved_and_baselines_paired():
    cases = [case(i) for i in range(4)]
    reviews = {0: review(0), 1: review(1), 2: review(2, 1)}
    reviews[1]["actions"].pop()
    run = {i: result(i, 1) for i in range(4)}
    assert compare(cases, reviews, run) == (
        2,
        2,
        "-0.50 [-1.48, +0.48]",
        "1/2 (50%)",
        "1/3 (33%)",
    )
    previous = {0: result(0, 0), 3: result(3, 0)}
    assert compare(cases, reviews, run, previous) == (
        1,
        1,
        "-1.00 [—]",
        "1/1 (100%)",
        "0/2 (0%)",
    )
    cases[2]["seed"] = cases[0]["seed"]
    assert compare(cases, reviews, run)[2] == "-0.50 [—]"


def test_live_report_separates_groups_confirms_and_escapes(tmp_path):
    cases = [
        case(0),
        case(1, phase="play", split="holdout", source="constructed"),
        case(2, phase="exchange", source="diagnostic", split="diagnostic"),
        case(3, phase="alone"),
        case(4, phase="play", legal=[0]),
    ]
    write(tmp_path / "cases.jsonl", cases)
    write(tmp_path / "reviews.jsonl", [review(i) for i in range(5)])
    write(tmp_path / "confirmations.jsonl", [review(0, 1)])
    for i, name in enumerate(["First", "Second <script>"]):
        run = tmp_path / "runs" / str(i)
        run.mkdir(parents=True)
        (run / "settings.json").write_text(json.dumps({"name": name}))
        write(run / "results.jsonl", [result(k, i if k != 4 else 0) for k in range(5)])
    html = render(tmp_path)
    assert "Development · Ordinary deals" in html
    assert "Holdout · Constructed cases" in html
    assert "Diagnostics · Diagnostic cases" in html
    assert "Review vs confirmation" in html and "Change from matched baseline" in html
    assert "Second &lt;script&gt;" in html and "Second <script>" not in html
    assert "Unjoined Vraag" in html and "Forced card" in html and "Exchange" in html
    assert "2,000</td><td>300</td><td>100" in html
    assert (
        "Forced card"
        not in html.split("Against deeper review")[1].split("</section>")[0]
    )


def test_performance_and_bias_use_matched_cases_and_workload(tmp_path):
    write(tmp_path / "cases.jsonl", [case(1, legal=[52, 53]), case(2, legal=[52, 53])])
    write(
        tmp_path / "reviews.jsonl",
        [
            dict(
                review(1, 52),
                value=3.0,
                actions=[[53, 2.95, 80], [52, 3.0, 80]],
                effective=70,
                positive=0.8,
                gap_se=[0.1, 0],
                positive_actions=[0.4, 0.8],
                wall_ms=490,
                draws=80,
                full=160,
            )
        ],
    )
    for i, name in enumerate(["Fixed", "Base", "New"]):
        run = tmp_path / "runs" / str(i)
        run.mkdir(parents=True)
        (run / "settings.json").write_text(
            json.dumps(dict(name=name, split="dev", limit=1, fixed=i == 0))
        )
        write(
            run / "results.jsonl",
            [
                dict(
                    result(1, 53),
                    value=4,
                    positive=0.6,
                    wall_ms=140,
                    fixed=16 if i == 0 else 0,
                    ms=0 if i == 0 else 100,
                    visits=240 if i != 2 else 480,
                )
            ],
        )
    html = render(tmp_path)
    assert 'aria-label="New" value="1" max="1"' in html
    assert "480 visits · 36 draws" in html
    assert "16 draws</td><td>120.00</td><td>140.00" in html
    assert "Vraag 1" in html
    assert "+4.00</td><td>+2.95</td><td>+3.00</td><td>+1.05" in html
    assert "60.0%</td><td>40.0%</td><td>80.0%</td><td>100%</td><td>100%" in html
    paired = html.split("Matched work · player ÷ comparison")[1].split("Decision time")[
        0
    ]
    assert "Fixed" not in paired
    assert "New</td><td>Base" in paired and "2.00×" in paired


def test_frequency_counts_opportunities_once_per_level(tmp_path):
    legal = [52, 56, 57, 60, 65, 68, 74, 78, 79]
    write(tmp_path / "cases.jsonl", [case(1, legal=legal + [54]), case(2, legal=legal)])
    write(tmp_path / "reviews.jsonl", [review(1, 54), review(2, 78)])
    (tmp_path / "confirmations.json").write_text('{"total":1}')
    (tmp_path / "confirmations.jsonl").write_text(json.dumps(review(1, 54)))
    html = render(tmp_path)
    assert 'aria-label="Confirmation" value="0" max="1"' in html
    assert "Join 1/1 (100%)" in html
    assert "Solo 1/2 (50%)" in html and "Solo slim 0/2 (0%)" in html
    assert all(f"Abondance {level} 0/2 (0%)" in html for level in range(9, 13))


def test_choice_bias_uses_same_cases_and_distinguishes_builds(tmp_path):
    write(tmp_path / "cases.jsonl", [case(i, legal=[52, 53]) for i in range(3)])
    write(tmp_path / "reviews.jsonl", [review(0, 52), review(1, 53)])
    for name in ("typed", "adapter"):
        run = tmp_path / "runs" / name
        run.mkdir(parents=True)
        (run / "settings.json").write_text(
            json.dumps({"name": "Full", "engine": "rust_a"})
        )
        write(run / "results.jsonl", [result(0, 53), result(2, 52)])
    html = render(tmp_path)
    matched = html.split("Choices on the same positions")[1].split("Choice patterns")[0]
    assert "Full · typed" in matched and "Full · adapter" in matched
    assert "Vraag 1/1" in matched and "Vraag 0/1" in matched and "/2" not in matched


def test_confirmation_rescores_original_choices_without_reselecting(tmp_path):
    write(tmp_path / "cases.jsonl", [case(1)])
    write(tmp_path / "reviews.jsonl", [review(1, 0)])
    # Fresh evidence reverses the order. The player can beat the frozen reviewer.
    write(
        tmp_path / "confirmations.jsonl",
        [dict(review(1, 1), actions=[[0, 0.4, 10], [1, 0.9, 10]])],
    )
    folder = tmp_path / "runs" / "test"
    folder.mkdir(parents=True)
    (folder / "settings.json").write_text('{"name":"Full"}')
    write(folder / "results.jsonl", [result(1, 1)])
    page = render(tmp_path)
    assert "-1.00 [—]" in page.split("Original choices rescored")[0]
    assert "+0.50 [—]" in page.split("Original choices rescored")[1]


def test_guide_covers_every_supported_engine_and_review_role(tmp_path):
    from experiments.positions import ENGINES, LABELS
    from rl.measurement import ORDERED_ENGINES

    for request in ENGINES:
        # Position runs persist the resolved policy, including its version.
        engine = ORDERED_ENGINES[request][1] if request in ORDERED_ENGINES else request
        folder = tmp_path / "runs" / engine
        folder.mkdir(parents=True)
        (folder / "settings.json").write_text(
            json.dumps(dict(name=LABELS[engine], engine=engine))
        )
    html = render(tmp_path)
    assert "no saved search description" not in html
    assert "A full rollout plays" in html and "♥5, ♥6 and ♥7" in html
    assert "It sees no extra cards" in html and "Independent recheck" in html
    assert html.count("15 s per bid · 1 s per card") == len(ENGINES)
    assert html.count("60 s per bid · 10 s per card") == 2
    assert "Rust simulates bidding" in html and "Python schedules" in html
    assert "Early card pruning" not in html and "Early bid and card pruning" not in html


def test_fixed_work_and_result_topics(tmp_path):
    write(tmp_path / "cases.jsonl", [case(1)])
    folder = tmp_path / "runs" / "fixed"
    folder.mkdir(parents=True)
    (folder / "settings.json").write_text(
        json.dumps(dict(name="Full rollouts", engine="rust_a", fixed=16))
    )
    write(folder / "results.jsonl", [result(1, 0)])
    html = render(tmp_path)
    assert "Up to 16 draws per decision" in html and "15 s per bid" not in html
    for topic in ("Decision quality", "Search speed", "Choices", "Coverage"):
        assert f'data-topic="{topic}"' in html
    assert 'data-set="dev-ordinary"' in html


def test_stratified_comparisons_keep_grouping_constant(tmp_path):
    write(tmp_path / "cases.jsonl", [case(1)])
    write(tmp_path / "reviews.jsonl", [review(1)])
    for key in ["rust_a", "contract_ranks", "stratified", "stratified_ranks"]:
        folder = tmp_path / "runs" / key
        folder.mkdir(parents=True)
        (folder / "settings.json").write_text(json.dumps({"name": key, "engine": key}))
        write(folder / "results.jsonl", [result(1, 0)])
    html = render(tmp_path)
    assert "Stratified</td><td>Rust_a" in html
    assert "Stratified_ranks</td><td>Contract_ranks" in html
    assert "Stratified_ranks</td><td>Rust_a" not in html
    for name in ("Bidding", "Unjoined Vraag", "Card play", "Forced moves", "Exchange"):
        assert name in html
    assert 'aria-label="Decision type"' in html


def test_deep_review_summary_and_boards_are_scoped_and_sorted(tmp_path):
    bids = [52, 53, 56, 57, 78]
    write(
        tmp_path / "cases.jsonl",
        [
            case(7, legal=bids, scenario="</script><script>"),
            case(3, legal=[52, 53]),
            case(5, phase="play", contract="Piccolo", played=8, legal=[0, 51]),
            case(1, phase="alone", legal=[80, 81]),
            case(4, legal=bids),  # awaiting review
            case(6, legal=bids, source="constructed"),
        ],
    )
    write(
        tmp_path / "reviews.jsonl",
        [
            dict(
                review(7, 57),
                actions=[[57, 2.3, 10], [52, -1.3, 10], [56, 2.4, 10]],
                positive_actions=[0.6, 0.1, 0.7],
            ),
            dict(review(3, 52), actions=[]),
            dict(review(5, 51), actions=[[0, 0.3, 20], [51, 2.0, 20]]),
            dict(review(1, 80), actions=[]),
            dict(review(6, 53), actions=[]),
        ],
    )
    write(tmp_path / "confirmations.jsonl", [review(3, 53)])
    html = render(tmp_path)
    panel = html.split('<section data-topic="Deep review" hidden>')[1].split(
        "</section>"
    )[0]
    assert "Across 2 reviewed bidding decisions" in panel
    assert "Abondance 9</td><td>1</td><td>50.0%</td><td>1</td><td>100.0%" in panel
    assert "Vraag</td><td>0</td><td>0.0%</td><td>2</td><td>0.0%" in panel
    assert "Meegaan</td><td>0</td><td>0.0%</td><td>0</td><td>—" in panel
    assert "</script><script>" not in panel
    data = json.loads(panel.split('type="application/json">')[1].split("</script>")[0])
    assert [r["id"] for r in data["Bid"]] == [3, 7]
    board = data["Bid"][1]
    assert board["choice"] == "Abondance 9 ♣"
    assert board["options"] == [
        ["Abondance 9 ♥", 2.4, 0.7, 10],
        ["Abondance 9 ♣", 2.3, 0.6, 10],
        ["Pass", -1.3, 0.1, 10],
        ["Vraag", None, None, None],
        ["Solo without trump", None, None, None],
    ]
    assert data["Card"][0]["context"] == "Piccolo · trick 3"
    assert data["Card"][0]["choice"] == "♠A"
    assert data["Unjoined Vraag"][0]["choice"] == "Play alone"


def test_deep_review_diagnostics_show_choices_without_inventing_scores(tmp_path):
    write(
        tmp_path / "cases.jsonl",
        [
            case(0, phase="exchange", legal=[0, 82]),
            case(1, phase="play", legal=[25]),
        ],
    )
    write(
        tmp_path / "reviews.jsonl",
        [
            dict(review(0, 0), actions=[]),
            dict(review(1, 25), actions=[]),
        ],
    )
    html = render(tmp_path)
    data = json.loads(html.split('type="application/json">')[1].split("</script>")[0])
    assert data["Exchange"][0]["choice"] == "Request ♥2"
    assert data["Exchange"][0]["options"][1] == ["Keep", None, None, None]
    assert data["Forced card"][0]["options"] == [["♣A", None, None, None]]

"""Write a lightweight progress snapshot without reading unblinded results."""

import argparse
import html
import json
from pathlib import Path

from experiments.ordered_study.files import stamp


def overview(study, state, note):
    identity = json.loads((study / "probe.json").read_text())
    body = []
    total = 0.0
    done = 0
    for folder in sorted(study.glob("*/requests.jsonl")):
        name = html.escape(folder.parent.name)
        rows = []
        for stage in (
            "teacher",
            "invariance",
            "forecast",
            "cost",
            "choices",
            "alternatives",
            "settlement",
            "truth",
        ):
            sub = folder.parent / stage
            kind = {"teacher": "mechanism", "truth": "labels"}.get(stage, "bank")
            src = sub / (kind + ".in")
            finish = sub / (kind + ".done")
            status = "Pending"
            n = 0
            elapsed = "—"
            if src.is_file():
                with src.open() as f:
                    n = sum(1 for _ in f)
                status = "Started"
            if finish.is_file():
                v = json.loads(finish.read_text())
                total += v["seconds"]
                elapsed = f"{v['seconds']:.1f} s"
                status = "Complete"
                done += 1
            rows.append(
                f"<tr><td>{stage}</td><td>{n or '—'}</td><td>{status}</td><td>{elapsed}</td></tr>"
            )
        body.append(
            f"<h2>{name}</h2><table><thead><tr><th>Native stage</th><th>Requests</th><th>State</th><th>Elapsed</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"
        )
    links = ""
    if (study / "report.md").is_file():
        links = '<p><a href="report.md">Assessment report</a> · <a href="summary.json">Download estimates</a></p>'
    if (study / "decisions.html").is_file():
        links += '<p><a href="decisions.html">Compare bids and plays · explore all decisions</a></p>'
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Wiezen · Matched observations</title>
<style>body{{margin:3rem auto;max-width:52rem;padding:0 1rem;font:16px/1.5 system-ui;color:#172d32;background:#f6faf8}}h1{{line-height:1.1}}h2{{margin:2rem 0 .45rem}}table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;background:white}}th,td{{border-bottom:1px solid #d5e0df;padding:.55rem;text-align:right}}th:first-child,td:first-child{{text-align:left}}strong,a{{color:#016458}}progress{{width:100%;accent-color:#016458}}small{{overflow-wrap:anywhere}}</style>
<h1>What do bids reveal?</h1><p><strong>{html.escape(state)}</strong> · {stamp()}<br>{html.escape(note)}</p>
<progress value="{done}" max="{max(1, 8 * len(body))}"></progress><p>{done} / {8 * len(body)} stages in registered batches · {total / 60:.1f} minutes in completed stages</p>{links}
<p>Three bidding policies share legal hidden deals. The observer sees the same initial hand. Only completed assessment batches enter estimates. The pilot measures exposure and cost. Stage counts include paired requests. Elapsed time is for scheduling only.</p>
<small>Source {html.escape(identity["revision"])}<br>Executable {html.escape(identity["sha"])}</small>
{"".join(body)}<p>Snapshot as of the timestamp above. Reload for the latest saved update.</p></html>"""
    temp = study / "index.html.new"
    temp.write_text(page)
    temp.replace(study / "index.html")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("state")
    p.add_argument("note")
    args = p.parse_args()
    overview(args.study, args.state, args.note)

"""Incremental, provisional progress. Only complete file readback can accept a run."""

import os
from collections import Counter
from html import escape

from experiments.duplicate_wire import completed, validate
from experiments.ordered_study.files import stamp
from experiments.visit_cap import Ledger


class Progress:
    def __init__(self, path, requests, cap):
        if path.name.casefold() in {"index.html", "index.tmp"}:
            raise ValueError("Transcript must be separate from progress files")
        self.path = path
        self.requests = list(map(tuple, requests))
        validate(self.requests)
        self.cap = Ledger(cap).cap
        self.count = len({r[0] for r in self.requests})
        self.targets = Counter(req[2:4] for req in self.requests)
        self._reset(None)

    def _reset(self, identity):
        self.identity = identity
        self.offset = self.games = self.used = 0
        self.done = Counter()
        self.stopped = None

    def _read(self):
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            self._reset(None)
            return
        with stream:
            stat = os.fstat(stream.fileno())
            identity = stat.st_dev, stat.st_ino
            if identity != self.identity or stat.st_size < self.offset:
                self._reset(identity)
            stream.seek(self.offset)
            for raw in stream:
                if not raw.endswith(b"\n"):
                    break
                self.offset += len(raw)
                if raw.startswith(b"call "):
                    continue
                parts = raw.split()
                if raw.startswith(b"step "):
                    self.used += int(parts[8])
                elif raw.startswith(b"seat ") and parts[3] == b"3":
                    self.games += 1
                elif raw.startswith(b"total "):
                    self.done[self.requests[int(parts[1])][2:4]] += 1
                elif raw.startswith(b"stopped "):
                    self.used = int(parts[7])
                    self.stopped = raw.decode().strip()

    def update(self):
        try:
            self._read()
        except (ValueError, IndexError):
            self.publish("Invalid record")
            raise
        state = "Collecting" if self.offset else "Waiting"
        if self.stopped:
            state = "Stopped"
        elif self.done == self.targets:
            state = "Pending audit"
        self.publish(state)

    def finish(self, log, returncode):
        try:
            self._read()
            with self.path.open() as stream:
                results = completed(
                    self.requests, stream, log, cap=self.cap, returncode=returncode
                )
        except Exception:
            self.publish("Failed")
            raise
        self.used = sum(row["visits"] for row in results.values())
        self.games = 4 * len(results)
        self.done = self.targets.copy()
        self.stopped = None
        self.publish("Verified")
        return results

    def publish(self, state, note=""):
        total = 4 * len(self.requests)
        rows = "".join(
            f"<tr><td>{key[0]} / {key[1]}</td><td>{self.done[key]} / {self.targets[key]}</td></tr>"
            for key in sorted(self.targets)
        )
        live = state in ("Collecting", "Waiting", "Pending audit")
        now = stamp()
        refresh = (
            f"""<meta http-equiv="refresh" content="5">
<script>addEventListener('load',()=>{{
if(Date.now()-Date.parse("{now}")>30000)
 document.querySelector('h1').textContent="Update overdue · check worker";
}})</script>"""
            if live
            else ""
        )
        balance = self.cap - self.used
        budget = f"{balance:,} remaining" if balance >= 0 else f"{-balance:,} over cap"
        out = self.path.with_name("index.html")
        tmp = out.with_suffix(".tmp")
        tmp.write_text(
            f"""<!doctype html><meta charset="utf-8">{refresh}
<title>Fixed duplicate · {state}</title>
<style>body{{margin:6vh auto;max-width:42rem;background:#112828;color:#f0f8f6;padding:1rem;font:18px system-ui}}
progress{{width:100%;accent-color:#98e9ca}}td,th{{text-align:left;padding:.4em 2em .4em 0}}</style>
<p>Wiezen · Ordered v2 versus Rust A · {now}</p>
<h1>{state} · {self.games:,} / {total:,} games</h1>
<progress value="{self.games}" max="{total}"></progress>
<p>{self.count:,} independent deals planned. Four games per deal at each assigned level.</p>
<table><tr><th>Sweeps per bid / card</th><th>Four-game sets</th></tr>{rows}</table>
<p>{self.used:,} tree visits recorded · {budget}</p>
<p>{escape(note)}</p>
<p>{escape(self.stopped or "")}</p>
<small>Counts are provisional until verified. A stalled update does not establish worker status.</small>
""",
            encoding="utf-8",
        )
        tmp.replace(out)

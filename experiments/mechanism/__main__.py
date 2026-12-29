"""Freeze a test executable or run a fixed observer panel."""

import argparse
from pathlib import Path

from experiments.ordered_study.files import init
from rl.measurement import digest

from .runner import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("init")
    start.add_argument("probe", type=Path)
    start.add_argument("revision")
    start.add_argument("sha")
    one = sub.add_parser("run")
    one.add_argument("name")
    for option in ("start", "count", "worlds"):
        one.add_argument("--" + option, type=int, required=True)
    one.add_argument("--teacher-only", action="store_true")
    args = parser.parse_args()
    root = args.study.resolve()
    if args.command == "init":
        from wiezen_core import _wiezen_core as native

        if digest(args.probe) != args.sha:
            raise ValueError("Invalid probe digest")
        init(root, args.probe, args.revision, native)
    else:
        run(
            root,
            args.name,
            args.start,
            args.count,
            args.worlds,
            teacher_only=args.teacher_only,
        )


if __name__ == "__main__":
    main()

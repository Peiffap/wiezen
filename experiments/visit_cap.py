"""Independent readback for capped, single-test Rust transcripts."""

import re

from experiments.ordered_measure import check

HEX = re.compile("[0-9a-f]{16}")
MAX = 2**64 - 1


def uint(token):
    check(
        token.isascii() and token.isdecimal() and int(token) <= MAX,
        "Invalid unsigned field",
    )
    return int(token)


class Ledger:
    def __init__(self, cap):
        check(type(cap) is int and 0 < cap <= MAX, "Invalid visit budget")
        self.cap = cap
        self.used = 0

    def charge(self, visits):
        check(
            type(visits) is int
            and visits >= 0
            and self.used < self.cap
            and self.used + visits <= self.cap,
            "No budget for completed call",
        )
        self.used += visits

    def finish(self, test, log, returncode):
        # With --nocapture the first stdout record can follow the test name.
        prefix = f"test {test} ... "
        markers = [
            line.removeprefix(prefix).split()
            for line in log.splitlines()
            if "charged" in line
        ]
        check(returncode == 0, "Incomplete capped invocation")
        check(
            log.count(prefix) == 1
            and "stopped" not in log
            and "FAILED" not in log
            and markers == [["charged", str(self.used), str(self.cap - self.used)]]
            and log.count("test result: ok. 1 passed; 0 failed;") == 1,
            "Missing or inconsistent successful charge",
        )

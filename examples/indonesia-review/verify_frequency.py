"""Verify a published fixed-look planning grid using only its event counts and business terms."""

import argparse
import json
import math
from pathlib import Path


def verify(doc):
    if doc["schema_version"] != "grade-free-frequency-grid/1":
        raise ValueError("unsupported data schema")
    alpha = doc["alpha"]
    if not 0 < alpha < 1 or min(doc["avoidable_fee"], doc["maximum_lost_gain"]) <= 0:
        raise ValueError("invalid confidence or business terms")
    n_checks = 0
    for count, row in doc["upper_by_events"].items():
        n = int(count)
        if n < 1 or len(row) != n + 1 or any(not 0 <= value <= 1 for value in row):
            raise ValueError("invalid upper-bound table")
        if (
            row != sorted(row)
            or row[-1] != 1
            or not math.isclose((1 - row[0]) ** n, alpha)
        ):
            raise ValueError("zero or saturated event limit differs")
        for k in range(1, n):
            sample, upper = k / n, row[k]
            if not sample < upper < 1:
                raise ValueError("limit lies outside its admissible interval")
            log_tail = k * math.log(upper / sample) + (n - k) * math.log(
                (1 - upper) / (1 - sample)
            )
            if not math.isclose(log_tail, math.log(alpha), rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError("geometric lower-tail equation differs")
        n_checks += n + 1
    s = doc["preorder_support"]
    if not (
        0 < s["active_blocks"] < s["required_blocks"] <= s["frame_blocks"]
        and s["largest_block"] <= s["would_cancel"] <= s["orders"] <= s["locations"]
        and s["third_answers_opened"] == 0
    ):
        raise ValueError("inconsistent pre-order admission record")
    return {
        "checked_size_event_pairs": n_checks,
        "observed_third_answers_in_new_frame": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_json", type=Path)
    print(
        json.dumps(
            verify(json.loads(parser.parse_args().public_json.read_bytes())), indent=2
        )
    )

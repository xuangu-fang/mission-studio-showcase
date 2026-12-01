"""Recompute paired utility, completion bounds and the released geographic resampling design."""

import argparse
import csv
import hashlib
import io
import json
import math
import zipfile
from collections import defaultdict
from pathlib import Path

REFS = ("fine", "broad")
RIVALS = (
    "free",
    "same_orders_masked",
    "constant_yes",
    "constant_no",
    "entropy_equal",
    "information_equal",
    "seeded_equal",
    "disagreement_dev",
    "disagreement_fixed",
    "always_ask",
    "calibrated_free_at_bayes",
    "always_release",
    "always_abstain",
    "two_vote_consensus",
    "free_constant_yes",
)
KEYS = (
    "n",
    "yes",
    "no",
    "unknown",
    "primary_orders",
    "rival_orders",
    "shared_orders",
    "only_primary_yes",
    "only_primary_no",
    "only_primary_unknown",
    "only_rival_yes",
    "only_rival_no",
    "only_rival_unknown",
    "both_yes",
    "both_no",
    "both_unknown",
)
HEADER = ("reference", "rival", "anonymous_block", *KEYS)


def paired_tenths(row):
    known = (
        row["only_primary_yes"]
        - row["only_rival_yes"]
        - 2 * (row["only_primary_no"] - row["only_rival_no"])
    )
    delta_fee = row["primary_orders"] - row["rival_orders"]
    left = (
        10 * (known - 2 * row["only_primary_unknown"] - row["only_rival_unknown"])
        - delta_fee
    )
    right = (
        10 * (known + row["only_primary_unknown"] + 2 * row["only_rival_unknown"])
        - delta_fee
    )
    return left, right


def percentile(sorted_values, p):
    i = (len(sorted_values) - 1) * p
    k = math.floor(i)
    return sorted_values[k] + (i - k) * (sorted_values[math.ceil(i)] - sorted_values[k])


def summarize(ledger, draw_bytes):
    reader = csv.DictReader(io.StringIO(ledger.decode("ascii")))
    if tuple(reader.fieldnames or ()) != HEADER:
        raise ValueError("unexpected block-ledger columns")
    cells = defaultdict(dict)
    for item in reader:
        ref, rival, block = (item[k] for k in HEADER[:3])
        if ref not in REFS or rival not in RIVALS or block in cells[ref, rival]:
            raise ValueError("duplicate or unexpected block")
        row = {k: int(item[k]) for k in KEYS}
        n = row["n"]
        if (
            min(row.values()) < 0
            or n <= 0
            or row["yes"] + row["no"] + row["unknown"] != n
        ):
            raise ValueError("invalid block denominator")
        if not (
            max(row["primary_orders"], row["rival_orders"]) <= n
            and max(0, row["primary_orders"] + row["rival_orders"] - n)
            <= row["shared_orders"]
            <= min(row["primary_orders"], row["rival_orders"])
        ):
            raise ValueError("invalid overlap of paid orders")
        for g in ("yes", "no", "unknown"):
            if (
                sum(row[p + g] for p in ("only_primary_", "only_rival_", "both_"))
                > row[g]
            ):
                raise ValueError("incompatible release and acceptance counts")
        cells[ref, rival][block] = row
    blocks = [f"B{i:02d}" for i in range(1, 53)]
    if len(draw_bytes) != 10000 * len(blocks) or max(draw_bytes) >= len(blocks):
        raise ValueError("expected 10,000 draws of 52 equally sampled anonymous blocks")
    draws = [
        draw_bytes[j : j + len(blocks)] for j in range(0, len(draw_bytes), len(blocks))
    ]
    size = [cells["fine", "free"][b]["n"] for b in blocks]
    denom = [10 * sum(map(size.__getitem__, d)) for d in draws]
    result = {}
    for ref in REFS:
        result[ref] = {}
        for rival in RIVALS:
            batch = cells[ref, rival]
            if set(batch) != set(blocks) or [batch[b]["n"] for b in blocks] != size:
                raise ValueError("inconsistent shared geographical frame")
            totals = {k: sum(row[k] for row in batch.values()) for k in KEYS}
            if totals["n"] != 329:
                raise ValueError("expected all 329 sites")
            lower, upper = zip(*(paired_tenths(batch[b]) for b in blocks))
            lo, hi = paired_tenths(totals)
            if lo != sum(lower) or hi != sum(upper):
                raise ValueError("total and per-block endpoints differ")
            geo = []
            for a, p in ((lower, 0.025), (upper, 0.975)):
                if not any(a):
                    geo.append(0.0)
                    continue
                values = sorted(
                    sum(map(a.__getitem__, d)) / n for d, n in zip(draws, denom)
                )
                geo.append(percentile(values, p))
            result[ref][rival] = {
                "counts": totals,
                "finite_pool": [lo / (10 * totals["n"]), hi / (10 * totals["n"])],
                "geographic_outer95": geo,
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--reference", choices=REFS, default="fine")
    parser.add_argument("--rival", choices=RIVALS, default="free")
    args = parser.parse_args()
    with zipfile.ZipFile(args.package) as z:
        names = {
            "DATA_CARD.md",
            "verify.py",
            "blocks.csv",
            "bootstrap.u8",
            "expected.json",
            "manifest.json",
        }
        if sorted(z.namelist()) != sorted(names):
            raise ValueError("unexpected or duplicate ZIP member")
        manifest = json.loads(z.read("manifest.json"))
        if set(manifest["sha256"]) != names - {"manifest.json"}:
            raise ValueError("incomplete member manifest")
        for name, wanted in manifest["sha256"].items():
            if hashlib.sha256(z.read(name)).hexdigest() != wanted:
                raise ValueError(f"digest mismatch for {name}")
        result = summarize(z.read("blocks.csv"), z.read("bootstrap.u8"))
        if result != json.loads(z.read("expected.json")):
            raise ValueError("published and recomputed results disagree")
    print(
        json.dumps(
            {
                "verified_comparisons": len(REFS) * len(RIVALS),
                "reference": args.reference,
                "rival": args.rival,
                **result[args.reference][args.rival],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

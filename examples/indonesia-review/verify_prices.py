"""Recalculate the anonymous forecast and actual fixed-order price comparison using Python alone."""

import argparse
import json
import math
from pathlib import Path

RESPONSES = ("yes", "no", "maybe", "unavailable")


def summarize(doc):
    if doc["schema_version"] != "indonesia-free-marginal-quote/1":
        raise ValueError("expected the Indonesian fixed-order quote summary")
    groups = doc["action_groups"]
    n = free = content = changed = shipped = paid_shipped = 0
    lo, hi = math.inf, -math.inf
    for g in groups:
        count = g["orders"]
        f, b = g["incumbent_release"], g["marginal_release"]
        if (
            type(count) is not int
            or count <= 0
            or any(type(x) is not bool for x in (f, b))
        ):
            raise ValueError("invalid size or terminal decision")
        records = g["responses"]
        if set(records) != set(RESPONSES) or not math.isclose(
            sum(z["weight"] for z in records.values()), count, abs_tol=1e-10
        ):
            raise ValueError("pooled response weights do not account for the orders")
        pooled = 0.0
        for item in records.values():
            wt, accepted = item["weight"], item["acceptance_mass"]
            if (
                not (0 <= accepted <= wt + 1e-12 and wt <= count + 1e-12)
                or type(item["release"]) is not bool
            ):
                raise ValueError("invalid anonymized forecast mass")
            utility = 3 * accepted - 2 * wt
            pooled += utility
            content += (int(item["release"]) - int(b)) * utility
        free += (int(b) - int(f)) * pooled
        shipped += int(b) * count
        actual = g["paid_releases"]
        if type(actual) is not int or not 0 <= actual <= count:
            raise ValueError("invalid actual release count")
        paid_shipped += actual
        changed += count - actual if b else actual
        n += count
        lo = min(lo, g["min_content_per_order"])
        hi = max(hi, g["max_content_per_order"])
    total = doc["sites"]
    rest = doc["uncharged_sites"]
    if n + rest != total or not 0 <= doc["uncharged_releases"] <= rest:
        raise ValueError("wrong enrolled denominator")
    if changed or paid_shipped != shipped:
        raise ValueError(
            "this exact price accounting requires identical real deliveries on the ordered chips"
        )
    default_fee = doc["scenario_fee"]
    return {
        "sites": total,
        "orders": n,
        "shipped": shipped + doc["uncharged_releases"],
        "known_equal_actions": total,
        "free_adjustment": free,
        "response_content": content,
        "quoted_total": free + content,
        "price_paid": default_fee * n,
        "paid_net_over_free_per_site": -default_fee * n / total,
        "min_modeled_content": lo,
        "max_modeled_content": hi,
    }


def capacity_limits(doc, quote_doc, fee):
    if (
        doc["schema_version"] != "indonesia-reply-capacity/1"
        or not math.isfinite(fee)
        or fee < 0
    ):
        raise ValueError(
            "expected valid fixed-action capacity and a nonnegative unit price"
        )
    gain, loss = doc["accepted_value"], doc["rejected_loss"]
    if (gain, loss) != (1, 2):
        raise ValueError("unrecognized Indonesian reward scale")
    patterns = {
        tuple(sorted(k for k, r in group["responses"].items() if r["release"])): group[
            "orders"
        ]
        for group in quote_doc["action_groups"]
    }
    seen = set()
    results = []
    for group in doc["groups"]:
        pattern = tuple(group["release_on"])
        count = group["orders"]
        if pattern in seen or patterns.get(pattern) != count:
            raise ValueError(
                "anonymous action patterns differ from the separately exported price record"
            )
        seen.add(pattern)
        low, high = group["release_mass"]
        if not 0 <= low <= high <= 1:
            raise ValueError("invalid reply mass bounds")

        def maximum(h):
            return min(gain * h, loss * (1 - h))

        minimum = min(maximum(low), maximum(high))
        maximum_in_group = maximum(min(max(loss / (gain + loss), low), high))
        results.append(
            {
                "orders": count,
                "release_on": list(pattern),
                "per_order_gross_upper_range": [minimum, maximum_in_group],
                "all_strictly_excluded": maximum_in_group <= fee + 1e-12,
                "all_have_headroom": minimum > fee + 1e-12,
            }
        )
    if (
        seen != set(patterns)
        or sum(g["orders"] for g in results) != doc["original_order_count"]
    ):
        raise ValueError("incomplete action patterns")
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger", type=Path)
    p.add_argument(
        "--capacity",
        type=Path,
        help="anonymous extrema of the pre-order release-branch probability by action pattern",
    )
    p.add_argument("--fee", type=float, default=0.1)
    args = p.parse_args()
    quotes = json.loads(args.ledger.read_bytes())
    result = summarize(quotes)
    if args.capacity:
        result["capacity_at_fee"] = capacity_limits(
            json.loads(args.capacity.read_bytes()), quotes, args.fee
        )
    print(json.dumps(result, indent=2, sort_keys=True))

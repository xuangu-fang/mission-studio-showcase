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


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger", type=Path)
    args = p.parse_args()
    print(
        json.dumps(
            summarize(json.loads(args.ledger.read_bytes())), indent=2, sort_keys=True
        )
    )

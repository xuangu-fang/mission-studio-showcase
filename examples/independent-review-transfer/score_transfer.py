"""Score the committed transfer starter with the study's original partially observed two-grader audit."""

import argparse
import json
import math
import re
import statistics
from pathlib import Path

from transfer_starter import h1_modules

RIVALS = ("own_free", "same_orders_masked", "registered_free")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def counts(paid, reference):
    return (
        sum(a and not b for a, b in zip(paid, reference)),
        sum(b and not a for a, b in zip(paid, reference)),
    )


def interval(plus, minus, fee):
    return (-2 * plus - minus + fee, plus + 2 * minus + fee)


def strata(rows):
    """Known-midpoint difference estimator under a D census and SRSWOR over silent sites."""
    pop = len(rows)
    silent = [r for r in rows if r["stratum"] == "silent"]
    opened = [r for r in silent if r["net"] is not None]
    n0, m = len(silent), len(opened)

    def residue(r):
        return r["net"] - r["mid"]

    certain = all(r["lo"] == r["hi"] for r in silent)
    point = sum(r["mid"] for r in rows) + sum(
        residue(r) for r in rows if r["stratum"] == "D"
    )
    if m:
        point = (point + n0 * sum(map(residue, opened)) / m) / pop
    elif certain:
        point /= pop
    else:
        point = None
    se = None
    if m == n0 or certain:
        se = 0.0
    elif m >= 2:
        se = (
            n0
            / pop
            * math.sqrt((1 - m / n0) * statistics.variance(map(residue, opened)) / m)
        )
    bounds = [
        sum(r["net"] if r["net"] is not None else r[side] for r in rows) / pop
        for side in ("lo", "hi")
    ]
    unknown = [r for r in rows if r["net"] is None and r["hi"] > r["lo"]]
    return {
        "design_mean": point,
        "estimated_design_se": se,
        "approximate_normal95": [
            point - 1.959963984540054 * se,
            point + 1.959963984540054 * se,
        ]
        if point is not None and se is not None
        else None,
        "sharp_completion_interval": bounds,
        "design_mean_outside_completion": None
        if point is None
        else (point < bounds[0] - 1e-12 or point > bounds[1] + 1e-12),
        "exact_if_identified": bounds[0] if not unknown else None,
        "sites": pop,
        "D_sites": pop - n0,
        "silent_sites": n0,
        "silent_sample": m,
        "changed_sites": sum(r["hi"] > r["lo"] for r in rows),
        "changed_in_D": sum(r["hi"] > r["lo"] and r["stratum"] == "D" for r in rows),
        "changed_in_sampled_silent": sum(r["lo"] < r["hi"] for r in opened),
        "unobserved_changed": len(unknown),
    }


def score(api, queue, archive, paid_receipt, free_receipt):
    paid = api.open_commit(queue, paid_receipt)
    free = api.open_commit(queue, free_receipt)
    check(
        all(r["query"] is None for r in free.values()),
        "free comparator purchased a reading",
    )
    check(
        set(archive)
        == {
            "schema",
            "draw_id",
            "assessment_sha256",
            "freeze_sha256",
            "paid_commit_id",
            "free_commit_id",
            "sites",
        }
        and archive["schema"] == "public-starter-transfer-audit/1",
        "invalid transfer audit",
    )
    for k in ("draw_id", "assessment_sha256", "freeze_sha256"):
        check(
            isinstance(archive[k], str) and re.fullmatch("[0-9a-f]{64}", archive[k]),
            "invalid original receipt",
        )
    check(
        archive["paid_commit_id"] == paid_receipt["commit_id"]
        and archive["free_commit_id"] == free_receipt["commit_id"],
        "audit covers other submissions",
    )
    check(set(archive["sites"]) == set(paid), "wrong site frame")
    contrasts = {r: [] for r in RIVALS}
    ledger = {}
    orders = released = 0
    for key in sorted(paid):
        each = archive["sites"][key]
        check(
            set(each)
            == {"stratum", "audited", "reply", "registered_delta_counts", "votes"}
            and each["stratum"] in ("D", "silent")
            and type(each["audited"]) is bool,
            "invalid original stratum",
        )
        audited = each["audited"]
        check(
            (each["stratum"] != "D" or audited)
            and (audited == (each["votes"] is not None)),
            "invalid census or unobserved vote counts",
        )
        q = paid[key]["query"]
        reply = each["reply"]
        if q is None:
            check(reply is None, "unpaid provider reading")
        else:
            check(
                type(reply) is dict
                and set(reply) == {"query", "pass"}
                and type(reply["query"]) is int
                and reply["query"] == q
                and type(reply["pass"]) is bool,
                "reply is not the purchased bit",
            )

        def read_one(target):
            check(q == target and reply is not None, "invalid service call")
            return reply["pass"]

        action = api.replay(paid[key], read_one)
        passive = free[key]["if_low"]
        masked = [
            lo if lo == hi else default
            for lo, hi, default in zip(
                paid[key]["if_low"], paid[key]["if_high"], passive
            )
        ]
        registered = each["registered_delta_counts"]
        check(
            type(registered) is list
            and len(registered) == 2
            and all(type(x) is int and x >= 0 for x in registered)
            and sum(registered) <= 8
            and registered[0] <= sum(action)
            and registered[1] <= 8 - sum(action),
            "invalid original free relative release counts",
        )
        nums = {
            "own_free": counts(action, passive),
            "same_orders_masked": counts(action, masked),
            "registered_free": registered,
        }
        if audited:
            check(
                type(each["votes"]) is dict and set(each["votes"]) == set(RIVALS),
                "missing comparative vote counts",
            )
        orders += int(q is not None)
        released += sum(action)
        ledger[key] = {}
        for rival, (plus, minus) in nums.items():
            fee = 0.0 if rival == "same_orders_masked" or q is None else -0.1
            lo, hi = interval(plus, minus, fee)
            net = None
            if audited:
                votes = each["votes"][rival]
                check(
                    type(votes) is list
                    and len(votes) == 2
                    and all(
                        type(g) is int and 0 <= g <= 2 * k
                        for g, k in zip(votes, (plus, minus))
                    ),
                    "number of external approvals exceeds opportunities",
                )
                net = 1.5 * (votes[0] - votes[1]) - 2 * (plus - minus) + fee
            row = {
                "stratum": each["stratum"],
                "lo": lo,
                "hi": hi,
                "mid": (lo + hi) / 2,
                "net": net,
            }
            contrasts[rival].append(row)
            ledger[key][rival] = {
                "range": [lo, hi],
                "observed_net": net,
                "exact_fee_or_outcome": net if audited else lo if lo == hi else None,
            }
    n = len(paid)
    n0 = sum(r["stratum"] == "silent" for r in archive["sites"].values())
    m = sum(
        r["stratum"] == "silent" and r["audited"] for r in archive["sites"].values()
    )
    check(
        m == min(n0, (n + 9) // 10),
        "silent sample differs from the fixed ten-percent rule",
    )
    return {
        "schema": "public-starter-transfer-score/1",
        "sites": n,
        "opportunities": 8 * n,
        "orders": orders,
        "fee": orders / 10,
        "released": released,
        "two_grader_files": 2 * (n - n0 + m),
        "public_queue_sha256": api.checksum(queue),
        "paid_commit_id": paid_receipt["commit_id"],
        "free_commit_id": free_receipt["commit_id"],
        "contrasts": {k: strata(v) for k, v in contrasts.items()},
        "site_ledger": ledger,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("h1-kit", "queue", "audit", "paid-commit", "free-commit", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    inputs = (a.h1_kit, a.queue, a.audit, a.paid_commit, a.free_commit)
    check(
        all(a.output.resolve() != v.resolve() for v in inputs), "output overlaps input"
    )
    with h1_modules(a.h1_kit) as (_, api, _):
        r = score(
            api,
            api.read(a.queue),
            api.read(a.audit),
            api.read(a.paid_commit),
            api.read(a.free_commit),
        )
        api.write(a.output, r)
        print(
            json.dumps(
                {
                    k: r[k]
                    for k in ("orders", "released", "two_grader_files", "contrasts")
                },
                indent=2,
            )
        )

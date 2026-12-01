"""Commit an external H1 policy before opening the holdout scoring archive (standard library)."""

import argparse
import hashlib
import json
import math
import os
import random
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile


VERDICTS = ("passes", "insufficient_accuracy", "insufficient_coverage")
SPLITS = ("fit", "development", "holdout")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checksum(value):
    data = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def read(path):
    def unique(pairs):
        result = {}
        for key, val in pairs:
            require(key not in result, "duplicate JSON field: " + key)
            result[key] = val
        return result

    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=unique)


def write(path, value):
    """Publish one complete file once. Identical reruns are safe in the same directory."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", dir=path.parent, encoding="utf-8", delete=False
    ) as tmp:
        name = tmp.name
        try:
            json.dump(
                value,
                tmp,
                sort_keys=True,
                ensure_ascii=False,
                allow_nan=False,
                indent=2,
            )
            tmp.write("\n")
            tmp.flush()
            os.fsync(tmp.fileno())
            try:
                os.link(name, path)
            except FileExistsError:
                require(
                    checksum(read(path)) == checksum(value),
                    f"different output already exists at {path}",
                )
        finally:
            Path(name).unlink(missing_ok=True)


def keys(value, expected):
    require(
        type(value) is dict and set(value) == set(expected),
        "unexpected or missing JSON keys",
    )


def vector(values, size, predicate):
    require(
        type(values) is list and len(values) == size and all(map(predicate, values)),
        "invalid vector",
    )


def queue_ok(queue):
    keys(queue, ("schema", "split", "local_fields", "context_fields", "sites"))
    require(
        queue["schema"] == "h1-community-queue/1" and queue["split"] in SPLITS,
        "unrecognized free queue",
    )
    fields = [queue[k] for k in ("local_fields", "context_fields")]
    for names in fields:
        require(
            type(names) is list
            and names
            and all(type(n) is str and n for n in names)
            and len(set(names)) == len(names),
            "invalid free feature names",
        )
    ids = queue["sites"]
    require(
        type(ids) is dict and ids and all(type(k) is str and k for k in ids),
        "invalid pool",
    )

    def finite(x):
        return type(x) in (int, float) and math.isfinite(x)

    for record in ids.values():
        keys(record, ("local", "context"))
        require(
            type(record["local"]) is list and len(record["local"]) == 8,
            "expected eight products",
        )
        for local in record["local"]:
            vector(local, len(fields[0]), finite)
        vector(record["context"], len(fields[1]), finite)


def archive_ok(archive, queue):
    keys(archive, ("schema", "split", "queue_sha256", "sites"))
    require(
        archive["schema"] == "h1-community-archive/1"
        and archive["split"] == queue["split"]
        and archive["queue_sha256"] == checksum(queue),
        "wrong scoring archive or split",
    )
    keys(archive["sites"], queue["sites"])
    for record in archive["sites"].values():
        keys(record, ("provider", "grader_a", "grader_b"))
        for panel in record.values():
            vector(panel, 8, lambda x: x in VERDICTS)


def commit(queue, submission):
    """This function receives only free features and predeclared policy actions."""
    queue_ok(queue)
    keys(submission, ("schema", "queue_sha256", "sites"))
    require(
        submission["schema"] == "h1-community-submission/1"
        and submission["queue_sha256"] == checksum(queue),
        "submission is bound to another queue",
    )
    keys(submission["sites"], queue["sites"])
    for record in submission["sites"].values():
        keys(record, ("query", "if_low", "if_high"))
        q, lo, hi = record["query"], record["if_low"], record["if_high"]
        for branch in (lo, hi):
            vector(branch, 8, lambda x: type(x) is bool)
        require(q is None or type(q) is int and 3 <= q <= 8, "ineligible query")
        if q is None:
            require(lo == hi, "unpaid plan depends on a reading")
        else:
            require(not lo[0] and not hi[0], "a paid order consumes the first slot")
            require(lo[1] == hi[1], "slot two precedes the first possible return")
    # Detach the receipt from mutable caller objects.
    content = {
        "schema": "h1-community-commitment/1",
        "submission": json.loads(json.dumps(submission)),
    }
    return {**content, "commit_id": checksum(content)}


def open_commit(queue, receipt):
    keys(receipt, ("schema", "submission", "commit_id"))
    expected = commit(queue, receipt["submission"])
    require(checksum(expected) == checksum(receipt), "commitment failed verification")
    return receipt["submission"]["sites"]


def replay(record, read_one):
    """The only service call is the purchased target. Both earlier actions are already fixed."""
    q = record["query"]
    if q is None:
        return list(record["if_low"])
    prefix = record["if_low"][:2]
    bit = read_one(q)
    require(type(bit) is bool, "service must return exactly one boolean")
    return prefix + record["if_high" if bit else "if_low"][2:]


def site_score(actions, archive, paid):
    per_grader = []
    for key in ("grader_a", "grader_b"):
        tally = Counter(y for action, y in zip(actions, archive[key]) if action)
        n_good = tally["passes"]
        n_bad = tally["insufficient_accuracy"] + tally["insufficient_coverage"]
        per_grader.append(
            {
                **{k: tally[k] for k in VERDICTS},
                "net_tenths": 10 * n_good - 20 * n_bad - int(paid),
            }
        )
    return {
        "orders": int(paid),
        "released": sum(actions),
        "graders": per_grader,
        "net_twentieths": sum(r["net_tenths"] for r in per_grader),
    }


def interval(values):
    """Deterministic 10,000 realisations of a paired whole-site bootstrap for this example."""
    n = len(values)
    rng = random.Random(20261201)
    replicates = sorted(sum(rng.choices(values, k=n)) / (20 * n) for _ in range(10000))

    def quantile(p):
        j = (len(replicates) - 1) * p
        i = int(j)
        return replicates[i] + (j - i) * (replicates[i + 1] - replicates[i])

    return {
        "mean": sum(values) / (20 * n),
        "ci95": [quantile(0.025), quantile(0.975)],
        "positive": sum(x > 0 for x in values),
        "negative": sum(x < 0 for x in values),
        "tied": values.count(0),
        "sum_twentieths": sum(values),
        "sites": n,
    }


def score(queue, archive, paid_commit, free_commit, mask_commit=None):
    paid = open_commit(queue, paid_commit)
    free = open_commit(queue, free_commit)
    masked_default = free if mask_commit is None else open_commit(queue, mask_commit)
    require(
        all(
            p["query"] is None for plan in (free, masked_default) for p in plan.values()
        ),
        "a no-reading comparator bought a reading",
    )
    archive_ok(archive, queue)
    ledger = {}
    for key in sorted(queue["sites"]):
        source = archive["sites"][key]
        selected = paid[key]["query"] is not None
        actions = replay(paid[key], lambda q: source["provider"][q - 1] == "passes")
        fallback = masked_default[key]["if_low"]
        # An absent reading cannot change any action the policy takes on both branches.
        # At a branch-dependent slot the separately committed free plan supplies a fallback.
        masked = [
            lo if lo == hi else default
            for lo, hi, default in zip(
                paid[key]["if_low"], paid[key]["if_high"], fallback
            )
        ]
        ledger[key] = {
            "submitted": site_score(actions, source, selected),
            "free": site_score(free[key]["if_low"], source, False),
            "same_orders_masked": site_score(masked, source, selected),
        }
    total = {}
    n = len(ledger)
    for policy in ("submitted", "free", "same_orders_masked"):
        rows = [r[policy] for r in ledger.values()]
        n_sent = sum(r["released"] for r in rows)
        accept = {
            name: sum(g[name] for r in rows for g in r["graders"]) for name in VERDICTS
        }
        q = sum(r["orders"] for r in rows)
        net = sum(r["net_twentieths"] for r in rows)
        total[policy] = {
            "sites": n,
            "opportunities": 8 * n,
            "orders": q,
            "fee": q / 10,
            "released": n_sent,
            "coverage": n_sent / (8 * n),
            "grader_opinions": accept,
            "reviewer_averaged_good": accept["passes"] / 2,
            "reviewer_averaged_unaccepted": (2 * n_sent - accept["passes"]) / 2,
            "mean_net": net / (20 * n),
        }
    gains = {
        other: interval(
            [
                r["submitted"]["net_twentieths"] - r[other]["net_twentieths"]
                for r in ledger.values()
            ]
        )
        for other in ("free", "same_orders_masked")
    }
    return {
        "schema": "h1-community-score/1",
        "queue_sha256": checksum(queue),
        "archive_sha256": checksum(archive),
        "paid_commit_id": paid_commit["commit_id"],
        "free_commit_id": free_commit["commit_id"],
        "masked_default_commit_id": (mask_commit or free_commit)["commit_id"],
        "totals": total,
        "submitted_minus": gains,
        "site_ledger": ledger,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("commit", "score"):
        cmd = commands.add_parser(action)
        fields = (
            ("queue", "submission", "out")
            if action == "commit"
            else ("queue", "archive", "paid-commit", "free-commit", "out")
        )
        for name in fields:
            cmd.add_argument("--" + name, type=Path, required=True)
        if action == "score":
            cmd.add_argument(
                "--masked-default-commit",
                type=Path,
                help="optional precommitted policy-specific no-reading fallback",
            )
    a = parser.parse_args()
    paths = [
        p.resolve() for k, p in vars(a).items() if k != "out" and isinstance(p, Path)
    ]
    require(a.out.resolve() not in paths, "output overlaps input")
    q = read(a.queue)
    if a.action == "commit":
        result = commit(q, read(a.submission))
        print("Commitment", result["commit_id"])
    else:
        result = score(
            q,
            read(a.archive),
            read(a.paid_commit),
            read(a.free_commit),
            read(a.masked_default_commit) if a.masked_default_commit else None,
        )
        print(
            json.dumps(
                {
                    "totals": result["totals"],
                    "submitted_minus": result["submitted_minus"],
                },
                indent=2,
            )
        )
    write(a.out, result)


if __name__ == "__main__":
    main()

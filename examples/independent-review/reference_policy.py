"""Fit a small confidence-bin buyer on released development data. No holdout archive argument."""

import argparse
from pathlib import Path

import reviewer_policy as api


BINS = 5
CUTOFFS = (0.0, 0.50, 0.60, 2 / 3, 0.75, 0.85, 1.01)
BANDS = (None, 0.05, 0.10, 0.20, 0.40, 1.0)


def bin_id(confidence):
    return min(BINS - 1, max(0, int(BINS * confidence)))


def fit(queue, archive):
    api.queue_ok(queue)
    api.archive_ok(archive, queue)
    api.require(queue["split"] == "fit", "fit only on the fit split")
    feature = queue["local_fields"].index("confidence_mean")
    # Each bin has a separate Beta(1,1) estimate before, after a no, and after a yes.
    counts = [[[1, 2] for _ in range(3)] for _ in range(BINS)]
    for key, rec in queue["sites"].items():
        labels = archive["sites"][key]
        for j, values in enumerate(rec["local"]):
            bucket = counts[bin_id(values[feature])]
            answers = (labels["grader_a"][j], labels["grader_b"][j])
            for index in (0, 2 if labels["provider"][j] == "passes" else 1):
                bucket[index][0] += answers.count("passes")
                bucket[index][1] += 2
    return [[g / n for g, n in b] for b in counts]


def decide(local, names, model, cutoff, band):
    c = names.index("confidence_mean")
    cover = names.index("map_coverage")
    rates = [model[bin_id(x[c])] if x[cover] >= 0.5 else [0.0] * 3 for x in local]
    base = [row[0] >= cutoff and x[cover] >= 0.5 for row, x in zip(rates, local)]
    record = {"query": None, "if_low": base.copy(), "if_high": base.copy()}
    if band is None or base[0]:
        return record
    candidates = [
        j
        for j in range(2, 8)
        if local[j][cover] >= 0.5
        and (rates[j][1] >= cutoff) != (rates[j][2] >= cutoff)
        and abs(rates[j][0] - cutoff) <= band
    ]
    if not candidates:
        return record
    j = min(candidates, key=lambda t: (abs(rates[t][0] - cutoff), t))
    record["query"] = j + 1
    record["if_low"][0] = record["if_high"][0] = False
    record["if_low"][j] = rates[j][1] >= cutoff
    record["if_high"][j] = rates[j][2] >= cutoff
    return record


def planned(queue, model, cutoff, band):
    return {
        k: decide(row["local"], queue["local_fields"], model, cutoff, band)
        for k, row in queue["sites"].items()
    }


def development_score(records, archive):
    net = orders = 0
    for key, p in records.items():
        labels = archive["sites"][key]
        actions = api.replay(p, lambda q: labels["provider"][q - 1] == "passes")
        selected = p["query"] is not None
        net += api.site_score(actions, labels, selected)["net_twentieths"]
        orders += int(selected)
    return net, orders


def submissions(fit_queue, fit_archive, development, development_archive, holdout):
    api.queue_ok(development)
    api.queue_ok(holdout)
    api.archive_ok(development_archive, development)
    api.require(
        development["split"] == "development" and holdout["split"] == "holdout",
        "unexpected split",
    )
    api.require(
        fit_queue["local_fields"]
        == development["local_fields"]
        == holdout["local_fields"],
        "different feature layouts",
    )
    model = fit(fit_queue, fit_archive)
    free_results = []
    for cut in CUTOFFS:
        net, _ = development_score(
            planned(development, model, cut, None), development_archive
        )
        free_results.append(net)
    # The operating point closest to 2/3 wins a net-utility tie.
    cut = CUTOFFS[
        max(
            range(len(CUTOFFS)),
            key=lambda i: (free_results[i], -abs(CUTOFFS[i] - 2 / 3), -i),
        )
    ]
    band_results = [
        development_score(planned(development, model, cut, b), development_archive)
        for b in BANDS
    ]
    index = max(
        range(len(BANDS)), key=lambda i: (band_results[i][0], -band_results[i][1], -i)
    )
    data = {
        "schema": "h1-community-submission/1",
        "queue_sha256": api.checksum(holdout),
    }
    free = {**data, "sites": planned(holdout, model, cut, None)}
    paid = {**data, "sites": planned(holdout, model, cut, BANDS[index])}
    info = {
        "fit_sites": len(fit_queue["sites"]),
        "selection_sites": len(development["sites"]),
        "rates_by_bin_free_low_high": model,
        "selected_cutoff": cut,
        "selected_band": BANDS[index],
        "free_grid": [
            {"cutoff": c, "utility_twentieths": u}
            for c, u in zip(CUTOFFS, free_results)
        ],
        "paid_grid": [
            {"band": b, "utility_twentieths": s[0], "orders": s[1]}
            for b, s in zip(BANDS, band_results)
        ],
    }
    return free, paid, info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    names = (
        "fit-free",
        "fit-archive",
        "development-free",
        "development-archive",
        "holdout-free",
    )
    free, paid, info = submissions(
        *(api.read(a.data / (name + ".json")) for name in names)
    )
    api.write(a.out / "free-plan.json", free)
    api.write(a.out / "paid-plan.json", paid)
    api.write(a.out / "selection.json", info)
    print("Development cutoff", info["selected_cutoff"], "band", info["selected_band"])


if __name__ == "__main__":
    main()

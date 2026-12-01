"""Synthetic tests of partial grading, immutable submissions and design-based accounting."""

import copy
import itertools
import os
import statistics
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import score_transfer as audit
from transfer_starter import FIELDS, freeze, h1_modules

KIT = Path(
    os.environ.get(
        "H1_POLICY_KIT",
        Path(__file__).resolve().parents[2]
        / "public/reports/independent-review-policy.zip",
    )
)


class PartialAuditTest(unittest.TestCase):
    def test_report_keeps_an_unbiased_estimate_outside_the_realized_sharp_range(self):
        rows = [
            {"stratum": "silent", "lo": -2.0, "hi": 1.0, "mid": -0.5, "net": 1.0},
            {"stratum": "silent", "lo": 0.0, "hi": 0.0, "mid": 0.0, "net": None},
            {"stratum": "silent", "lo": 0.0, "hi": 0.0, "mid": 0.0, "net": None},
        ]
        report = audit.strata(rows)
        self.assertEqual(report["sharp_completion_interval"], [1 / 3, 1 / 3])
        self.assertAlmostEqual(report["design_mean"], 4 / 3)
        self.assertTrue(report["design_mean_outside_completion"])

    def test_exact_design_point_variance_and_permitted_bounds(self):
        true = [0.9, -0.5, 1.5, -2.0, 0.1]
        bounds = [(-2.1, 0.9), (-2.0, 1.0), (-1.5, 1.5), (-2.0, 1.0), (0.1, 0.1)]
        estimates = []
        variance_est = []
        for chosen in itertools.combinations(range(1, 5), 2):
            rows = [
                {
                    "stratum": "D" if i == 0 else "silent",
                    "lo": lo,
                    "hi": hi,
                    "mid": (lo + hi) / 2,
                    "net": true[i] if i in (0, *chosen) else None,
                }
                for i, (lo, hi) in enumerate(bounds)
            ]
            calc = audit.strata(rows)
            estimates.append(calc["design_mean"])
            variance_est.append(calc["estimated_design_se"] ** 2)
            left, right = calc["sharp_completion_interval"]
            self.assertLessEqual(left, statistics.mean(true))
            self.assertGreaterEqual(right, statistics.mean(true))
        self.assertAlmostEqual(
            statistics.mean(variance_est), statistics.pvariance(estimates)
        )
        self.assertAlmostEqual(statistics.mean(estimates), statistics.mean(true))
        only = [{"stratum": "silent", "lo": -0.1, "hi": -0.1, "mid": -0.1, "net": None}]
        known = audit.strata(only)
        self.assertEqual(
            (
                known["design_mean"],
                known["estimated_design_se"],
                known["exact_if_identified"],
            ),
            (-0.1, 0, -0.1),
        )
        only[0].update(lo=-2.1, hi=0.9, mid=-0.6)
        unknown = audit.strata(only)
        self.assertIsNone(unknown["design_mean"])
        self.assertIsNone(unknown["estimated_design_se"])
        singleton = [
            *only,
            {"stratum": "silent", "lo": -2.0, "hi": 1.0, "mid": -0.5, "net": 1.0},
        ]
        self.assertIsNone(audit.strata(singleton)["estimated_design_se"])

    def test_strict_queries_external_votes_and_unknowns(self):
        with h1_modules(KIT) as (_, api, _):
            ids = [f"trial-{i}" for i in range(4)]
            q = {
                "schema": "h1-community-queue/1",
                "split": "holdout",
                "local_fields": FIELDS,
                "context_fields": ["product_count"],
                "sites": {
                    k: {"local": [[1.0, 0.6] for _ in range(8)], "context": [8]}
                    for k in ids
                },
            }
            nil = [False] * 8
            hi = nil.copy()
            hi[2] = True

            def commit(buy):
                sites = {
                    k: {
                        "query": 3 if buy else None,
                        "if_low": nil,
                        "if_high": hi if buy else nil,
                    }
                    for k in ids
                }
                return api.commit(
                    q,
                    {
                        "schema": "h1-community-submission/1",
                        "queue_sha256": api.checksum(q),
                        "sites": sites,
                    },
                )

            paid, free = commit(True), commit(False)
            a = {
                "schema": "public-starter-transfer-audit/1",
                "draw_id": "1" * 64,
                "assessment_sha256": "2" * 64,
                "freeze_sha256": "3" * 64,
                "paid_commit_id": paid["commit_id"],
                "free_commit_id": free["commit_id"],
                "sites": {},
            }
            for i, k in enumerate(ids):
                a["sites"][k] = {
                    "stratum": "D" if i == 0 else "silent",
                    "audited": i < 2,
                    "reply": {"query": 3, "pass": True},
                    "registered_delta_counts": [1, 0],
                    "votes": {name: [1, 0] for name in audit.RIVALS} if i < 2 else None,
                }
            result = audit.score(api, q, a, paid, free)
            self.assertEqual(
                (result["orders"], result["released"], result["two_grader_files"]),
                (4, 4, 4),
            )
            one = result["contrasts"]["own_free"]
            self.assertEqual(one["unobserved_changed"], 2)
            self.assertIsNone(one["exact_if_identified"])
            self.assertIsNone(one["estimated_design_se"])
            self.assertAlmostEqual(one["design_mean"], -0.6)
            self.assertEqual(
                result["site_ledger"][ids[0]]["same_orders_masked"]["observed_net"],
                -0.5,
            )
            for field, value in (
                ("reply", {"query": 4, "pass": True}),
                ("votes", dict.fromkeys(audit.RIVALS, [3, 0])),
            ):
                bad = copy.deepcopy(a)
                bad["sites"][ids[0]][field] = value
                with self.assertRaises(ValueError):
                    audit.score(api, q, bad, paid, free)
            bad = copy.deepcopy(a)
            bad["sites"][ids[-1]]["votes"] = dict.fromkeys(audit.RIVALS, [2, 0])
            with self.assertRaises(ValueError):
                audit.score(api, q, bad, paid, free)

    def test_actual_frozen_public_code_commits_minimal_synthetic_queue(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            q = {
                "schema": "h1-community-queue/1",
                "split": "holdout",
                "local_fields": FIELDS,
                "context_fields": ["product_count"],
                "sites": {
                    "x": {"local": [[1.0, 0.55] for _ in range(8)], "context": [8]}
                },
            }
            with h1_modules(KIT) as (_, api, _):
                api.write(root / "queue.json", q)
            first = freeze(KIT, root / "queue.json", root / "run")
            self.assertEqual(first, freeze(KIT, root / "queue.json", root / "run"))
            self.assertFalse((root / "data/holdout-archive.json").exists())


if __name__ == "__main__":
    unittest.main()

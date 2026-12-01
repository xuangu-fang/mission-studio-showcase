"""Public tests use artificial locations, independent verdicts and a fake one-bit service."""

import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import reference_policy
import reviewer_policy as api


def tiny(split="holdout"):
    fields = ["confidence_mean", "map_coverage"]
    q = {
        "schema": "h1-community-queue/1",
        "split": split,
        "local_fields": fields,
        "context_fields": ["demo"],
        "sites": {
            split + "-001": {"local": [[0.55, 1.0] for _ in range(8)], "context": [0.1]}
        },
    }
    g = ["passes"] * 8
    a = {
        "schema": "h1-community-archive/1",
        "split": split,
        "queue_sha256": api.checksum(q),
        "sites": {
            split + "-001": {
                "provider": g.copy(),
                "grader_a": g.copy(),
                "grader_b": g.copy(),
            }
        },
    }
    a["sites"][split + "-001"]["grader_b"][2] = "insufficient_coverage"
    return q, a


def submission(queue, query, low, high):
    return {
        "schema": "h1-community-submission/1",
        "queue_sha256": api.checksum(queue),
        "sites": {
            k: {"query": query, "if_low": low.copy(), "if_high": high.copy()}
            for k in queue["sites"]
        },
    }


class InterfaceTest(unittest.TestCase):
    def test_binding_separation_timing_and_independent_fee(self):
        q, archive = tiny()
        low = [False] * 8
        high = low.copy()
        high[2] = True
        proposal = submission(q, 3, low, high)
        paid = api.commit(q, proposal)
        free = api.commit(q, submission(q, None, low, low))
        with self.assertRaisesRegex(ValueError, "consumes"):
            corrupt = copy.deepcopy(proposal)
            corrupt["sites"]["holdout-001"]["if_low"][0] = True
            api.commit(q, corrupt)
        with self.assertRaisesRegex(ValueError, "slot two"):
            corrupt = copy.deepcopy(proposal)
            corrupt["sites"]["holdout-001"]["if_high"][1] = True
            api.commit(q, corrupt)
        with self.assertRaisesRegex(ValueError, "unpaid"):
            api.commit(q, submission(q, None, low, high))
        for invalid in (True, 1, 2, 9):
            with self.assertRaisesRegex(ValueError, "ineligible"):
                api.commit(q, submission(q, invalid, low, high))
        seen = []
        self.assertEqual(
            api.replay(
                proposal["sites"]["holdout-001"], lambda j: (seen.append(j), True)[1]
            ),
            high,
        )
        self.assertEqual(seen, [3])
        self.assertEqual(
            api.replay(
                free["submission"]["sites"]["holdout-001"],
                lambda _: self.fail("unpaid read"),
            ),
            low,
        )
        report = api.score(q, archive, paid, free)
        case = report["site_ledger"]["holdout-001"]["submitted"]
        self.assertEqual([g["net_tenths"] for g in case["graders"]], [9, -21])
        self.assertEqual(case["net_twentieths"], -12)
        self.assertAlmostEqual(report["totals"]["submitted"]["mean_net"], -0.6)
        self.assertEqual(
            report["totals"]["submitted"]["grader_opinions"]["insufficient_coverage"], 1
        )
        self.assertEqual(report["totals"]["same_orders_masked"]["fee"], 0.1)
        # The former mutable input cannot alter a committed action.
        proposal["sites"]["holdout-001"]["if_high"][2] = False
        self.assertTrue(api.open_commit(q, paid)["holdout-001"]["if_high"][2])
        corrupt = copy.deepcopy(paid)
        corrupt["submission"]["sites"]["holdout-001"]["query"] = 4
        with self.assertRaisesRegex(ValueError, "commitment"):
            api.score(q, archive, corrupt, free)
        other = copy.deepcopy(q)
        other["sites"]["holdout-001"]["context"][0] = 0.2
        with self.assertRaisesRegex(ValueError, "another queue"):
            api.open_commit(other, free)

    def test_mask_preserves_actions_that_never_depended_on_the_return(self):
        q, a = tiny()
        free = [False] * 8
        lo = [False, True, False, False, True, False, False, False]
        hi = lo.copy()
        hi[2] = True
        result = api.score(
            q,
            a,
            api.commit(q, submission(q, 3, lo, hi)),
            api.commit(q, submission(q, None, free, free)),
        )
        self.assertEqual(result["totals"]["same_orders_masked"]["released"], 2)
        self.assertEqual(result["totals"]["submitted"]["released"], 3)
        independent = api.commit(q, submission(q, None, hi, hi))
        paid = api.commit(q, submission(q, 3, lo, hi))
        base = api.commit(q, submission(q, None, free, free))
        other = api.score(q, a, paid, base, independent)
        self.assertEqual(other["masked_default_commit_id"], independent["commit_id"])
        self.assertEqual(other["totals"]["free"]["released"], 0)
        self.assertEqual(other["totals"]["same_orders_masked"]["released"], 3)
        with self.assertRaisesRegex(ValueError, "comparator bought"):
            api.score(q, a, paid, base, paid)

    def test_reference_plans_in_a_directory_with_no_holdout_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "data"
            for split in api.SPLITS:
                q, a = tiny(split)
                api.write(folder / (split + "-free.json"), q)
                if split != "holdout":
                    api.write(folder / (split + "-archive.json"), a)
            script = Path(reference_policy.__file__).resolve()
            subprocess.run(
                [
                    sys.executable,
                    "-S",
                    str(script),
                    "--data",
                    str(folder),
                    "--out",
                    str(root / "plans"),
                ],
                cwd=root,
                check=True,
                capture_output=True,
            )
            free = api.read(root / "plans/free-plan.json")
            api.open_commit(q, api.commit(q, free))
            self.assertFalse((folder / "holdout-archive.json").exists())


if __name__ == "__main__":
    unittest.main()

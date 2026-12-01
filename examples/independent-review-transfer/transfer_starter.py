"""Run the unmodified public H1 policy on a second free queue, using only the standard library."""

import argparse
import hashlib
import importlib.util
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

H1_SHA = "66b50c9bfb8fdfc0fab387123faf3b325821c921dcb020bb1f27886ac93a50ab"
FIELDS = ["map_coverage", "confidence_mean"]


@contextmanager
def h1_modules(kit):
    if hashlib.sha256(kit.read_bytes()).hexdigest() != H1_SHA:
        raise ValueError("expected the fixed public H1 release")
    with ZipFile(kit) as z, TemporaryDirectory() as folder:
        loaded = {}
        previous = {}
        try:
            for name in ("reviewer_policy", "reference_policy"):
                target = Path(folder) / (name + ".py")
                target.write_bytes(z.read(name + ".py"))
                spec = importlib.util.spec_from_file_location(name, target)
                module = importlib.util.module_from_spec(spec)
                previous[name] = sys.modules.get(name)
                sys.modules[name] = module
                spec.loader.exec_module(module)
                loaded[name] = module
            yield z, loaded["reviewer_policy"], loaded["reference_policy"]
        finally:
            for name, before in previous.items():
                if before is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = before


def freeze(kit, queue_path, output):
    with h1_modules(kit) as (z, api, reference):
        q = api.read(queue_path)
        api.queue_ok(q)
        if (
            q["split"] != "holdout"
            or q["local_fields"] != FIELDS
            or q["context_fields"] != ["product_count"]
            or any(r["context"] != [8] for r in q["sites"].values())
        ):
            raise ValueError("expected the two map measurements and eight products")

        def data(name):
            return json.loads(z.read("data/" + name + ".json"))

        # The original training and selection routines take their complete original inputs.
        # No unpaid held-out labels from either dataset enter these calls.
        _, _, selected = reference.submissions(
            *(
                data(n)
                for n in (
                    "fit-free",
                    "fit-archive",
                    "development-free",
                    "development-archive",
                    "holdout-free",
                )
            )
        )
        manifest = json.loads(z.read("manifest.json"))
        if selected != manifest["example"]["selection"] or (
            selected["selected_cutoff"],
            selected["selected_band"],
        ) != (2 / 3, 0.1):
            raise ValueError("the source training or operating point changed")
        receipts = {}
        for name, band in (("free", None), ("paid", selected["selected_band"])):
            plan = {
                "schema": "h1-community-submission/1",
                "queue_sha256": api.checksum(q),
                "sites": reference.planned(
                    q,
                    selected["rates_by_bin_free_low_high"],
                    selected["selected_cutoff"],
                    band,
                ),
            }
            receipts[name] = api.commit(q, plan)
            api.write(output / (name + "-commit.json"), receipts[name])
        doc = {
            "schema": "public-starter-transfer-freeze/1",
            "h1_kit_sha256": H1_SHA,
            "selection_sha256": api.checksum(selected),
            "queue_sha256": api.checksum(q),
            "receipts": {k: r["commit_id"] for k, r in receipts.items()},
        }
        api.write(output / "starter-receipt.json", doc)
        return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--h1-kit", required=True, type=Path)
    parser.add_argument("--queue", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(freeze(args.h1_kit, args.queue, args.output), indent=2))

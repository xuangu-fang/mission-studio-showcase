"""Verify the public H1 release and reproduce its submitted scores in a fresh directory."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


EXAMPLES = (
    "README.md",
    "reference_policy.py",
    "reviewer_policy.py",
    "test_contract.py",
    "verify_package.py",
)
COHORTS = {"fit": 68, "development": 39, "holdout": 88}
DATA = {
    f"data/{split}-{kind}.json" for split in COHORTS for kind in ("free", "archive")
}
WITHHELD = "data/holdout-archive.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(package, examples):
    names = set(EXAMPLES) | DATA
    with ZipFile(package) as kit, TemporaryDirectory() as scratch:
        work = Path(scratch)
        require(
            sorted(kit.namelist()) == sorted(names | {"manifest.json"}),
            "unexpected ZIP members",
        )
        require(
            sum(f.file_size for f in kit.infolist()) <= 8_000_000,
            "unexpected release size",
        )
        manifest = json.loads(kit.read("manifest.json"))
        require(
            set(manifest)
            == {
                "schema",
                "protocol",
                "measurement_amendment",
                "measurement_version",
                "split_sites",
                "sha256",
                "example",
            },
            "unexpected manifest fields",
        )
        require(
            (
                manifest["schema"],
                manifest["protocol"],
                manifest["measurement_amendment"],
                manifest["measurement_version"],
                manifest["split_sites"],
            )
            == ("h1-community-package/1", "06e6607", "c5fe526", "1.1", COHORTS),
            "unrecognized H1 version",
        )
        require(set(manifest["sha256"]) == names, "manifest does not cover all files")
        for name in sorted(names):
            blob = kit.read(name)
            require(
                hashlib.sha256(blob).hexdigest() == manifest["sha256"][name],
                f"SHA-256 mismatch for {name}",
            )
            if name in EXAMPLES:
                require(
                    (examples / name).read_bytes() == blob,
                    f"{name} differs from the reference source copy",
                )
            if name in DATA:
                document = json.loads(blob)
                split = document["split"]
                require(
                    f"data/{split}-" in name
                    and set(document["sites"])
                    == {f"{split}-{n:03d}" for n in range(1, COHORTS[split] + 1)},
                    f"wrong public cohort in {name}",
                )
            if name != WITHHELD:
                target = work / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(blob)

        def run(*arguments):
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            subprocess.run(
                [sys.executable, "-B", "-S", *arguments],
                cwd=work,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )

        run("-m", "unittest", "-v", "test_contract")
        run("reference_policy.py", "--data", "data", "--out", "trial")
        for policy in ("paid", "free"):
            run(
                "reviewer_policy.py",
                "commit",
                "--queue",
                "data/holdout-free.json",
                "--submission",
                f"trial/{policy}-plan.json",
                "--out",
                f"trial/{policy}-commit.json",
            )
        require(
            not (work / WITHHELD).exists(), "holdout archive present during planning"
        )
        (work / WITHHELD).write_bytes(kit.read(WITHHELD))
        run(
            "reviewer_policy.py",
            "score",
            "--queue",
            "data/holdout-free.json",
            "--archive",
            WITHHELD,
            "--paid-commit",
            "trial/paid-commit.json",
            "--free-commit",
            "trial/free-commit.json",
            "--out",
            "trial/score.json",
        )
        selected = json.loads((work / "trial/selection.json").read_bytes())
        scored = json.loads((work / "trial/score.json").read_bytes())
        summary = {
            k: scored[k]
            for k in (
                "archive_sha256",
                "queue_sha256",
                "paid_commit_id",
                "free_commit_id",
                "masked_default_commit_id",
                "totals",
                "submitted_minus",
            )
        }
        require(
            manifest["example"] == {"selection": selected, "scored": summary},
            "reference scores or commitments differ from the manifest",
        )
        require(
            len(scored["site_ledger"]) == COHORTS["holdout"],
            "incomplete individual score ledger",
        )
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument(
        "--examples", type=Path, default=Path(__file__).resolve().parent
    )
    args = parser.parse_args()
    summary = verify(args.package, args.examples)
    print(
        json.dumps(
            {
                "orders": summary["totals"]["submitted"]["orders"],
                "submitted_minus": summary["submitted_minus"],
            },
            indent=2,
        )
    )

"""Recreate the transfer starter commitment and its partial-audit scores in a new directory."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from transfer_starter import H1_SHA

SOURCES = (
    "README.md",
    "transfer_starter.py",
    "score_transfer.py",
    "test_transfer.py",
    "verify_release.py",
)
FILES = (
    "transfer-free.json",
    "transfer-audit.json",
    "transfer-timing.json",
    "starter-receipt.json",
    "reference.json",
)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def verify(h1, kit, examples):
    h1 = h1.resolve()
    check(hashlib.sha256(h1.read_bytes()).hexdigest() == H1_SHA, "wrong H1 ZIP")
    with ZipFile(kit) as z, TemporaryDirectory() as temp:
        work = Path(temp)
        names = set(SOURCES + FILES)
        check(
            sorted(z.namelist()) == sorted(names | {"manifest.json"})
            and sum(f.file_size for f in z.infolist()) < 6_000_000,
            "invalid transfer release members",
        )
        m = json.loads(z.read("manifest.json"))
        check(
            set(m) == {"schema", "protocol_commit", "h1_kit_sha256", "sha256"}
            and m["schema"] == "public-starter-transfer-package/1"
            and m["protocol_commit"] == "ea22c94"
            and m["h1_kit_sha256"] == H1_SHA
            and set(m["sha256"]) == names,
            "invalid transfer manifest",
        )
        for name in sorted(names):
            value = z.read(name)
            check(
                hashlib.sha256(value).hexdigest() == m["sha256"][name],
                "changed " + name,
            )
            if name in SOURCES:
                check(
                    value == (examples / name).read_bytes(), "source mismatch: " + name
                )
            if name in SOURCES or name == "transfer-free.json":
                (work / name).write_bytes(value)
        timing = json.loads(z.read("transfer-timing.json"))
        expected_times = {
            "frozen_utc",
            "executed_utc",
            "executed_before_first_external_grader_request",
            "first_original_provider_request_utc",
            "first_original_external_grader_request_utc",
            "committed_before_first_provider_request",
            "committed_before_first_external_grader_request",
        }
        check(set(timing) == expected_times, "missing original chronology")
        frozen = datetime.fromisoformat(timing["frozen_utc"])
        for role in ("provider", "external_grader"):
            first = datetime.fromisoformat(
                timing["first_original_" + role + "_request_utc"]
            )
            flag = timing["committed_before_first_" + role + "_request"]
            check(
                frozen.tzinfo is not None
                and first.tzinfo is not None
                and type(flag) is bool
                and flag == (frozen < first),
                "incorrect chronology claim",
            )
        executed = datetime.fromisoformat(timing["executed_utc"])
        external = datetime.fromisoformat(
            timing["first_original_external_grader_request_utc"]
        )
        check(
            executed.tzinfo is not None
            and frozen <= executed
            and type(timing["executed_before_first_external_grader_request"]) is bool
            and timing["executed_before_first_external_grader_request"]
            == (executed < external),
            "incorrect execution or grading chronology",
        )
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env["H1_POLICY_KIT"] = str(h1)

        def run(*args):
            subprocess.run(
                [sys.executable, "-B", "-S", *map(str, args)],
                cwd=work,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )

        run("-m", "unittest", "-v", "test_transfer")
        run(
            "transfer_starter.py",
            "--h1-kit",
            h1,
            "--queue",
            "transfer-free.json",
            "--output",
            "plans",
        )
        check(
            not (work / "transfer-audit.json").exists(),
            "partial H2 answers reached planning",
        )
        check(
            json.loads((work / "plans/starter-receipt.json").read_bytes())
            == json.loads(z.read("starter-receipt.json")),
            "different policy commitment",
        )
        (work / "transfer-audit.json").write_bytes(z.read("transfer-audit.json"))
        run(
            "score_transfer.py",
            "--h1-kit",
            h1,
            "--queue",
            "transfer-free.json",
            "--audit",
            "transfer-audit.json",
            "--paid-commit",
            "plans/paid-commit.json",
            "--free-commit",
            "plans/free-commit.json",
            "--output",
            "plans/score.json",
        )
        actual = json.loads((work / "plans/score.json").read_bytes())
        summary = {k: v for k, v in actual.items() if k != "site_ledger"}
        check(
            summary == json.loads(z.read("reference.json")),
            "the partial audit no longer reproduces",
        )
        return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--h1-kit", type=Path, required=True)
    p.add_argument("--package", type=Path, required=True)
    p.add_argument("--examples", type=Path, default=Path(__file__).resolve().parent)
    a = p.parse_args()
    print(json.dumps(verify(a.h1_kit, a.package, a.examples), indent=2))

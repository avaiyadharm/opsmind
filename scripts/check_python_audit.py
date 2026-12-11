"""Fail CI when a Python advisory is absent from the time-limited inventory."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("policy", type=Path)
    args = parser.parse_args()

    report = json.loads(args.report.read_text())
    policy = json.loads(args.policy.read_text())
    expired = datetime.now(timezone.utc).date().isoformat() >= policy["review_by"]
    problems = []
    acknowledged = 0
    for dependency in report["dependencies"]:
        name = dependency["name"].lower().replace("_", "-")
        if "skip_reason" in dependency:
            problems.append(f"{name}: audit skipped ({dependency['skip_reason']})")
            continue
        version = dependency["version"]
        exception = policy["packages"].get(name, {})
        for advisory in dependency["vulns"]:
            identifier = advisory["id"]
            limited_exception = (
                exception.get("version") == version
                and identifier in exception.get("advisories", {})
                and bool(exception.get("reason"))
            )
            if limited_exception and not expired:
                acknowledged += 1
                continue
            status = "expired exception" if limited_exception else "new advisory"
            problems.append(f"{name}=={version} {identifier}: {status}")

    for problem in problems:
        print(problem)
    print(f"Python audit: {acknowledged} documented exceptions, {len(problems)} blocking findings.")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())

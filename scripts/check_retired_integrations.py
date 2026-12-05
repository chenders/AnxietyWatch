#!/usr/bin/env python3
"""Reject retired device integration references in the current tracked tree."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RETIRED = "ou" + "ra"
REFERENCE = re.compile(r"(?<![a-z])" + RETIRED, re.IGNORECASE)
HISTORICAL_RECORDS = {
    "docs/pr16-visuals/ambiguity-analysis.md",
    "docs/pr16-visuals/iter-log.md",
    "docs/pr16-visuals/reviews/newcomer-composition-critic-iter1.md",
    "docs/pr16-visuals/reviews/newcomer-composition-final.md",
    "docs/pr16-visuals/reviews/newcomer-composition-iter1.md",
    "docs/pr16-visuals/reviews/newcomer-composition-iter2.md",
    "docs/pr16-visuals/reviews/newcomer-composition-iter3.md",
    "docs/pr16-visuals/reviews/preimplementation-newcomer.md",
    "docs/pr16-visuals/reviews/preimplementation-technical.md",
    "docs/pr16-visuals/reviews/technical-accuracy-iter1.md",
    "docs/pr16-visuals/reviews/technical-accuracy-iter2.md",
    "docs/pr16-visuals/reviews/technical-accuracy-iter3.md",
    "docs/pr16-visuals/reviews/visual-director-iter1.md",
    "docs/pr16-visuals/reviews/visual-director-iter2.md",
    "docs/pr16-visuals/reviews/visual-director-iter3.md",
}
ARCHIVE_BANNER = (
    f"> **ARCHIVE ONLY — SUPERSEDED:** {RETIRED.capitalize()} is permanently retired, not planned or deferred. "
    "This mixed-scope PR #16 record is retained solely as history; its old integration claims, "
    "instructions, and approvals are not current product authority.\n\n"
)
RETIREMENT_RULE = (
    f"Owner decision: {RETIRED.capitalize()} is permanently retired, not deferred or planned. Do not add\n"
    "its integration, OAuth/configuration, schemas, assets, or proposals. Existing\n"
    "server data remains untouched; migration revision identities remain historical\n"
    "compatibility only. Run `python3 scripts/check_retired_integrations.py` before shipping.\n"
)
MIGRATION_HISTORY_NAME = f"server/alembic/versions/8d7458bd88ef_add_delta_sync_and_{RETIRED}_schemas.py"


def violations(name: str, content: str) -> list[str]:
    """Only exact historical records and the exact retirement rule are exempt."""
    errors = []
    if name != MIGRATION_HISTORY_NAME and REFERENCE.search(name):
        errors.append(f"{name}: retired integration path")
    if name in HISTORICAL_RECORDS:
        if not content.startswith(ARCHIVE_BANNER):
            errors.append(f"{name}: missing archive-only superseded banner")
        return errors
    if name == "AGENTS.md":
        content = content.replace(RETIREMENT_RULE, "")
    for number, line in enumerate(content.splitlines(), 1):
        if REFERENCE.search(line):
            errors.append(f"{name}:{number}: retired integration reference")
    return errors


def main() -> int:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, check=True,
    )
    errors = []
    for name in sorted(set(result.stdout.decode().split("\0")) - {""}):
        path = ROOT / name
        if not path.is_file():
            continue  # Deleted tracked files are absent from the current tree.
        content = path.read_bytes().decode("utf-8", errors="replace")
        errors.extend(violations(name, content))
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Retired integration check passed: current tree contains no active references.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

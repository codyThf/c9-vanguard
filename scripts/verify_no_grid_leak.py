#!/usr/bin/env python3
"""Strict anti-leak compliance guard for Sky's The Limit 2026 GRID Data License.

Verifies that ZERO licensed GRID files (.zst, .jsonl, meta/*.csv, series.csv,
local DuckDB/SQLite/Parquet caches, or raw event dumps) are tracked, staged,
or present in committable paths inside this repository.

Exit code 0 = CLEAN. Exit code 1 = VIOLATION DETECTED.
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

FORBIDDEN_EXTS = {
    ".zst",
    ".jsonl",
    ".parquet",
    ".duckdb",
    ".sqlite",
    ".sqlite3",
    ".db",
}

FORBIDDEN_PATH_PATTERNS = [
    re.compile(r"(^|/)stl-hackathon-2026-grid-starter(/|$)", re.I),
    re.compile(r"(^|/)grid-data(/|$)", re.I),
    re.compile(r"(^|/)val-ability-supplements(/|$)", re.I),
    re.compile(r"(^|/)events_\d+_grid", re.I),
    re.compile(r"(^|/)\.local_cache(/|$)", re.I),
    re.compile(r"(^|/)meta/(teams|players|tournaments|characters|games|rosters)\.csv$", re.I),
    re.compile(r"(^|/)(val|lol)/series\.csv$", re.I),
]

# Raw GRID envelope keys that must never appear in committed JSON files
FORBIDDEN_RAW_GRID_KEYS = {
    "sequenceNumber",
    "correlationId",
    "seriesStateDelta",
    "includesFullState",
    "grid_event_id",
    "frame_before",
    "frame_after",
}

MAX_JSON_BYTES = 2 * 1024 * 1024  # 2 MB cap on any committed JSON aggregate excerpt


def get_git_files() -> list[str]:
    files: set[str] = set()
    for cmd in (
        ["git", "ls-files"],
        ["git", "diff", "--cached", "--name-only"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    ):
        res = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                line = line.strip()
                if line:
                    files.add(line)
    return sorted(files)


def inspect_json_for_raw_grid(path: pathlib.Path) -> list[str]:
    issues: list[str] = []
    size = path.stat().st_size
    if size > MAX_JSON_BYTES:
        issues.append(f"{path.relative_to(REPO_ROOT)}: JSON exceeds {MAX_JSON_BYTES} bytes ({size} bytes)")
        return issues
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return issues
    for key in FORBIDDEN_RAW_GRID_KEYS:
        if f'"{key}"' in raw:
            issues.append(f"{path.relative_to(REPO_ROOT)}: contains forbidden raw GRID key '{key}'")
    return issues


def main() -> int:
    violations: list[str] = []
    candidates = get_git_files()

    for rel in candidates:
        p = REPO_ROOT / rel
        if p.suffix.lower() in FORBIDDEN_EXTS:
            violations.append(f"FORBIDDEN EXTENSION: {rel}")
            continue
        for pat in FORBIDDEN_PATH_PATTERNS:
            if pat.search(rel):
                violations.append(f"FORBIDDEN PATH PATTERN ({pat.pattern}): {rel}")
                break
        if p.exists() and p.is_file() and p.suffix.lower() == ".json":
            violations.extend(inspect_json_for_raw_grid(p))

    if violations:
        print("GRID DATA LICENSE LEAK CHECK FAILED:")
        for v in violations:
            print(f"  [VIOLATION] {v}")
        return 1

    print(f"GRID DATA LICENSE CHECK PASSED ({len(candidates)} tracked/untracked committable files verified clean).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

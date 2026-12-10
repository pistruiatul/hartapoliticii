#!/usr/bin/env python3
"""Generate idempotent SQL to fix malformed people.display_name values.

Fixes:
1. Lowercase letters immediately following hyphens in capitalized tokens
   (e.g. 'Iulian-alexandru Muraru' -> 'Iulian-Alexandru Muraru').
2. Reversed 'Surname GivenName(s)' names imported from 281.ro/cdep.ro
   deputies (and any explicitly listed IDs via --flip-id).

Usage (preview):
  docker compose exec -T db mariadb -uroot -proot hartapoliticii -N -B -e "SELECT id, display_name FROM people" \\
    | python3 tools/fix_display_names.py --dry-run

Usage (apply to local DB):
  docker compose exec -T db mariadb -uroot -proot hartapoliticii -N -B -e "SELECT id, display_name FROM people" \\
    | python3 tools/fix_display_names.py \\
    | docker compose exec -T db mariadb -uroot -proot hartapoliticii
"""

import argparse
import re
import sys

_HYPHEN_LOWER_RE = re.compile(r"(?<=-)([^\W\d_])")

# 281.ro deputies/2020 and deputies/2024 initial import ranges (cdep.ro surname-first).
DEFAULT_FLIP_RANGES: tuple[tuple[int, int], ...] = (
    (10855, 10996),
    (11059, 11187),
)
DEFAULT_FLIP_IDS: set[int] = {3517}  # Jinga Ion -> Ion Jinga


def fix_hyphen_casing(name: str) -> str:
    tokens: list[str] = []
    for tok in " ".join(name.split()).split(" "):
        if tok and "-" in tok and tok[0].isupper():
            tok = _HYPHEN_LOWER_RE.sub(lambda m: m.group(1).upper(), tok)
        if tok:
            tokens.append(tok)
    return " ".join(tokens)


def flip_surname_first(name: str) -> str:
    tokens = name.split(" ")
    if len(tokens) < 2:
        return name
    if (
        len(tokens) == 3
        and "-" in tokens[2]
        and "-" not in tokens[0]
        and "-" not in tokens[1]
    ):
        return f"{tokens[2]} {tokens[0]} {tokens[1]}"
    return f"{' '.join(tokens[1:])} {tokens[0]}"


def sql_escape(val: str) -> str:
    return val.replace("\\", "\\\\").replace("'", "\\'")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Print human-readable diff instead of SQL")
    parser.add_argument("--no-flip", action="store_true", help="Only fix hyphen casing; do not flip surname-first rows")
    parser.add_argument("--flip-id", type=int, action="append", default=[], help="Extra person IDs to flip")
    args = parser.parse_args()

    flip_ids = set(DEFAULT_FLIP_IDS) | set(args.flip_id)
    changed = 0
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        if not line or "\t" not in line:
            continue
        raw_id, raw_name = line.split("\t", 1)
        try:
            pid = int(raw_id)
        except ValueError:
            continue

        fixed = fix_hyphen_casing(raw_name)
        if not args.no_flip:
            in_range = any(lo <= pid <= hi for lo, hi in DEFAULT_FLIP_RANGES)
            if in_range or pid in flip_ids:
                fixed = flip_surname_first(fixed)

        if fixed != raw_name:
            changed += 1
            if args.dry_run:
                print(f"{pid}\t{raw_name}  ->  {fixed}")
            else:
                print(f"UPDATE people SET display_name = '{sql_escape(fixed)}' WHERE id = {pid};")

    if args.dry_run:
        print(f"--- Total changes: {changed} ---", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

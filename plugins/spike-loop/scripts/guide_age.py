#!/usr/bin/env python3
"""Age of the architecture guides, for /spike-loop:poc-help, poc-start's Shape step and poc-design (#76).
Standard library, Python 3.9+.

Usage: python3 guide_age.py [--today YYYY-MM-DD] [--max-days N]

Reads the `Checked: YYYY-MM-DD` line of each guide in the plugin's architecture/ folder (next to this
script's folder) and prints two lines, then exits 0:
    guides: oldest checked <date> (<guide>), <n> days ago
    guides: fresh | stale
stale means the oldest Checked date is more than --max-days (default 183, about 6 months) before today.
On a missing folder, no guides, or a guide without a valid Checked date, prints one
"guides: could not check (<reason>)" line and exits 3. Writes nothing. --today replaces the clock, for tests.
"""
import argparse
import datetime
import re
import sys
from pathlib import Path

CHECKED_RE = re.compile(r"^Checked: (\d{4}-\d{2}-\d{2})\s*$", re.M)
DEFAULT_MAX_DAYS = 183
GUIDES = Path(__file__).resolve().parent.parent / "architecture"


class Stop(Exception):
    pass


def oldest(folder):
    """(date, guide name) of the oldest Checked date among the guides in folder."""
    if not folder.is_dir():
        raise Stop("no architecture folder")
    found = []
    for path in sorted(folder.glob("*.md")):
        m = CHECKED_RE.search(path.read_text(encoding="utf-8"))
        if not m:
            raise Stop("%s has no Checked: date" % path.name)
        try:
            found.append((datetime.date.fromisoformat(m.group(1)), path.stem))
        except ValueError:
            raise Stop("%s has an invalid Checked: date" % path.name)
    if not found:
        raise Stop("no guides")
    return min(found)


def report(folder, today, max_days):
    day, name = oldest(folder)
    age = (today - day).days
    if age < 0:
        raise Stop("%s is checked in the future (%s)" % (name, day.isoformat()))
    return ["guides: oldest checked %s (%s), %d days ago" % (day.isoformat(), name, age),
            "guides: %s" % ("stale" if age > max_days else "fresh")]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--today", help="YYYY-MM-DD, replaces the clock (tests)")
    ap.add_argument("--max-days", type=int, default=DEFAULT_MAX_DAYS)
    ap.add_argument("--dir", help=argparse.SUPPRESS)  # another guides folder, for tests
    args = ap.parse_args(argv)
    try:
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
        lines = report(Path(args.dir) if args.dir else GUIDES, today, args.max_days)
    except (Stop, ValueError, OSError) as exc:
        print("guides: could not check (%s)" % exc)
        return 3
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
find_companies.py - list every company that has emailed you, from a Gmail Takeout export.

Runs entirely on your computer. Uses only Python's standard library (no installs,
no network). Reads only the email HEADERS (From, Subject, Date, labels) - message
bodies are skipped, never parsed or stored.

Usage:
    python3 find_companies.py "All mail Including Spam and Trash.mbox"
    python3 find_companies.py mail.mbox --out companies.csv --keep-subjects

Output: a CSV with one row per sending domain, which you can open in Excel,
LibreOffice or Numbers.

Raw subject lines are NOT written unless you pass --keep-subjects.
"""

import argparse
import csv
import sys

from forgetme.analysis import Aggregator, company_rows, iter_headers


def main():
    ap = argparse.ArgumentParser(description="List companies that have emailed you, from a Gmail Takeout .mbox file.")
    ap.add_argument("mbox", help="Path to the .mbox file from Google Takeout")
    ap.add_argument("--out", default="companies.csv", help="Output CSV file (default: companies.csv)")
    ap.add_argument("--keep-subjects", action="store_true",
                    help="Include up to 3 example subject lines per company in the CSV (off by default)")
    ap.add_argument("--no-subjects", action="store_true",
                    help="Accepted for compatibility; subjects are already left out by default")
    ap.add_argument("--include-personal", action="store_true",
                    help="Also list webmail domains like gmail.com (mail from individual people)")
    ap.add_argument("--me", nargs="*", default=[],
                    help="Your own email addresses, so mail you sent is skipped (Sent mail is skipped automatically)")
    args = ap.parse_args()

    agg = Aggregator(my_addresses=args.me,
                     include_personal=args.include_personal,
                     keep_subjects=args.keep_subjects)
    try:
        with open(args.mbox, "rb") as f:
            for headers in iter_headers(f):
                agg.add(headers)
                if agg.total % 5000 == 0:
                    print(f"  ...{agg.total:,} messages read", file=sys.stderr)
    except FileNotFoundError:
        sys.exit(f"File not found: {args.mbox}")

    rows = company_rows(agg)
    fields = [k for k in rows[0].keys() if k != "key"] if rows else ["domain"]
    with open(args.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    likely = sum(1 for r in rows if r["likely_account"] == "yes")
    print()
    print(f"Messages read:                {agg.total:,}")
    print(f"Skipped (sent by you):        {agg.skipped_sent:,}")
    print(f"Skipped (individual people):  {agg.skipped_personal:,}")
    print(f"Companies/domains found:      {len(rows):,}")
    print(f"  ...with signs of an account: {likely:,}")
    print(f"\nSaved to: {args.out}")


if __name__ == "__main__":
    main()

"""Illustrative storage cost worksheet. Every price is an INPUT you supply; none is built in.

    python scripts/phase6_cost_worksheet.py --inputs pricing.json --stored-gb 500 --egress-gb 200 \
        --puts-per-month 400000 --gets-per-month 2000000 --versioning-overhead 0.1

`pricing.json` holds one object per provider (copy docs/architecture/provider_pricing_inputs.template.json,
fill it from the provider's OWN price page, and record the page URL and the date you read it). The
script refuses to calculate with a missing/null price: a guess is worse than a blank.

The result is an ESTIMATE of the provider's bill for the scenario you typed. It is not a quote, it
does not model taxes, free tiers you did not enter, request tiers or currency conversion, and it is
not what the platform's internal usage figures (originals-only quota) will say. Use measured bytes
(`afm usage ...` / the Storage page / phase6_benchmark.py output) for --stored-gb where you can.

Units: 1 GB = 10^9 bytes (decimal) unless --binary is given (then 2^30). State your provider's rule
in the inputs file (`gb_definition`).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REQUIRED = (
    "storage_per_gb_month",
    "egress_per_gb",
    "put_per_1000",
    "get_per_1000",
    "min_billable_gb",
    "min_retention_days",
    "free_egress_fraction_of_stored",
)
INFO = ("region", "source_url", "source_date", "currency", "gb_definition", "notes")


def estimate(
    p: dict,
    stored_gb: float,
    egress_gb: float,
    puts: int,
    gets: int,
    overhead: float,
    restore_gb: float,
    retention_days: int,
) -> dict:
    billable_gb = max(stored_gb * (1 + overhead), p["min_billable_gb"])
    free_egress = stored_gb * p["free_egress_fraction_of_stored"]
    paid_egress = max(egress_gb - free_egress, 0.0)
    storage = billable_gb * p["storage_per_gb_month"]
    egress = paid_egress * p["egress_per_gb"]
    requests = puts / 1000 * p["put_per_1000"] + gets / 1000 * p["get_per_1000"]
    restore = restore_gb * p["egress_per_gb"]  # a full restore is egress from this provider
    early = (
        billable_gb
        * p["storage_per_gb_month"]
        * max(p["min_retention_days"] - retention_days, 0)
        / 30
        if retention_days < p["min_retention_days"]
        else 0.0
    )
    return {
        "billable_gb": round(billable_gb, 3),
        "storage": round(storage, 2),
        "egress": round(egress, 2),
        "requests": round(requests, 2),
        "monthly_total": round(storage + egress + requests, 2),
        "one_time_full_restore_egress": round(restore, 2),
        "early_deletion_charge_if_deleted_at_retention_days": round(early, 2),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--inputs", required=True, type=Path)
    p.add_argument(
        "--stored-gb",
        type=float,
        required=True,
        help="measured stored volume (originals + derivatives)",
    )
    p.add_argument(
        "--egress-gb", type=float, required=True, help="expected monthly download volume"
    )
    p.add_argument("--puts-per-month", type=int, required=True)
    p.add_argument("--gets-per-month", type=int, required=True)
    p.add_argument(
        "--versioning-overhead", type=float, default=0.0, help="extra fraction kept as old versions"
    )
    p.add_argument(
        "--restore-gb",
        type=float,
        default=None,
        help="size of a full restore (default: stored volume)",
    )
    p.add_argument(
        "--retention-days", type=int, default=30, help="how long an object lives before deletion"
    )
    args = p.parse_args(argv)

    data = json.loads(args.inputs.read_text(encoding="utf-8"))
    providers = data.get("providers", data)
    rows, problems = [], []
    for name, spec in providers.items():
        missing = [k for k in REQUIRED if not isinstance(spec.get(k), (int, float))]
        undocumented = [k for k in ("source_url", "source_date", "region") if not spec.get(k)]
        if missing or undocumented:
            problems.append(
                f"{name}: missing price inputs {missing}; missing source fields {undocumented}"
            )
            continue
        est = estimate(
            spec,
            args.stored_gb,
            args.egress_gb,
            args.puts_per_month,
            args.gets_per_month,
            args.versioning_overhead,
            args.restore_gb if args.restore_gb is not None else args.stored_gb,
            args.retention_days,
        )
        rows.append((name, spec, est))
    if problems:
        print("cannot calculate - fill these in from the provider's price page:", file=sys.stderr)
        for line in problems:
            print("  - " + line, file=sys.stderr)
        return 2
    print(
        f"scenario: stored {args.stored_gb} GB, egress {args.egress_gb} GB/month, {args.puts_per_month} PUT + "
        f"{args.gets_per_month} GET per month, versioning overhead {args.versioning_overhead:.0%}"
    )
    for name, spec, est in rows:
        print(
            f"\n{name}  (region {spec['region']}; prices from {spec['source_url']} on {spec['source_date']}; "
            f"currency {spec.get('currency', '?')})"
        )
        for k, v in est.items():
            print(f"  {k:<58s} {v}")
    print(
        "\nEstimate only - not a quote. Compare restore economics and minimum-retention rules before choosing."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

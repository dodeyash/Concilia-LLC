from __future__ import annotations

import argparse

from receipt_worker.health import build_health_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Expense receipt worker")
    parser.add_argument(
        "--health",
        action="store_true",
        help="print a machine-readable health report and exit",
    )
    args = parser.parse_args()

    if args.health:
        print(build_health_report().model_dump_json())
        return

    parser.error("no command supplied; use --health")


if __name__ == "__main__":
    main()

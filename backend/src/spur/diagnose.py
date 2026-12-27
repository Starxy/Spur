"""Seed a scope or run one explicitly selected R17 diagnosis, never a queue."""

import argparse

from spur.diagnosis.executor import default_executor
from spur.diagnosis.service import diagnose, grant_demo
from spur.persistence import check_migration, database_url, make_engine
from spur.projects.development import development_only


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    grant = actions.add_parser("grant", help="Seed one synthetic owner's data-role grant.")
    grant.add_argument("task")
    grant.add_argument("--log-rev", required=True)
    grant.add_argument("--first", type=int, required=True)
    grant.add_argument("--last", type=int, required=True)
    run = actions.add_parser("run", help="Request one diagnosis for a granted task.")
    run.add_argument("task")
    args = parser.parse_args()
    development_only()
    engine = make_engine(database_url())
    try:
        check_migration(engine)
        if args.action == "grant":
            if not grant_demo(engine, args.task, args.log_rev, first=args.first, last=args.last):
                raise SystemExit("Grant not created. Check the scope and the existing task.")
            print("granted")
        else:
            result = diagnose(engine, args.task, default_executor())
            if result != "candidate":
                raise SystemExit(result)
            print(result)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

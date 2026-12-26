"""Review one existing synthetic task. Never run an executor or submit work."""

import argparse

from spur.acceptance.service import accept_report
from spur.persistence import check_migration, database_url, make_engine
from spur.projects.development import development_only


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task")
    parser.add_argument("--generation", type=int, help="Only accept this attempt.")
    args = parser.parse_args()
    development_only()
    engine = make_engine(database_url())
    try:
        check_migration(engine)
        status = accept_report(engine, args.task, generation=args.generation)
        if status not in ("delivered", "already_delivered"):
            raise SystemExit(status)
        print(status)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

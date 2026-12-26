"""Add the synthetic R17 project once. Re-running never restores access."""

import argparse

from sqlalchemy import text

from spur.persistence import check_migration, database_url, make_engine
from spur.projects.development import development_only


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", choices=["R17"], required=True)
    args = parser.parse_args()
    development_only()
    engine = make_engine(database_url())
    try:
        check_migration(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql("LOCK TABLE project IN SHARE ROW EXCLUSIVE MODE")
            if conn.scalar(text("SELECT EXISTS (SELECT FROM project WHERE NOT synthetic)")):
                raise SystemExit("Use a dedicated development database with synthetic projects only.")
            conn.execute(
                text("""
                    WITH created AS (
                        INSERT INTO project (id, name, synthetic) VALUES (:project, 'R17 合成课题', true)
                        ON CONFLICT (id) DO NOTHING RETURNING id
                    )
                    INSERT INTO project_member (
                        project_id, principal_id, can_register, can_analyze
                    )
                    SELECT id, 'student', true, true FROM created
                """),
                {"project": args.project},
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

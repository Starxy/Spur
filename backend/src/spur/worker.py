"""Run local coverage and optional report acceptance independently of HTTP."""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor, wait

from spur.acceptance.service import accept_next
from spur.coverage import InvalidCSV, check_coverage
from spur.persistence import check_migration, database_url, make_engine
from spur.projects.development import development_only
from spur.research.inquiries.worker import run_analysis_once, run_inquiry_once
from spur.research.runs.review import run_review_once
from spur.research.runs.worker import advance_next
from spur.tasks.queue import CoverageQueue


def run_once(queue: CoverageQueue) -> bool:
    queue.recover()
    attempt = queue.claim()
    if attempt is None:
        return False
    inputs = attempt.sources
    # Never hold a database transaction during CSV parsing.
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            check_coverage, inputs.expected_rev, inputs.expected,
            inputs.predictions_rev, inputs.predictions,
        )
        while not wait([future], timeout=20).done:
            if not queue.renew(attempt):
                return False
        try:
            result = future.result()
        except InvalidCSV as exc:
            result = exc
        return queue.finish(attempt, result)


def run_team_once(engine):
    return run_inquiry_once(engine) or run_review_once(engine)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Recover and check at most one task.")
    parser.add_argument("--accept-reports", action="store_true", help="Also verify and save ready reports.")
    parser.add_argument("--team-reviews", action="store_true", help="Run explicitly requested local team reviews.")
    args = parser.parse_args()
    development_only()
    engine = make_engine(database_url())
    try:
        check_migration(engine)
        queue = CoverageQueue(engine)
        with ThreadPoolExecutor(max_workers=2) as team:
            review = analysis = None
            while True:
                processed = run_once(queue)
                if args.accept_reports:
                    processed = accept_next(engine, queue.project) or processed
                    processed = advance_next(engine, queue.project) or processed
                # A slow inference must not hold up coverage or report delivery.
                if args.team_reviews and (review is None or review.done()):
                    if review is not None:
                        processed = review.result() or processed
                    review = team.submit(run_team_once, engine)
                if args.team_reviews and (analysis is None or analysis.done()):
                    if analysis is not None:
                        processed = analysis.result() or processed
                    analysis = team.submit(run_analysis_once, engine)
                if args.once:
                    if review is not None:
                        review.result()
                    if analysis is not None:
                        analysis.result()
                    return
                if not processed:
                    time.sleep(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

import logging
import os
import signal
from collections.abc import Callable
from threading import Event

from psycopg import OperationalError
from pydantic import ValidationError

from .demo import ExtractionFailed, extract_demo
from .models import Draft
from .repository import Job, Repository

logger = logging.getLogger(__name__)
Extractor = Callable[[str | None, int], dict | None]


def run_one(repository: Repository, extractor: Extractor = extract_demo) -> bool:
    job = repository.claim()
    if job is None:
        return False

    try:
        result = extractor(job.demo_case, job.attempts)
        suggestion = Draft.model_validate(result) if result is not None else None
    except (ValidationError, ExtractionFailed) as exc:
        error = str(exc) if isinstance(exc, ExtractionFailed) else "The model returned invalid event data."
        finish(repository, job, error=error)
    except Exception:
        logger.exception("Extraction failed for capture %s", job.capture_id)
        finish(repository, job, error="Extraction failed. Retry or enter the fields manually.")
    else:
        finish(repository, job, suggestion=suggestion)
    return True


def finish(repository: Repository, job: Job, **result) -> None:
    if not repository.finish(job, **result):
        logger.info("Ignored expired result for capture %s", job.capture_id)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    repository = Repository(os.environ["DATABASE_URL"])
    stop = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())

    while not stop.is_set():
        try:
            if not run_one(repository):
                stop.wait(0.8)
        except OperationalError:
            logger.exception("PostgreSQL unavailable, waiting to reconnect")
            stop.wait(2)


if __name__ == "__main__":
    main()

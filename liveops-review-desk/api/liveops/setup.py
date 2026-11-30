import os

from .demo import CASES, screenshot
from .models import ReviewInput
from .repository import Conflict, Repository


def main() -> None:
    repository = Repository(os.environ["DATABASE_URL"])
    repository.initialize()
    if os.getenv("DEMO_DATA", "1") == "1":
        for case in CASES:
            capture, _ = repository.add_capture(case.filename, "image/png", screenshot(case), case.key)
            if case.approved and not capture.reviewed_at and capture.version == 0:
                try:
                    repository.save_review(capture.id, ReviewInput(version=0, draft=case.draft, approve=True))
                except Conflict:
                    # A concurrent initializer or reviewer already changed this sample.
                    pass


if __name__ == "__main__":
    main()

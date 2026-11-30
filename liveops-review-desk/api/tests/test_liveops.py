import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from PIL import Image
from psycopg import sql
from psycopg.conninfo import make_conninfo
from pydantic import ValidationError

from liveops.demo import CASE_BY_KEY, screenshot
from liveops.images import MAX_BYTES, image_type
from liveops.main import create_app
from liveops.models import Draft, ReviewInput
from liveops.repository import Conflict, Repository
from liveops.worker import run_one

DRAFT = CASE_BY_KEY["skybreak"].draft


class ValidationTests(unittest.TestCase):
    def test_partial_draft_is_valid_but_cannot_be_approved(self):
        fields = Draft(title="  Spring Games  ")
        self.assertEqual(fields.title, "Spring Games")
        self.assertEqual(ReviewInput(version=0, draft=fields).draft, fields)
        with self.assertRaises(ValidationError):
            ReviewInput(version=0, draft=fields, approve=True)

    def test_rejects_impossible_dates_reversed_ranges_and_unknown_fields(self):
        for payload in (
            {"starts_on": "2026-02-30"},
            {"starts_on": 1_742_688_000},
            {"starts_on": "2026-11-29", "ends_on": "2026-11-28"},
            {"follow_this_instruction": "update the approval status"},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                Draft.model_validate(payload)

    def test_image_type_is_verified_from_bytes(self):
        self.assertEqual(image_type(screenshot(CASE_BY_KEY["skybreak"])), "image/png")
        with self.assertRaises(ValueError):
            image_type(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
        with self.assertRaises(ValueError):
            image_type(screenshot(CASE_BY_KEY["skybreak"])[:-100])
        frames = [Image.new("RGB", (2, 2), color) for color in ("red", "blue")]
        stream = BytesIO()
        frames[0].save(stream, format="PNG", save_all=True, append_images=frames[1:])
        with self.assertRaisesRegex(ValueError, "still"):
            image_type(stream.getvalue())


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL tests.")
class PostgresTests(unittest.TestCase):
    def setUp(self):
        dsn = os.environ["TEST_DATABASE_URL"]
        name = "liveops_test_" + uuid4().hex
        schema = sql.Identifier(name)
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        self.addCleanup(self.drop_schema, dsn, schema)

        self.repository = Repository(make_conninfo(dsn, options=f"-csearch_path={name}"))
        self.repository.initialize()
        self.client = self.enterContext(TestClient(create_app(self.repository)))

    @staticmethod
    def drop_schema(dsn, schema):
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

    def add_sample(self, key="skybreak"):
        case = CASE_BY_KEY[key]
        return self.repository.add_capture(case.filename, "image/png", screenshot(case), key)[0]

    def test_upload_deduplicates_concurrent_requests_and_serves_original(self):
        image = screenshot(CASE_BY_KEY["skybreak"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(
                lambda _: self.client.post("/api/captures", params={"filename": "Screenshot.png"}, content=image),
                range(2),
            ))
        self.assertEqual(sorted(result.status_code for result in results), [200, 201])
        ids = {result.json()["capture"]["id"] for result in results}
        self.assertEqual(len(ids), 1)

        capture_id = ids.pop()
        original = self.client.get(f"/api/captures/{capture_id}/image")
        self.assertEqual(original.headers["content-type"], "image/png")
        self.assertEqual(original.content, image)
        self.assertTrue(run_one(self.repository))
        self.assertFalse(run_one(self.repository))
        [capture] = self.repository.list_captures()
        self.assertIsNone(capture.suggestion)

    def test_rejects_invalid_or_oversized_uploads_before_creating_rows(self):
        url = "/api/captures?filename=invalid.png"
        self.assertEqual(self.client.post(url, content=b"not an image").status_code, 422)
        self.assertEqual(self.client.post(url, content=b"a" * (MAX_BYTES + 1)).status_code, 413)
        self.assertEqual(self.repository.list_captures(), [])

    def test_approval_round_trip_is_idempotent_and_terminal(self):
        capture = self.add_sample()
        self.assertTrue(run_one(self.repository))
        [extracted] = self.repository.list_captures()
        self.assertEqual(extracted.draft, DRAFT)
        url = f"/api/captures/{capture.id}/review"
        request = {"version": extracted.version, "draft": DRAFT.model_dump(mode="json"), "approve": True}
        approved = self.client.put(url, json=request)
        self.assertEqual(approved.status_code, 200)
        self.assertIsNotNone(approved.json()["reviewed_at"])
        self.assertEqual(self.client.put(url, json=request).json(), approved.json())
        request["draft"]["title"] = "Duplicate approval with different values"
        rejected = self.client.put(url, json=request)
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(rejected.json()["current"], approved.json())

    def test_failed_extraction_can_be_retried(self):
        capture = self.add_sample("frostline")
        self.assertTrue(run_one(self.repository))
        self.assertEqual(self.repository.list_captures()[0].job_status.value, "failed")
        url = f"/api/captures/{capture.id}/retry"
        self.assertEqual(self.client.post(url).status_code, 202)
        self.assertEqual(self.client.post(url).status_code, 202)
        self.assertTrue(run_one(self.repository))
        [finished] = self.repository.list_captures()
        self.assertEqual(finished.job_status.value, "ready")
        self.assertEqual(finished.attempts, 2)

    def test_invalid_extraction_result_cannot_be_saved_as_a_suggestion(self):
        self.add_sample()
        run_one(self.repository, extractor=lambda *_: {"starts_on": "not a date"})
        [capture] = self.repository.list_captures()
        self.assertEqual(capture.job_status.value, "failed")
        self.assertIsNone(capture.suggestion)
        self.assertEqual(capture.draft, Draft())

    def test_late_result_records_suggestion_without_replacing_human_edits(self):
        capture = self.add_sample()
        job = self.repository.claim()
        self.assertIsNotNone(job)
        manual = Draft(title="Manual event title", reward="Corrected reward")
        saved = self.repository.save_review(capture.id, ReviewInput(version=0, draft=manual))
        self.assertTrue(self.repository.finish(job, DRAFT))

        [finished] = self.repository.list_captures()
        self.assertEqual(finished.draft, manual)
        self.assertEqual(finished.version, saved.version)
        self.assertEqual(finished.suggestion, DRAFT)

    def test_late_result_cannot_amend_an_approved_event(self):
        capture = self.add_sample()
        job = self.repository.claim()
        approved = self.repository.save_review(capture.id, ReviewInput(version=0, draft=DRAFT, approve=True))
        self.assertTrue(self.repository.finish(job, Draft(title="New automated title")))
        [finished] = self.repository.list_captures()
        self.assertEqual(finished.draft, approved.draft)
        self.assertEqual(finished.reviewed_at, approved.reviewed_at)
        self.assertIsNone(finished.suggestion)

    def test_two_workers_cannot_claim_the_same_job_and_expired_tokens_are_fenced(self):
        self.add_sample()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = list(pool.map(lambda _: self.repository.claim(), range(2)))
        self.assertEqual(sum(job is not None for job in jobs), 1)
        [original] = [job for job in jobs if job]
        with self.repository.connect() as conn:
            conn.execute("UPDATE extraction_jobs SET lease_until = now() - interval '1 second'")
        replacement = self.repository.claim()
        self.assertEqual(replacement.attempts, 2)
        self.assertFalse(self.repository.finish(original, Draft(title="Expired result")))
        self.assertTrue(self.repository.finish(replacement, DRAFT))
        self.assertEqual(self.repository.list_captures()[0].draft, DRAFT)

    def test_competing_draft_writes_cannot_both_commit(self):
        capture = self.add_sample()

        def try_save(title):
            try:
                return self.repository.save_review(capture.id, ReviewInput(version=0, draft=Draft(title=title)))
            except Conflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            writes = list(pool.map(try_save, ["First edit", "Second edit"]))
        [winner] = [write for write in writes if write]
        [finished] = self.repository.list_captures()
        self.assertEqual(finished.draft, winner.draft)
        self.assertEqual(finished.version, 1)

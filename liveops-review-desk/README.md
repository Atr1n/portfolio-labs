# LiveOps Review Desk

A full-stack workspace for turning game screenshots into reviewed LiveOps events. An analyst compares a capture with suggested fields, saves corrections, then approves the event to publish it to a calendar.

**Stack** · React, TypeScript, Vite, FastAPI, Python 3.12 and PostgreSQL 17.

![Screenshot review workspace with the queue, original game capture, and editable event fields](docs/review-desk.webp)

## Run

From the project directory, run:

```sh
docker compose up --build
```

Open <http://127.0.0.1:8000>. The first startup initializes PostgreSQL and loads four fictional game captures. The API documentation is at <http://127.0.0.1:8000/docs>.

| Demo capture | What to try |
| --- | --- |
| Skybreak Clash | Verify the extracted fields and approve the event |
| Neon Vault Drop | Enter the missing end date shown in the screenshot (December 1, 2026) |
| Frostline Cup | Retry the simulated timeout and inspect the recovered draft |
| Aurora Run | Find the already approved event in the calendar |

The included extractor is a deterministic simulator. It knows the seeded captures. Uploaded PNG, JPEG and WebP screenshots go through the same queue and can be reviewed manually, without API keys or external requests. The maximum upload size is 8 MB. Use `DEMO_DATA=0` before the first startup if you want an empty workspace.

## How it works

- The API validates and stores a screenshot and creates its extraction job in one transaction. An identical upload returns the existing capture.
- A separate Python worker claims jobs with PostgreSQL row locking and a time-limited lease. Another worker can recover an expired lease. Only the current lease holder can complete the job.
- The worker validates structured output before saving it. It applies an automated draft only when the review version is unchanged and there are no saved human edits. A late suggestion cannot change the approved event.
- A review write includes the version the browser edited. Stale writes receive HTTP 409 with the latest state. The interface preserves the editor's draft and lets the reviewer load the latest values or keep their edits. A repeated identical approval returns the stored event.
- PostgreSQL stores screenshots and review state for this local, single-workspace demo. The calendar reads approved records from the same dataset. The project has no user accounts and binds its Compose port to loopback.

## Development and tests

Use Node.js 22.12 or newer and Python 3.12. The database in the default Compose configuration is reachable only from its network. To run the API tests there after `docker compose up --build`, create a test database and run the suite in a temporary container:

```sh
docker compose exec db createdb -U liveops liveops_test
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgresql://liveops:liveops@db/liveops_test \
  -v "$PWD/api/tests:/app/tests:ro" -u 0 api \
  sh -c 'pip install --no-cache-dir httpx==0.28.1 && python -m unittest discover -s tests -v'
```

For local development with PostgreSQL reachable from your machine:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r api/requirements-dev.txt
export DATABASE_URL=postgresql://USER:PASSWORD@localhost/liveops
export TEST_DATABASE_URL=postgresql://USER:PASSWORD@localhost/liveops_test
cd api
python -m unittest discover -s tests -v
python -m liveops.setup
python -m uvicorn liveops.main:from_env --factory
```

Run `python -m liveops.worker` in another terminal from `api/` with the same virtual environment and database URL. Run the frontend from the project root:

```sh
npm --prefix web ci
npm --prefix web run dev
npm --prefix web run build
```

The integration tests create isolated temporary schemas in `TEST_DATABASE_URL`. They cover duplicate uploads, invalid model output, retry, expired job leases, optimistic locking and late extraction results. The Compose volume persists captures and approvals across restarts.

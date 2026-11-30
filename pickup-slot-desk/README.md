# Pickup Slot Desk

A storefront operator reserves a pickup window for an existing order, moves it when a customer calls, or releases it. Each order takes one spot. The desk shows remaining capacity and explains what happened when someone took the last spot or changed the same order in another tab.

## Run locally

Use Python 3.11 or newer. The application has no dependencies to install.

```sh
cd pickup-slot-desk
python3 server.py
```

Open <http://127.0.0.1:3000>. Set `PORT` to change the port or `PICKUP_DB` to use a separate SQLite file. The default `data/pickup.sqlite` retains changes across restarts.

## Try the scenario

1. Select `PK-1041` and reserve `10:00–10:30`, the window with one spot.
2. Move the booking to `10:30–11:00`, then release it. Watch the capacity return to both windows.
3. Open two tabs on a fresh schedule. In each tab choose `10:00–10:30` before submitting. Use `PK-1041` in one tab and `PK-1042` in the other. The second save shows the updated schedule and lets you choose a different window.

## API and consistency

| Endpoint | Behavior |
| --- | --- |
| `GET /api/board` | Returns the demo date, pickup windows, occupancy, orders and their current versions from one SQLite read transaction. |
| `PUT /api/orders/{id}/pickup` | Accepts JSON with `slotId` (a window ID or `null` to release) and `version`, plus a UUIDv4 `Idempotency-Key` header. Returns the outcome and a current schedule. |

- The server validates the request and decides whether a window has space. A SQLite `BEGIN IMMEDIATE` transaction serializes writers and checks the order's version and destination capacity before it updates either window. A failed move leaves the original booking in place.
- A write and its outcome are recorded in the same transaction. Repeating a key with identical input returns the original outcome alongside a new schedule snapshot. A key reused with different input, a stale version, or a full destination produces HTTP 409. A busy database returns HTTP 503 and `Retry-After`.
- The browser reloads the schedule after a conflict and lets the operator select a new window. If it loses a response or times out, it keeps the original request in session storage so **Retry change** can resolve the outcome even after a page reload in that tab.

## Test

From the project directory, run the HTTP integration suite against a temporary SQLite database.

```sh
python3 -m unittest discover -s tests -v
```

The suite covers booking, moving, releasing, persistence, racing for the last spot, stale edits, replaying requests, database contention and invalid inputs.

## Scope

The seeded orders and the fixed sample day are synthetic. The app serves one local workspace on loopback, with a shared SQLite database and no accounts. Time windows are fixed and do not expire. Request outcomes are retained for the life of the demo database. The modern browser UI uses native form controls and the Fetch API. All data originates in the demo database.

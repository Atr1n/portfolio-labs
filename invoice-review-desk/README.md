# Invoice Review Desk

An accounts-payable demo for checking extracted invoice fields against a source record. A reviewer can correct an extracted amount or enter the fields manually. The server checks the amounts and stores the approval in SQLite.

## Run locally

Node.js 22.18 or newer with the built-in SQLite module. There are no dependencies or API keys to install. Some Node.js versions print an experimental SQLite warning.

```sh
cd invoice-review-desk
npm start
```

Open <http://127.0.0.1:3000>. Set `PORT` to override the port.

```sh
npm test
```

## Try the three invoices

| Sample | Result | What to try |
| --- | --- | --- |
| Harbor Supply Co. | All fields extracted | Compare the values and approve. |
| Northline Freight | Extracted total is USD 100 too low | Set Total to `2592.00` and approve. |
| Fieldwork Studio | Extraction times out | Enter the fields manually and approve. |

## How extraction and review work

- `POST /api/extract` takes an `invoiceId` and validates the extractor's result. A malformed result or timeout yields `manual_review` with no draft. A totals mismatch retains the extracted fields for correction.
- The browser and server use the same approval validation. USD amounts are integer cents, and approval requires `subtotal + tax === total`.
- `PUT /api/invoices/:id/approval` saves one immutable approval per invoice. It returns 201 on creation, 200 with the same approval on an exact retry, or 409 with the saved approval if another submission already won.
- The app loads approvals from `GET /api/approvals`. An unsuccessful save keeps the draft on screen for retry. A conflict loads the saved values and explains why they changed.
- Switching invoices aborts the active browser request. Responses can only update the active request's record, and completed drafts are retained during the session.

The extractor is a deterministic simulator and the invoices are synthetic. Unapproved drafts live in browser memory. Approvals survive reloads and server restarts in the local `data/approvals.sqlite` file. The server listens on loopback and the demo has no user accounts or access control.

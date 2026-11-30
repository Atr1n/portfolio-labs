# Invoice Review Desk

An accounts-payable demo for checking extracted invoice fields against a source record. A reviewer can correct an extracted amount or enter the fields manually and approve once the amounts balance.

## Run locally

Node.js 22.18 or newer. There are no dependencies or API keys to install.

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
- USD amounts are parsed and compared as integer cents. Approval requires valid fields and `subtotal + tax === total`.
- Switching invoices aborts the active browser request. Responses can only update the active request's record, and completed drafts are retained during the session.

The extractor is a deterministic simulator and the invoices are synthetic. Drafts and approvals live in browser memory and reset on reload.

# Settlement Match

## Run

Use Node.js 24 or newer. From `settlement-match/`:

```sh
npm ci
npm run dev
```

Open the Vite URL printed in the terminal to use the demo dataset. Confirm a balanced payout, run reconciliation, or open the Activity view. The browser saves demo activity locally.

For the Node.js API and SQLite storage, start the API in one terminal and Vite in another:

```sh
npm run api
```

```sh
VITE_DATA_MODE=api npm run dev
```

To serve a bundled frontend from the Node.js process:

```sh
VITE_DATA_MODE=api npm run build
npm start
```

Open <http://127.0.0.1:4174>. Set `SETTLEMENT_DB` to select a different SQLite file.

To enable model-generated explanations, set server-side `OPENAI_API_KEY` and `OPENAI_MODEL`. Optionally set `OPENAI_BASE_URL` to a compatible endpoint base ending in a slash.

For an MCP client, use `node server/mcp.ts` as the stdio command with this directory as its working directory. Use the same `SETTLEMENT_DB` as the API.

## Test

```sh
npm test
npm run build
npm run train
```

Select `TRF-1048` and switch between the two payout candidates. Confirm `PAY-1048` and check the Activity view after reloading. Select `TRF-1045` to verify that a nonzero difference prevents confirmation.

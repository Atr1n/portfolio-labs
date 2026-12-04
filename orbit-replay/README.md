# Orbit Replay

## Run locally

With Python 3.12 and [uv](https://docs.astral.sh/uv/) installed, run from `orbit-replay/`:

```sh
uv sync --locked
uv run orbit init
uv run orbit serve
```

In a second terminal:

```sh
uv run orbit demo
```

Open [the API console](http://127.0.0.1:8080/docs). To use it, run `uv run orbit token viewer` or `uv run orbit token operator` and paste the token into **Authorize**. Use a new `ORBIT_DATA_DIR` in both terminals for a fresh database.

To run the catalog over MCP stdio, use `uv run orbit mcp` as the client command from the same directory.

For AWS setup and cloud smoke testing, see [deployment instructions](docs/deploy.md).

## Test

```sh
uv sync --locked
uv run ruff check src tests
uv run pytest -q
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra init -backend=false
terraform -chdir=infra validate
terraform -chdir=infra test
```

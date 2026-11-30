# VerifyLab

## Run

From the repository root:

```sh
cd verifylab
docker compose up --build --wait
```

Open <http://127.0.0.1:8000>. Stop the service with `docker compose down`.

### Run without Docker

Use Python 3.12 and Node.js 22.12 or newer. From `verifylab/`:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r api/requirements.txt -r tools/requirements.txt
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.10.0
OMP_NUM_THREADS=1 python -m tools.models
npm --prefix web ci
npm --prefix web run build
python -m uvicorn api.app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. To start with an empty workspace, set `VERIFYLAB_SAMPLE_CASES=0` and point `VERIFYLAB_DB` to a new SQLite path before starting.

## Test

From `verifylab/`, with the virtual environment active:

```sh
python -m pip install -r api/requirements.txt -r api/requirements-test.txt
python -m pytest api/tests -q
npm --prefix web ci
npm --prefix web run build
```

Open **ONB-1048** in the case queue, add a decision note and select **Approve** or **Reject**. Refresh and check the activity history. Use **New verification** to run a check on two photos you have permission to use.

To test PyTorch and ONNX output parity and measure CPU inference after preparing the models:

```sh
python -m tools.benchmark --runs 150
```

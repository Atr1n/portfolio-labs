import argparse
import json
import platform
from base64 import b64encode
from pathlib import Path
from time import perf_counter
from collections.abc import Callable

import numpy as np
import onnxruntime as ort
import torch

from api.app.vision import PAD, VisionEngine, live_score, load_pad
from tools.models import torch_model


def measure(run: Callable[[int], object], count: int) -> dict[str, float]:
    for index in range(20):
        run(index)
    durations = []
    for index in range(count):
        start = perf_counter()
        run(index)
        durations.append((perf_counter() - start) * 1000)
    return {
        "p50_ms": round(float(np.median(durations)), 3),
        "p95_ms": round(float(np.percentile(durations, 95)), 3),
        "calls_per_second": round(count * 1000 / sum(durations), 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare PyTorch and ONNX Runtime on one CPU thread.")
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--runs", type=int, default=150)
    parser.add_argument("--photos", nargs=2, metavar=("REFERENCE", "SELFIE"), type=Path)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    torch.set_num_threads(1)
    model = torch_model(args.models)
    session = load_pad(args.models / PAD)
    input_name = session.get_inputs()[0].name
    rng = np.random.default_rng(42)
    inputs = [rng.integers(0, 256, (1, 3, 80, 80), dtype=np.uint8).astype(np.float32) for _ in range(32)]
    torch_inputs = [torch.from_numpy(sample) for sample in inputs]

    def torch_run(index: int) -> np.ndarray:
        return model(torch_inputs[index % len(inputs)]).numpy()

    def onnx_run(index: int) -> np.ndarray:
        return session.run(None, {input_name: inputs[index % len(inputs)]})[0]

    with torch.inference_mode():
        source = np.stack([torch_run(index) for index in range(len(inputs))])
        target = np.stack([onnx_run(index) for index in range(len(inputs))])
        np.testing.assert_allclose(source, target, atol=2e-4, rtol=1e-4)
        report = {
            "hardware": platform.machine(),
            "torch_version": torch.__version__,
            "onnxruntime_version": ort.__version__,
            "runs": args.runs,
            "threads_per_backend": 1,
            "inputs": "32 seeded synthetic tensors for runtime parity",
            "max_absolute_logit_error": float(np.max(np.abs(source - target))),
            "max_absolute_live_score_error": max(
                abs(live_score(a) - live_score(b)) for a, b in zip(source, target, strict=True)
            ),
            "pytorch_pad": measure(torch_run, args.runs),
            "onnxruntime_pad": measure(onnx_run, args.runs),
        }
    if args.photos:
        engine = VisionEngine(args.models)
        reference, selfie = [b64encode(path.read_bytes()).decode("ascii") for path in args.photos]
        report["image_pipeline"] = measure(lambda _: engine.inspect(reference, selfie), args.runs)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

import argparse
import hashlib
import importlib.util
import os
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen

from api.app.vision import PAD, SFACE, YUNET


ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models"
ZOO_SOURCE = ZOO.replace("media.githubusercontent.com/media", "raw.githubusercontent.com")
UPSTREAM = "https://raw.githubusercontent.com/minivision-ai/Silent-Face-Anti-Spoofing/b6d5f04ad78778917853b25c778acef6d5626d15"
CHECKPOINT = "2.7_80x80_MiniFASNetV2.pth"
ASSETS = {
    YUNET: (
        f"{ZOO}/face_detection_yunet/{YUNET}",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    SFACE: (
        f"{ZOO}/face_recognition_sface/{SFACE}",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
    CHECKPOINT: (
        f"{UPSTREAM}/resources/anti_spoof_models/{CHECKPOINT}",
        "a5eb02e1843f19b5386b953cc4c9f011c3f985d0ee2bb9819eea9a142099bec0",
    ),
    "MiniFASNet.py": (
        f"{UPSTREAM}/src/model_lib/MiniFASNet.py",
        "e498c4ec5e1ddfaba62b941a126c19d65aa564999f3309661fe43ee8bf38acd7",
    ),
    "yunet-license.txt": (
        f"{ZOO_SOURCE}/face_detection_yunet/LICENSE",
        "c83b8120c50ccbd4c4f96edf53141bdd566ebb8f8e9227e415326aa1b1aba958",
    ),
    "sface-license.txt": (
        f"{ZOO_SOURCE}/face_recognition_sface/LICENSE",
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    ),
    "minifasnet-license.txt": (
        f"{UPSTREAM}/LICENSE",
        "daf94bf1dc9cc5700fe5af2c7c0cbd1836e70d509ed78fd0bebef7432edee6fb",
    ),
}


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(name: str, directory: Path) -> Path:
    url, checksum = ASSETS[name]
    path = directory / name
    directory.mkdir(parents=True, exist_ok=True)
    if path.is_file() and digest(path) == checksum:
        return path
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as pending:
        temp = Path(pending.name)
        try:
            with urlopen(url, timeout=60) as response:
                shutil.copyfileobj(response, pending)
            pending.close()
            if digest(temp) != checksum:
                raise RuntimeError(f"SHA-256 mismatch for {name}")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return path


def torch_model(directory: Path):
    import torch

    implementation = fetch("MiniFASNet.py", directory)
    spec = importlib.util.spec_from_file_location("minifasnet_upstream", implementation)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load MiniFASNet architecture")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.MiniFASNetV2(conv6_kernel=(5, 5))
    state = torch.load(fetch(CHECKPOINT, directory), map_location="cpu", weights_only=True)
    model.load_state_dict({key.removeprefix("module."): value for key, value in state.items()})
    return model.eval()


def export_model(model, destination: Path) -> None:
    import torch

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as pending:
        output = Path(pending) / destination.name
        torch.onnx.export(
            model.eval(), torch.zeros(1, 3, 80, 80), output,
            input_names=["face_bgr"], output_names=["logits"], opset_version=17, dynamo=False,
        )
        os.replace(output, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch pinned weights and export the PAD model to ONNX.")
    parser.add_argument("--models", type=Path, default=Path("models"))
    args = parser.parse_args()
    for name in ASSETS:
        fetch(name, args.models)
    export_model(torch_model(args.models), args.models / PAD)
    print(f"Prepared {YUNET}, {SFACE}, and {PAD} in {args.models}")


if __name__ == "__main__":
    main()

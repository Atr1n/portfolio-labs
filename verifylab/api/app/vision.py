from base64 import b64decode
from binascii import Error as Base64Error
from io import BytesIO
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps, UnidentifiedImageError

from .contracts import MAX_IMAGE_BYTES, Signals
from .policy import MODEL_VERSION


YUNET = "face_detection_yunet_2023mar.onnx"
SFACE = "face_recognition_sface_2021dec.onnx"
PAD = "minifasnet-v2.onnx"
LIVE_CLASS = 1


class ImageProblem(ValueError):
    pass


def decode_image(encoded: str) -> np.ndarray:
    try:
        raw = b64decode(encoded, validate=True)
    except (Base64Error, ValueError) as error:
        raise ImageProblem("Choose a valid JPEG or PNG image.") from error
    if len(raw) > MAX_IMAGE_BYTES:
        raise ImageProblem("Each image must be 4 MB or smaller.")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG")) as image:
            width, height = image.size
            if not (96 <= min(width, height) and width * height <= 16_000_000):
                raise ImageProblem("Use an image at least 96 × 96 px and at most 16 megapixels.")
            if getattr(image, "is_animated", False):
                raise ImageProblem("Use a still image.")
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((640, 640), Image.Resampling.LANCZOS)
            return cv2.cvtColor(np.asarray(oriented.convert("RGB")), cv2.COLOR_RGB2BGR)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as error:
        raise ImageProblem("Choose a valid JPEG or PNG image.") from error


def pad_input(image: np.ndarray, face: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    x, y, box_width, box_height = map(float, face[:4])
    scale = min(2.7, (width - 1) / box_width, (height - 1) / box_height)
    crop_width, crop_height = box_width * scale, box_height * scale
    left = np.clip(x + (box_width - crop_width) / 2, 0, width - 1 - crop_width)
    top = np.clip(y + (box_height - crop_height) / 2, 0, height - 1 - crop_height)
    crop = image[int(top) : int(top + crop_height) + 1, int(left) : int(left + crop_width) + 1]
    patch = cv2.resize(crop, (80, 80), interpolation=cv2.INTER_LINEAR)
    return np.ascontiguousarray(patch.transpose(2, 0, 1)[None], dtype=np.float32)


def live_score(logits: np.ndarray) -> float:
    logits = np.asarray(logits, dtype=np.float64).reshape(-1)
    if logits.size != 3 or not np.isfinite(logits).all():
        raise RuntimeError("Invalid presentation model output")
    exp = np.exp(logits - logits.max())
    return float(exp[LIVE_CLASS] / exp.sum())


class FaceModels:
    def __init__(self, model_dir: Path):
        cv2.setNumThreads(1)
        self.detector = cv2.FaceDetectorYN.create(str(model_dir / YUNET), "", (320, 320), 0.85)
        self.recognizer = cv2.FaceRecognizerSF.create(str(model_dir / SFACE), "")

    def face(self, image: np.ndarray) -> np.ndarray:
        height, width = image.shape[:2]
        self.detector.setInputSize((width, height))
        _, faces = self.detector.detect(image)
        if faces is None or len(faces) != 1:
            raise ImageProblem("The image must contain exactly one face.")
        face = faces[0]
        if min(face[2:4]) < 48:
            raise ImageProblem("Move closer so the face fills more of the image.")
        return face

    def embedding(self, image: np.ndarray, face: np.ndarray) -> np.ndarray:
        aligned = self.recognizer.alignCrop(image, face)
        return self.recognizer.feature(aligned).copy()

    def compare(self, reference: np.ndarray, selfie: np.ndarray) -> float:
        score = float(self.recognizer.match(reference, selfie, cv2.FaceRecognizerSF_FR_COSINE))
        if not np.isfinite(score):
            raise RuntimeError("Invalid similarity output")
        return max(-1.0, min(score, 1.0))


def load_pad(path: Path) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


class VisionEngine:
    def __init__(self, model_dir: Path):
        self.faces = FaceModels(model_dir)
        self.pad = load_pad(model_dir / PAD)
        self.pad_name = self.pad.get_inputs()[0].name
        live_score(self.pad.run(None, {self.pad_name: np.zeros((1, 3, 80, 80), np.float32)})[0])

    def _decode(self, encoded: str, label: str) -> tuple[np.ndarray, np.ndarray]:
        try:
            image = decode_image(encoded)
            return image, self.faces.face(image)
        except ImageProblem as error:
            raise ImageProblem(f"{label}: {error}") from error

    def inspect(self, reference: str, selfie: str) -> Signals:
        start = perf_counter()
        ref_img, ref_face = self._decode(reference, "Reference photo")
        selfie_img, selfie_face = self._decode(selfie, "Selfie")
        similarity = self.faces.compare(
            self.faces.embedding(ref_img, ref_face), self.faces.embedding(selfie_img, selfie_face)
        )
        logits = self.pad.run(None, {self.pad_name: pad_input(selfie_img, selfie_face)})[0]
        liveness = live_score(logits)
        return Signals(
            similarity=similarity,
            liveness=liveness,
            latency_ms=round((perf_counter() - start) * 1000, 2),
            model_version=MODEL_VERSION,
        )

import re
from dataclasses import dataclass
from threading import Lock

import cv2
import numpy as np
import onnxruntime as ort
from fast_alpr import ALPR
from open_image_models.detection.core.yolo_v9.inference import YoloV9Detector

from .settings import MODEL
from .store import Plate, timestamp

CPU = ["CPUExecutionProvider"]
PLATE_DETECTOR = MODEL.with_name("plate-detector.onnx")
PLATE_OCR = MODEL.with_name("plate-ocr.onnx")
PLATE_CONFIG = MODEL.with_name("plate-ocr.yaml")
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Read:
    plate: Plate
    quality: float


def session_options(threads: int) -> ort.SessionOptions:
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return options


class Vision:
    def __init__(self):
        for path in (MODEL, PLATE_DETECTOR, PLATE_OCR, PLATE_CONFIG):
            if not path.is_file():
                raise FileNotFoundError(f"Missing {path.name}. Run setup.ps1 to install the local models.")

        cv2.setNumThreads(2)
        self.lock = Lock()
        self.trucks = ort.InferenceSession(str(MODEL), session_options(3), providers=CPU)
        image = self.trucks.get_inputs()[0]
        self.input_name = image.name
        self.height, self.width = image.shape[2:]
        plate_detector = YoloV9Detector(
            PLATE_DETECTOR, ("License Plate",), conf_thresh=0.32,
            providers=CPU, sess_options=session_options(2),
        )
        self.alpr = ALPR(
            detector=plate_detector, ocr_model=None, ocr_device="cpu", ocr_providers=CPU,
            ocr_model_path=PLATE_OCR, ocr_config_path=PLATE_CONFIG, ocr_sess_options=session_options(2),
        )

    def detect(self, frame: np.ndarray) -> list[Box]:
        height, width = frame.shape[:2]
        scale = min(self.width / width, self.height / height)
        resized = cv2.resize(frame, (round(width * scale), round(height * scale)))
        resized_h, resized_w = resized.shape[:2]
        x, y = (self.width - resized_w) // 2, (self.height - resized_h) // 2
        canvas = np.full((self.height, self.width, 3), 114, dtype=np.uint8)
        canvas[y:y + resized_h, x:x + resized_w] = resized
        tensor = np.ascontiguousarray(canvas[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32)
        tensor /= 255.0
        with self.lock:
            output = self.trucks.run(None, {self.input_name: tensor})[0]
        boxes = []
        for x1, y1, x2, y2, score, class_id in output[0]:
            if class_id != 7 or score < 0.24:
                continue
            left, top = max(0.0, (x1 - x) / scale), max(0.0, (y1 - y) / scale)
            right, bottom = min(width, (x2 - x) / scale), min(height, (y2 - y) / scale)
            if right - left >= 18 and bottom - top >= 18:
                boxes.append((float(left), float(top), float(right), float(bottom)))
        return boxes

    def read(self, frame: np.ndarray, box: Box, captured_at: float) -> Read | None:
        height, width = frame.shape[:2]
        left, top, right, bottom = box
        pad = max(6, round((right - left) * 0.055))
        truck = frame[max(0, int(top) - pad):min(height, int(bottom) + pad),
                      max(0, int(left) - pad):min(width, int(right) + pad)]
        with self.lock:
            results = self.alpr.predict(truck)
        candidates = []
        for result in results:
            rect = result.detection.bounding_box
            x1, y1 = max(0, rect.x1), max(0, rect.y1)
            x2, y2 = min(truck.shape[1], rect.x2), min(truck.shape[0], rect.y2)
            if x2 - x1 < 12 or y2 - y1 < 5:
                continue
            plate = truck[y1:y2, x1:x2]
            gray = cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY)
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            text, confidence = None, None
            if result.ocr:
                clean = re.sub(r"[^A-Z0-9]", "", result.ocr.text.upper())
                score = float(np.mean(result.ocr.confidence)) if np.size(result.ocr.confidence) else 0.0
                if 4 <= len(clean) <= 12 and score >= 0.64:
                    text, confidence = clean, score
            ok, jpeg = cv2.imencode(".jpg", plate, [cv2.IMWRITE_JPEG_QUALITY, 94])
            if ok:
                quality = (confidence or 0.0) + min(sharpness / 16000, 0.16) + min((x2 - x1) / 1000, 0.12)
                candidates.append(Read(Plate(text, confidence, timestamp(captured_at), jpeg.tobytes()), quality))
        return max(candidates, key=lambda read: read.quality, default=None)

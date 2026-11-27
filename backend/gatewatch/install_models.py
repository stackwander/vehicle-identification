import hashlib
from urllib.request import urlopen

from .settings import MODEL
from .vision import PLATE_CONFIG, PLATE_DETECTOR, PLATE_OCR, Vision

WEIGHTS = [
    (
        MODEL,
        "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.onnx",
        "2e947b787d9e787b93a16772a5f55b1d4d8c4d86f53146149c5d6a642442d6f7",
    ),
    (
        PLATE_DETECTOR,
        "https://github.com/ankandrew/open-image-models/releases/download/assets/yolo-v9-t-384-license-plates-end2end.onnx",
        "888397b96d761c89db40bc9c305838e8652660f5e282c2cadebbe8d2951a77a8",
    ),
    (
        PLATE_OCR,
        "https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_s_v2_global.onnx",
        "384bbbd2cea3ef54761d3df70822ef3a349ee1a112aeafddbe0e3ba06bc6e47b",
    ),
    (
        PLATE_CONFIG,
        "https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_s_v2_global_plate_config.yaml",
        "0335c74a305173bb6f393efed0fde03cadeaa0b649ed8e19f431016d8232d0a6",
    ),
]


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    for target, url, expected in WEIGHTS:
        if target.is_file() and sha256(target) == expected:
            continue
        print(f"Downloading {target.name}", flush=True)
        partial = target.with_suffix(target.suffix + ".part")
        try:
            with urlopen(url, timeout=45) as incoming, partial.open("wb") as outgoing:
                while chunk := incoming.read(1024 * 1024):
                    outgoing.write(chunk)
            if sha256(partial) != expected:
                raise RuntimeError(f"The checksum for {target.name} did not match the verified release.")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    Vision()
    print("All three CPU models loaded.")


if __name__ == "__main__":
    main()

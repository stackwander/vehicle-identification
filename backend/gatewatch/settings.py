import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, model_validator

BACKEND = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("GATEWATCH_DATA", BACKEND / "data")).resolve()
CONFIG = Path(os.environ.get("GATEWATCH_CONFIG", DATA / "config.json")).resolve()
ASSETS = BACKEND / "assets"
MODEL = DATA / "models" / "yolo26n.onnx"


class Gate(BaseModel):
    axis: Literal["x", "y"] = "x"
    position: float = Field(default=0.52, ge=0.10, le=0.90)
    inbound: Literal["increasing", "decreasing"] = "increasing"


class Source(BaseModel):
    kind: Literal["demo", "video", "camera"] = "demo"
    address: str = Field(default="", max_length=2048)
    label: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def check_address(self):
        self.address = self.address.strip()
        if self.kind == "demo":
            self.address = ""
        elif self.kind == "video":
            if not self.address or Path(self.address).suffix.lower() != ".mp4":
                raise ValueError("Choose an MP4 file.")
        elif not (self.address.isascii() and self.address.isdecimal() and int(self.address) <= 99):
            parsed = urlsplit(self.address)
            if parsed.scheme not in {"rtsp", "rtsps", "http", "https"} or not parsed.hostname:
                raise ValueError("Enter a webcam index (0–99) or an RTSP or HTTP(S) camera URL.")
        return self

    @property
    def name(self) -> str:
        if self.kind == "demo":
            return "Sample footage"
        if self.kind == "video":
            return self.label or Path(self.address).name
        if self.address.isdecimal():
            return f"Webcam {self.address}"
        return "Network camera"


class Settings(BaseModel):
    source: Source = Field(default_factory=Source)
    gate: Gate = Field(default_factory=Gate)
    analysis_fps: int = Field(default=5, ge=2, le=12)


def load_settings() -> Settings:
    if CONFIG.exists():
        return Settings.model_validate_json(CONFIG.read_text(encoding="utf-8-sig"))
    return Settings()


def save_settings(settings: Settings) -> None:
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    pending = CONFIG.with_suffix(".tmp")
    pending.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    pending.replace(CONFIG)

import logging
import math
import time
from dataclasses import dataclass
from threading import Event, Lock, Thread
from uuid import uuid4

import cv2
import numpy as np

from .settings import ASSETS, Gate, Settings, save_settings
from .store import Store
from .tracking import Analyzer, Track
from .vision import Vision

LOG = logging.getLogger(__name__)
PREVIEW_FPS = 14


def preview_jpeg(frame: np.ndarray, gate: Gate, tracks: list[Track], overlay: bool) -> bytes | None:
    height, width = frame.shape[:2]
    scale = min(1.0, 1120 / width, 750 / height)
    preview = cv2.resize(frame, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    if overlay:
        h, w = preview.shape[:2]
        axis = gate.axis == "x"
        line = round((w if axis else h) * gate.position)
        color = (239, 211, 85)
        for start in range(0, h if axis else w, 19):
            first, last = ((line, start), (line, start + 10)) if axis else ((start, line), (start + 10, line))
            cv2.line(preview, first, last, color, 1, cv2.LINE_AA)
        for track in tracks:
            left, top, right, bottom = (round(value * scale) for value in track.box)
            color = (239, 222, 88)
            corner = min(16, (right - left) // 3, (bottom - top) // 3)
            for x, y, horizontal, vertical in [
                (left, top, 1, 1), (right, top, -1, 1), (left, bottom, 1, -1), (right, bottom, -1, -1),
            ]:
                cv2.line(preview, (x, y), (x + horizontal * corner, y), color, 2, cv2.LINE_AA)
                cv2.line(preview, (x, y), (x, y + vertical * corner), color, 2, cv2.LINE_AA)
            tag_y = max(25, top)
            label = f"TRUCK {track.id:02}"
            label_w = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.40, 1)[0][0] + 14
            cv2.rectangle(preview, (left, tag_y - 21), (left + label_w, tag_y - 1), (58, 34, 11), -1)
            cv2.putText(preview, label, (left + 7, tag_y - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.40, color, 1, cv2.LINE_AA)
    ok, data = cv2.imencode(".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return data.tobytes() if ok else None


@dataclass(frozen=True)
class CameraFrame:
    frame: np.ndarray
    at: float
    captured_at: float
    connection: int


class CameraReader:
    def __init__(self, address: str, stop: Event):
        self.address, self.stop = address, stop
        self.lock = Lock()
        self.latest: CameraFrame | None = None
        self.thread = Thread(target=self.read, name="camera-capture", daemon=True)

    def read(self) -> None:
        connection = 0
        while not self.stop.is_set():
            cap = cv2.VideoCapture()
            try:
                if self.address.isdecimal():
                    cap.open(int(self.address), cv2.CAP_ANY)
                else:
                    cap.open(self.address, cv2.CAP_FFMPEG, [
                        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 4500,
                        cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3500,
                    ])
                connection += 1
                while cap.isOpened() and not self.stop.is_set():
                    ok, frame = cap.read()
                    if not ok:
                        break
                    with self.lock:
                        self.latest = CameraFrame(frame, time.monotonic(), time.time(), connection)
            except cv2.error:
                LOG.warning("Camera input disconnected")
            finally:
                cap.release()
                with self.lock:
                    self.latest = None
            self.stop.wait(1.5)

    def current(self) -> CameraFrame | None:
        with self.lock:
            return self.latest


class Playback:
    def __init__(self, settings: Settings, service, autoplay: bool):
        self.settings, self.service = settings, service
        self.id = uuid4().hex
        self.scope = "camera" if settings.source.kind == "camera" else self.id
        self.origin = time.time()
        self.stop, self.play = Event(), Event()
        self.lock = Lock()
        self.overlay = True
        self.frame: bytes | None = None
        self.sequence = 0
        self.state = {
            "phase": "loading", "message": None, "position": 0.0, "duration": None,
            "track_count": 0, "width": 16, "height": 9, "analysis_ms": None,
        }
        if autoplay:
            self.play.set()
        self.thread = Thread(target=self.run, name="gate-playback", daemon=True)

    def start(self) -> None:
        if self.settings.source.kind == "demo":
            self.service.store.seed_demo(self.scope, self.origin, ASSETS / "demo-plate.jpg")
        self.thread.start()

    def status(self) -> dict:
        with self.lock:
            return {
                **self.state, "run_id": self.id, "kind": self.settings.source.kind,
                "name": self.settings.source.name, "gate": self.settings.gate.model_dump(),
                "analysis_fps": self.settings.analysis_fps, "has_frame": self.frame is not None,
                "frame_sequence": self.sequence, "overlay": self.overlay,
            }

    def frame_after(self, sequence: int) -> tuple[int, bytes] | None:
        with self.lock:
            if self.frame is not None and self.sequence != sequence:
                return self.sequence, self.frame
        return None

    def update(self, **fields) -> None:
        with self.lock:
            self.state.update(fields)

    def control(self, action: str) -> None:
        with self.lock:
            phase = self.state["phase"]
            if action == "overlay":
                self.overlay = not self.overlay
            elif action == "pause" and phase == "playing":
                self.play.clear()
                self.state["phase"] = "paused"
            elif action == "play" and phase == "paused":
                self.play.set()
                self.state["phase"] = "playing"
            else:
                raise ValueError("That control is unavailable in the current playback state.")

    def publish(self, frame: np.ndarray, tracks: list[Track], position: float) -> None:
        jpeg = preview_jpeg(frame, self.settings.gate, tracks, self.overlay)
        if jpeg:
            with self.lock:
                self.frame = jpeg
                self.sequence += 1
                self.state.update(
                    width=frame.shape[1], height=frame.shape[0], track_count=len(tracks), position=position,
                )

    def analyze(self, analyzer: Analyzer, frame: np.ndarray, at: float, wall: float) -> list[Track]:
        start = time.perf_counter()
        tracks = analyzer.step(frame, at, wall)
        elapsed = (time.perf_counter() - start) * 1000
        with self.lock:
            prior = self.state["analysis_ms"]
            self.state["analysis_ms"] = round(0.7 * prior + 0.3 * elapsed if prior else elapsed, 1)
        return tracks

    def run(self) -> None:
        try:
            if self.settings.source.kind == "camera":
                self.run_camera()
            else:
                self.run_file()
        except FileNotFoundError as exc:
            self.update(phase="error", message=str(exc))
        except Exception:
            LOG.exception("Video processing failed")
            self.update(phase="error", message="Video processing failed. Check the source and the backend log.")

    def run_file(self) -> None:
        source = self.settings.source
        path = str(ASSETS / "gate-sample.mp4") if source.kind == "demo" else source.address
        cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
        analyzer = None
        position = 0.0
        try:
            ok, frame = cap.read()
            if not ok:
                self.update(phase="error", message="Could not open the MP4. Check the file and its video codec.")
                return

            fps = cap.get(cv2.CAP_PROP_FPS)
            if not math.isfinite(fps) or not 1 <= fps <= 240:
                fps = 25.0
            count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            duration = count / fps if math.isfinite(count) and count > 0 else None
            self.publish(frame, [], 0.0)
            self.update(phase="playing" if self.play.is_set() else "paused", duration=duration)

            index, next_analysis, next_preview = 0, 0.0, 0.0
            preview_frame, preview_at = frame, 0.0
            tracks: list[Track] = []
            rendered_overlay = self.overlay
            due = time.monotonic()
            event_origin = self.origin
            while not self.stop.is_set():
                if not self.play.is_set():
                    if rendered_overlay != self.overlay:
                        rendered_overlay = self.overlay
                        self.publish(preview_frame, tracks, preview_at)
                    self.play.wait(0.09)
                    due = time.monotonic()
                    continue
                if due > time.monotonic():
                    self.stop.wait(min(0.045, due - time.monotonic()))
                    continue

                position = index / fps
                if position >= next_analysis - 0.00001:
                    if analyzer is None:
                        event_origin = time.time() - position
                        analyzer = self.service.analyzer(self.scope, self.settings.gate)
                    tracks = self.analyze(analyzer, frame, position, event_origin + position)
                    target = self.settings.analysis_fps
                    next_analysis = (math.floor((position + 0.00001) * target) + 1) / target
                if position >= next_preview - 0.00001:
                    preview_frame, preview_at = frame, position
                    rendered_overlay = self.overlay
                    self.publish(frame, tracks, position)
                    next_preview = (math.floor((position + 0.00001) * PREVIEW_FPS) + 1) / PREVIEW_FPS

                index += 1
                ok, frame = cap.read()
                if not ok:
                    if analyzer:
                        analyzer.flush(position, final=True)
                    self.update(phase="ended", position=duration or position, track_count=0)
                    while not self.stop.wait(0.12):
                        if rendered_overlay != self.overlay:
                            rendered_overlay = self.overlay
                            self.publish(preview_frame, [], duration or position)
                    break
                due = max(due + 1 / fps, time.monotonic() - 0.25)
        finally:
            cap.release()
            if analyzer is not None:
                analyzer.flush(position, final=True)

    def run_camera(self) -> None:
        camera = CameraReader(self.settings.source.address, self.stop)
        analyzer = self.service.analyzer(self.scope, self.settings.gate)
        camera.thread.start()
        previous, connection, next_analysis = None, 0, 0.0
        next_preview = time.monotonic()
        rate = self.settings.analysis_fps
        tracks: list[Track] = []
        try:
            while not self.stop.wait(max(0.0, next_preview - time.monotonic())):
                next_preview = time.monotonic() + 1 / PREVIEW_FPS
                current = camera.current()
                if current is None:
                    self.update(phase="reconnecting", message="Waiting for the camera. Check its address or connection.")
                    continue
                if current is previous:
                    continue
                previous = current
                if connection != current.connection:
                    analyzer.flush(current.at, final=True)
                    analyzer = self.service.analyzer(self.scope, self.settings.gate)
                    tracks, connection = [], current.connection
                    next_analysis = current.at
                    self.update(phase="live", message=None)
                if current.at >= next_analysis:
                    tracks = self.analyze(analyzer, current.frame, current.at, current.captured_at)
                    next_analysis += (math.floor((current.at - next_analysis) * rate) + 1) / rate
                self.publish(current.frame, tracks, 0.0)
        finally:
            self.stop.set()
            analyzer.flush(previous.at if previous else time.monotonic(), final=True)
            camera.thread.join(timeout=5)


class GateService:
    def __init__(self, store: Store, settings: Settings):
        self.store = store
        self.lock, self.vision_lock = Lock(), Lock()
        self.vision: Vision | None = None
        self.session = Playback(settings, self, autoplay=False)

    def current(self) -> Playback:
        with self.lock:
            return self.session

    def analyzer(self, scope: str, gate: Gate) -> Analyzer:
        with self.vision_lock:
            if self.vision is None:
                self.vision = Vision()
            return Analyzer(self.vision, self.store, scope, gate)

    def switch(self, settings: Settings) -> Playback:
        with self.lock:
            save_settings(settings)
            return self.replace(settings, autoplay=False)

    def control(self, action: str) -> Playback:
        with self.lock:
            if action == "replay" and self.session.settings.source.kind != "camera":
                return self.replace(self.session.settings, autoplay=True)
            self.session.control(action)
            return self.session

    def replace(self, settings: Settings, autoplay: bool) -> Playback:
        session = Playback(settings, self, autoplay)
        session.start()
        self.session.stop.set()
        self.session = session
        return session

    def close(self) -> None:
        session = self.current()
        session.stop.set()
        session.thread.join(timeout=6)

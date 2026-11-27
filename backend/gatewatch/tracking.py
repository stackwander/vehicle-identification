from collections import defaultdict, deque
from dataclasses import dataclass, field
from math import hypot

import numpy as np

from .settings import Gate
from .store import Plate, Store, timestamp
from .vision import Box, Read, Vision


def center(box: Box) -> tuple[float, float]:
    x1, y1, x2, y2 = box
    return (x1 + x2) / 2, (y1 + y2) / 2


def overlap(a: Box, b: Box) -> float:
    common = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1])
    return common / (area - common)


@dataclass
class GateSignal:
    side: int = 0
    candidate: int = 0
    seen: int = 0
    previous: tuple[float, float] | None = None
    crossed_at: float | None = None

    def update(self, position: float, captured_at: float, gate: Gate) -> tuple[str, float] | None:
        offset = position - gate.position
        previous = self.previous
        self.previous = offset, captured_at
        if self.side and previous:
            last_offset, last_at = previous
            if last_offset * self.side > 0 and offset * self.side <= 0:
                self.crossed_at = last_at + (captured_at - last_at) * last_offset / (last_offset - offset)
            elif offset * self.side > 0:
                self.crossed_at = None

        side = 1 if offset >= 0.035 else -1 if offset <= -0.035 else 0
        if side == self.candidate:
            self.seen += 1
        else:
            self.candidate, self.seen = side, 1
        if side == 0 or side == self.side or self.seen < 2:
            return None

        prior, self.side = self.side, side
        crossing, self.crossed_at = self.crossed_at, None
        if prior == 0:
            return None
        inward = 1 if gate.inbound == "increasing" else -1
        return "in" if side == inward else "out", crossing if crossing is not None else captured_at


@dataclass
class Track:
    id: int
    box: Box
    last_seen: float
    velocity: tuple[float, float] = (0.0, 0.0)
    gate: GateSignal = field(default_factory=GateSignal)
    reads: deque[tuple[float, Read]] = field(default_factory=lambda: deque(maxlen=10))
    last_read: float = -100.0
    last_visit: int | None = None

    def estimate(self, at: float) -> Box:
        dx = self.velocity[0] * (at - self.last_seen)
        dy = self.velocity[1] * (at - self.last_seen)
        x1, y1, x2, y2 = self.box
        return x1 + dx, y1 + dy, x2 + dx, y2 + dy

    def observe(self, box: Box, at: float) -> None:
        x, y = center(self.box)
        nx, ny = center(box)
        elapsed = max(0.01, at - self.last_seen)
        vx, vy = self.velocity
        self.velocity = (0.3 * vx + 0.7 * (nx - x) / elapsed, 0.3 * vy + 0.7 * (ny - y) / elapsed)
        self.box, self.last_seen = box, at
        if elapsed > 0.9:
            self.gate = GateSignal()

    def best_plate(self, at: float) -> Plate | None:
        reads = [read for instant, read in self.reads if at - instant <= 4.5]
        if not reads:
            return None
        groups: dict[str, list[Read]] = defaultdict(list)
        for read in reads:
            if read.plate.text:
                groups[read.plate.text].append(read)
        ranked = sorted(groups.values(), key=lambda group: sum(r.plate.confidence or 0 for r in group), reverse=True)
        best = max(reads, key=lambda read: read.quality)
        if ranked:
            winner = max(ranked[0], key=lambda read: read.quality)
            if (len(ranked[0]) >= 2 and (len(ranked) == 1 or len(ranked[0]) > len(ranked[1]))) or (
                len(ranked) == 1 and (winner.plate.confidence or 0) >= 0.90
            ):
                return winner.plate
        return Plate(None, None, best.plate.captured_at, best.plate.jpeg)


class Tracker:
    def __init__(self):
        self.tracks: dict[int, Track] = {}
        self.next_id = 1

    def update(self, boxes: list[Box], at: float) -> list[Track]:
        self.tracks = {key: track for key, track in self.tracks.items() if at - track.last_seen <= 1.15}
        proposals = []
        for key, track in self.tracks.items():
            estimate = track.estimate(at)
            x, y = center(estimate)
            diagonal = hypot(estimate[2] - estimate[0], estimate[3] - estimate[1])
            for index, box in enumerate(boxes):
                bx, by = center(box)
                distance = hypot(bx - x, by - y) / diagonal
                iou = overlap(estimate, box)
                if iou >= 0.12 or distance < 0.38:
                    proposals.append((distance + 0.55 * (1 - iou), key, index))

        assigned, matched = set(), set()
        observations = []
        for _, key, index in sorted(proposals):
            if key in matched or index in assigned:
                continue
            track = self.tracks[key]
            track.observe(boxes[index], at)
            observations.append(track)
            matched.add(key)
            assigned.add(index)
        for index, box in enumerate(boxes):
            if index not in assigned:
                track = Track(self.next_id, box, at)
                self.tracks[track.id] = track
                self.next_id += 1
                observations.append(track)
        return observations


@dataclass
class Passage:
    track: Track
    direction: str
    crossed_at: float
    confirmed_at: float


class Analyzer:
    def __init__(self, vision: Vision, store: Store, scope: str, gate: Gate):
        self.vision, self.store, self.scope, self.gate = vision, store, scope, gate
        self.tracker = Tracker()
        self.passages: list[Passage] = []

    def step(self, frame: np.ndarray, at: float, captured_at: float) -> list[Track]:
        observations = self.tracker.update(self.vision.detect(frame), at)
        dimension = 0 if self.gate.axis == "x" else 1
        extent = frame.shape[1 - dimension]
        candidates = []
        for track in observations:
            position = center(track.box)[dimension] / extent
            crossing = track.gate.update(position, captured_at, self.gate)
            if crossing:
                self.passages.append(Passage(track, *crossing, at))
            distance = abs(position - self.gate.position)
            if at - track.last_read >= 0.40 and distance <= 0.27:
                candidates.append((track.last_read, distance, track))
        for _, _, track in sorted(candidates, key=lambda candidate: candidate[:2])[:2]:
            track.last_read = at
            read = self.vision.read(frame, track.box, captured_at)
            if read:
                track.reads.append((at, read))
        self.flush(at)
        return observations

    def flush(self, at: float, final: bool = False) -> None:
        waiting = []
        for event in self.passages:
            if not final and at - event.confirmed_at < 0.9:
                waiting.append(event)
                continue
            track = event.track
            track.last_visit = self.store.record(
                self.scope, event.direction, timestamp(event.crossed_at), track.best_plate(at), track.last_visit,
            )
        self.passages = waiting

import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

PAGE_SIZE = 7


@dataclass(frozen=True)
class Plate:
    text: str | None
    confidence: float | None
    captured_at: str
    jpeg: bytes


def timestamp(value: float) -> str:
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="milliseconds")


def plate_label(text: str) -> str:
    match = re.fullmatch(r"([A-Z]{2,4})([0-9]{2,6})", text)
    return " ".join(match.groups()) if match else text


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS visits (
                    id INTEGER PRIMARY KEY,
                    scope TEXT NOT NULL,
                    plate TEXT,
                    time_in TEXT,
                    time_out TEXT,
                    updated_at TEXT NOT NULL,
                    captured_at TEXT,
                    confidence REAL,
                    crop BLOB
                );
                CREATE INDEX IF NOT EXISTS recent_visits ON visits (scope, updated_at DESC);
                CREATE UNIQUE INDEX IF NOT EXISTS open_plate ON visits (scope, plate)
                    WHERE plate IS NOT NULL AND time_out IS NULL;
            """)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def record(self, scope: str, direction: str, crossed_at: str, plate: Plate | None,
               previous_visit: int | None) -> int:
        text = plate.text if plate else None
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            match = None
            if text:
                match = db.execute(
                    "SELECT id, plate, time_in FROM visits WHERE scope = ? AND time_out IS NULL AND plate = ?",
                    (scope, text),
                ).fetchone()
            if match is None and previous_visit is not None and direction == "out":
                candidate = db.execute(
                    "SELECT id, plate, time_in FROM visits WHERE scope = ? AND id = ? AND time_out IS NULL",
                    (scope, previous_visit),
                ).fetchone()
                if candidate is not None and (not text or not candidate["plate"] or text == candidate["plate"]):
                    match = candidate

            evidence = (text, plate.captured_at, plate.confidence, plate.jpeg) if plate else (None,) * 4
            if match is None:
                cursor = db.execute(
                    """INSERT INTO visits (scope, time_in, time_out, updated_at, plate, captured_at, confidence, crop)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (scope, crossed_at if direction == "in" else None,
                     crossed_at if direction == "out" else None, crossed_at, *evidence),
                )
                return cursor.lastrowid

            if direction == "out" and crossed_at >= match["time_in"]:
                db.execute("UPDATE visits SET time_out = ?, updated_at = ? WHERE id = ?",
                           (crossed_at, crossed_at, match["id"]))
                if text or (plate is not None and not match["plate"]):
                    db.execute("UPDATE visits SET plate = ?, captured_at = ?, confidence = ?, crop = ? WHERE id = ?",
                               (*evidence, match["id"]))
            return match["id"]

    def seed_demo(self, scope: str, start: float, image: Path) -> None:
        crop = image.read_bytes()
        sample = [
            ("LXR4821", 3, None),
            ("LEC8106", 13, None),
            ("RIN2370", 24, 10),
            ("MNA5642", 32, None),
            ("KPB9118", 47, 16),
            ("FDS7043", 64, None),
            ("BRT1285", 78, 39),
        ]
        with self.connection() as db:
            for index, (plate, arrival, departure) in enumerate(sample):
                time_in = timestamp(start - arrival * 60)
                time_out = timestamp(start - departure * 60) if departure is not None else None
                db.execute(
                    """INSERT INTO visits (scope, plate, time_in, time_out, updated_at, captured_at, confidence, crop)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (scope, plate, time_in, time_out, time_out or time_in, time_in if index == 0 else None,
                     0.98 if index == 0 else None, crop if index == 0 else None),
                )

    def dashboard(self, scope: str, query: str, status: str, page: int) -> dict:
        columns = """id, plate, time_in, time_out, updated_at, captured_at, confidence, crop IS NOT NULL AS has_crop"""
        conditions = ["scope = ?"]
        args = [scope]
        if status == "in":
            conditions.append("time_out IS NULL")
        elif status == "out":
            conditions.append("time_out IS NOT NULL")
        if query:
            conditions.append("(instr(COALESCE(plate, ''), ?) > 0 OR instr('TRK' || printf('%04d', id), ?) > 0)")
            clean = re.sub(r"[^A-Z0-9]", "", query.upper())
            args.extend((clean, clean))
        where = " AND ".join(conditions)
        with self.connection() as db:
            db.execute("BEGIN")
            stats = db.execute(
                """SELECT COUNT(*) FILTER (WHERE time_out IS NULL) AS on_site,
                          COUNT(time_in) AS entries, COUNT(time_out) AS exits
                   FROM visits WHERE scope = ?""", (scope,),
            ).fetchone()
            total = db.execute(f"SELECT COUNT(*) FROM visits WHERE {where}", args).fetchone()[0]
            pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
            current = min(page, pages)
            visits = db.execute(
                f"""SELECT {columns} FROM visits WHERE {where}
                    ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?""",
                (*args, PAGE_SIZE, (current - 1) * PAGE_SIZE),
            ).fetchall()
            latest = db.execute(
                f"SELECT {columns} FROM visits WHERE scope = ? ORDER BY updated_at DESC, id DESC LIMIT 1",
                (scope,),
            ).fetchone()
        return {
            "stats": dict(stats), "visits": [self.serialize(row) for row in visits],
            "latest": self.serialize(latest) if latest else None,
            "total": total, "page": current, "pages": pages, "page_size": PAGE_SIZE,
        }

    @staticmethod
    def serialize(row: sqlite3.Row) -> dict:
        visit = dict(row)
        visit["vehicle_id"] = plate_label(row["plate"]) if row["plate"] else f"TRK-{row['id']:04}"
        visit["has_crop"] = bool(row["has_crop"])
        visit["status"] = "out" if row["time_out"] else "in"
        return visit

    def visit(self, scope: str, visit_id: int) -> dict | None:
        with self.connection() as db:
            row = db.execute(
                """SELECT id, plate, time_in, time_out, updated_at, captured_at, confidence,
                          crop IS NOT NULL AS has_crop FROM visits WHERE scope = ? AND id = ?""",
                (scope, visit_id),
            ).fetchone()
            return self.serialize(row) if row else None

    def crop(self, scope: str, visit_id: int) -> bytes | None:
        with self.connection() as db:
            row = db.execute("SELECT crop FROM visits WHERE scope = ? AND id = ?", (scope, visit_id)).fetchone()
            return row["crop"] if row else None

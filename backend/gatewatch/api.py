import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from .playback import GateService
from .settings import DATA, Gate, Settings, Source, load_settings
from .store import Store

UPLOADS = DATA / "uploads"
MAX_UPLOAD = 1024 * 1024 * 1024
NO_CACHE = {"Cache-Control": "no-store"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    service = GateService(Store(DATA / "gatewatch.sqlite3"), load_settings())
    service.current().start()
    app.state.gate = service
    try:
        yield
    finally:
        service.close()


app = FastAPI(title="Gatewatch", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get(
        "GATEWATCH_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000",
    ).split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Gatewatch"],
)


def gate(request: Request) -> GateService:
    return request.app.state.gate


def local_control(x_gatewatch: str | None = Header(default=None)):
    if x_gatewatch != "1":
        raise HTTPException(403, "Open the local dashboard to change the video source or playback.")


class SourceChange(BaseModel):
    kind: Literal["demo", "video", "camera"]
    upload_id: UUID | None = None
    label: str = Field(default="", max_length=120)
    camera_address: str = Field(default="", max_length=2048)
    gate: Gate
    analysis_fps: int = Field(ge=2, le=12)


class Control(BaseModel):
    action: Literal["play", "pause", "replay", "overlay"]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/state")
def state(
    service: GateService = Depends(gate),
    q: str = Query(default="", max_length=64),
    status: Literal["all", "in", "out"] = "all",
    page: int = Query(default=1, ge=1),
    selected: int | None = Query(default=None, ge=1),
):
    session = service.current()
    selected_visit = service.store.visit(session.scope, selected) if selected else None
    return {
        "source": session.status(),
        **service.store.dashboard(session.scope, q, status, page),
        "selected": selected_visit,
    }


@app.get("/api/feed/{run_id}")
async def feed(run_id: str, request: Request, service: GateService = Depends(gate)):
    session = service.current()
    if run_id != session.id:
        raise HTTPException(404, "This feed has changed.")

    async def frames():
        sequence = -1
        while not session.stop.is_set() and not await request.is_disconnected():
            frame = session.frame_after(sequence)
            if frame:
                sequence, jpeg = frame
                yield (
                    b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(jpeg)).encode("ascii") + b"\r\n\r\n" + jpeg + b"\r\n"
                )
            await asyncio.sleep(0.045)

    return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame", headers=NO_CACHE)


@app.get("/api/frame/{run_id}")
def frame(run_id: str, service: GateService = Depends(gate)):
    session = service.current()
    current = session.frame_after(-1) if run_id == session.id else None
    if current is None:
        raise HTTPException(404, "No camera frame is available.")
    return Response(current[1], media_type="image/jpeg", headers=NO_CACHE)


@app.get("/api/visits/{run_id}/{visit_id}/plate")
def plate(run_id: str, visit_id: int, service: GateService = Depends(gate)):
    session = service.current()
    jpeg = service.store.crop(session.scope, visit_id) if run_id == session.id else None
    if not jpeg:
        raise HTTPException(404, "No plate image is available for this visit.")
    return Response(jpeg, media_type="image/jpeg", headers=NO_CACHE)


@app.post("/api/upload", dependencies=[Depends(local_control)])
def upload(file: UploadFile):
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if Path(name).suffix.lower() != ".mp4":
        raise HTTPException(400, "Choose an MP4 file.")
    if file.size is not None and (not file.size or file.size > MAX_UPLOAD):
        raise HTTPException(413, "Choose a nonempty MP4 up to 1 GB.")

    UPLOADS.mkdir(parents=True, exist_ok=True)
    upload_id = uuid4()
    final = UPLOADS / f"{upload_id.hex}.mp4"
    partial = final.with_suffix(".part")
    written = 0
    try:
        with partial.open("xb") as target:
            while chunk := file.file.read(1024 * 1024):
                written += len(chunk)
                if written > MAX_UPLOAD:
                    raise HTTPException(413, "Choose an MP4 up to 1 GB.")
                target.write(chunk)
        if written == 0:
            raise HTTPException(400, "The MP4 is empty.")
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)
    return {"upload_id": upload_id, "label": name[:120]}


@app.post("/api/source", dependencies=[Depends(local_control)])
def source(change: SourceChange, service: GateService = Depends(gate)):
    previous = service.current().settings.source
    try:
        if change.kind == "video":
            if change.upload_id:
                path = UPLOADS / f"{change.upload_id.hex}.mp4"
                if not path.is_file():
                    raise ValueError("Upload the MP4 again before applying the source.")
                chosen = Source(kind="video", address=str(path), label=change.label)
            elif previous.kind == "video":
                chosen = previous
            else:
                raise ValueError("Choose an MP4 file.")
        elif change.kind == "camera":
            address = change.camera_address.strip() or (previous.address if previous.kind == "camera" else "")
            chosen = Source(kind="camera", address=address)
        else:
            chosen = Source()
        session = service.switch(Settings(source=chosen, gate=change.gate, analysis_fps=change.analysis_fps))
    except ValidationError as exc:
        raise HTTPException(400, exc.errors(include_url=False, include_input=False)[0]["msg"]) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return session.status()


@app.post("/api/control", dependencies=[Depends(local_control)])
def control(command: Control, service: GateService = Depends(gate)):
    try:
        return service.control(command.action).status()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

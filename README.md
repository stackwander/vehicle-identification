# Gatewatch

Gatewatch records truck visits at a single bidirectional gate. The dashboard shows the vehicle ID, time in, time out, and current status beside the camera feed and the captured plate image.

## Run Gatewatch

Prerequisites are Node.js 20.9 or later, Python 3.13, and `uv` on PATH. Run a starter from the project folder.

```powershell
.\start.bat
```

```bash
bash ./start.sh
```

Use `start.bat` on Windows or `start.sh` in Bash. Both install the locked dependencies, download about 23 MB of checksum-verified model files, build the frontend, and start the two local services. Add `--setup-only` to prepare the application without starting it. The first setup needs internet access. Later runs reuse verified model files and installed packages when the dependency files match.

Open Gatewatch and press **Play**. The bundled 22-second clip shows one truck enter and exit, followed by a second arrival. The dashboard starts with illustrative sample history so you can also try the filters and select a visit before playback. [Local dashboard](http://127.0.0.1:3000)

## Use your footage

1. Open **Change source** and choose **MP4 file** or **Live camera**. MP4 uploads up to 1 GB are saved locally. For a camera, use `0` for the first webcam, a different index for another device, or an RTSP or HTTP(S) stream URL.
2. Set the gate line to **Vertical** for side-to-side movement or **Horizontal** for near-to-far movement. Set the line position and the direction that counts as an arrival. The dashed line in the feed shows the applied position.
3. Select **Apply source**. Press **Play** for MP4 playback. For a camera, wait for the **Live** badge before starting the first pass. Use **Restart clip** to run a file again from the beginning with a fresh visit log.

The dashboard saves the current source and gate settings in `backend/data/config.json`. To configure a source before startup, copy `backend/config.example.json` to that path and edit it. On Windows, use forward slashes in local MP4 paths, for example `C:/Footage/gate.mp4`, with `"kind": "video"`. For live operation, use a stable view where the truck is visible on both sides of the line and the required plate is readable on approach.

## How crossings become visits

- YOLO26n detects trucks. A lightweight tracker follows the center of each truck and confirms a crossing after observing it on both sides of the line. The timestamp comes from the crossing frames. MP4 timestamps use the playback start time plus the clip offset.
- FastALPR runs YOLOv9-t-384 and CCT-S v2 on truck crops. Gatewatch compares reads across frames and retains a plate image when available. An unreadable crossing receives a temporary vehicle ID. An exit with a matching plate closes the open visit. An unmatched exit keeps its arrival time blank.
- The source preview, inference, SQLite visit history, and plate crops run and stay on this computer. Camera history persists across restarts. The analysis target starts at 5 FPS and is adjustable in the source dialog.

The bundled clip uses generated imagery. Use representative gate footage to check detection, line placement, and plate accuracy for your site.

## Project files

- `frontend/` contains the Next.js and TypeScript dashboard.
- `backend/gatewatch/` contains the FastAPI service, video processing, tracking, and storage.
- `backend/data/` holds model files, configuration, uploads, and the SQLite database. Logs from `start.ps1` are in `.cache/logs/`.

Git ignores downloaded weights, local configuration, visits, uploaded footage, and generated build files. The bundled sample clip is included with the source for the demo.

The PowerShell entry points are `.\setup.ps1` and `.\start.ps1`. For development, use `.\start.ps1 -Dev`. The backend listens on port 8000 and the dashboard on port 3000, both on loopback.

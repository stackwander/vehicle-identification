# 🚚 Gatewatch — Local Truck Gate and Plate Recognition

[![Next.js 16.4.6](https://img.shields.io/badge/Next.js-16.4.6-111827?logo=nextdotjs&logoColor=white)](frontend/package.json)
[![TypeScript 7.0.2](https://img.shields.io/badge/TypeScript-7.0.2-3178C6?logo=typescript&logoColor=white)](frontend/package.json)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](backend/pyproject.toml)
[![FastAPI 0.165.0](https://img.shields.io/badge/FastAPI-0.165.0-009688?logo=fastapi&logoColor=white)](backend/pyproject.toml)
[![ONNX Runtime CPU](https://img.shields.io/badge/ONNX%20Runtime-CPU-14695e)](backend/gatewatch/vision.py)

Gatewatch records truck visits at a single bidirectional gate. The dashboard shows **Vehicle ID**, **Time in**, **Time out**, and **In/Out** status alongside the camera feed and latest plate capture. Truck detection and plate recognition run locally on the CPU.

## 🎬 Demo

The bundled 22-second clip shows a truck arriving and later departing, followed by a second arrival. The dashboard opens with illustrative visit history. Playing the clip generates new visits and plate crops from its frames. [Bundled sample MP4](backend/assets/gate-sample.mp4)

---

## 📐 Architecture & Flow

![Gatewatch component diagram showing the Next.js dashboard, FastAPI backend, video runtime, CPU models, and local SQLite storage](docs/gatewatch-architecture.png)

[Editable component diagram](docs/gatewatch-architecture.svg)

### How a crossing becomes a visit

1. **Capture.** OpenCV reads the selected MP4 or live camera. The preview shows the virtual gate line and tracked truck boxes.
2. **Track.** YOLO26n detects trucks. A motion tracker follows each truck across frames and confirms its direction and crossing time after observing it on both sides of the line.
3. **Read.** FastALPR finds the plate inside the truck crop and reads its characters. Gatewatch compares reads across frames and keeps the plate text, confidence, and image when available.
4. **Record.** An arrival opens a visit. An exit with a matching plate closes the open visit. A confirmed crossing with an unreadable plate receives a temporary vehicle ID. An unmatched exit has a blank arrival time.

<details>
<summary>Detailed processing flow</summary>

![Gatewatch processing flow from video inputs through truck detection, tracking, plate recognition, and visit storage](mermaid-diagram.png)

</details>

---

## ✨ Key Features

- **Gate activity dashboard** with arrivals, departures, vehicles on premises, and a searchable visit log.
- **Configurable video input** from the bundled sample, a local MP4 upload, a webcam, or an RTSP or HTTP(S) stream.
- **Adjustable gate line** with an inbound direction and an analysis rate that defaults to 5 FPS.
- **Plate evidence** with the original crop, recognized text, confidence, and capture time.
- **Local history** stored in SQLite. Live camera visits persist across app restarts.

---

## 📂 Repository Structure

```text
.
├── backend/
│   ├── assets/                  # Bundled sample video and plate image
│   ├── gatewatch/               # FastAPI, video processing, tracking, storage
│   ├── config.example.json      # Example source and gate settings
│   └── uv.lock                  # Locked Python dependencies
├── frontend/
│   ├── app/                     # Next.js dashboard and source controls
│   └── package-lock.json        # Locked frontend dependencies
├── docs/
│   ├── gatewatch-architecture.png
│   └── gatewatch-architecture.svg
├── mermaid-diagram.png          # Detailed processing flow
├── start.bat                    # Windows starter
└── start.sh                     # Bash starter
```

The app creates `backend/data/` for model files, settings, uploads, and SQLite visits. Git ignores those runtime files and the generated build output. The bundled sample video is included with the source.

---

## 🚀 Getting Started

### Prerequisites

- **Node.js 20.9 or later** with npm
- **Python 3.13**
- **uv** on PATH
- Internet access for the initial dependency and model downloads

### Start from the project folder

**Windows PowerShell**

```powershell
.\start.bat
```

**Bash**

```bash
bash ./start.sh
```

Both starters install the locked dependencies, download about 23 MB of model files, verify their checksums, build the frontend, and launch the dashboard and API. Later runs reuse verified model files and installed frontend packages when the dependency files match. Append `--setup-only` to install and build only.

Keep the launcher terminal open during the demo. The dashboard listens on port 3000 and the API on port 8000, both on loopback. Press **Ctrl+C** in the terminal to stop the app.

For the separate PowerShell setup and launch commands, use `.\setup.ps1` and `.\start.ps1`. Use `.\start.ps1 -Dev` for frontend development.

---

## 🎤 Run the Demo Locally

1. **Open the dashboard.** After startup, wait for **Local engine online** in the header. [Local dashboard](http://127.0.0.1:3000/)
2. **Select the sample.** Open **Change source** and choose **Sample**. Set the gate line to **Vertical**, the line position to **52% from left**, the inbound direction to **Left to right**, and the analysis rate to **5 FPS**. Choose **Apply source**.
3. **Play the clip.** Press **Play** below the camera feed and let the 22-second clip finish. The dashed gate line and truck outlines show where crossings are measured.
4. **Check the two new visits.** Search for either vehicle ID in the log and select its row to see the plate crop, recognized text, and confidence.

   | Vehicle ID | Expected result | Status |
   | --- | --- | --- |
   | `LEB 2407` | One visit with both **Time in** and **Time out** | **Out** |
   | `LXP 6159` | An arrival time and a blank **Time out** | **In** |

5. **Replay.** Select **Replay** in the camera controls after the clip ends. A fresh sample run starts with illustrative history and generates the two visits again.

With the sample settings, the counters go from **4 on premises, 7 arrivals, and 3 departures** to **5 on premises, 9 arrivals, and 4 departures**.

---

## 🧩 The Building Blocks

| Component | Job | Source |
| --- | --- | --- |
| Next.js dashboard | Shows playback, visit filters, and selected plate evidence | [dashboard.tsx](frontend/app/dashboard.tsx) |
| FastAPI service | Serves dashboard state, preview frames, plate images, and source controls | [api.py](backend/gatewatch/api.py) |
| Video runtime | Reads the source, manages playback, and renders the preview | [playback.py](backend/gatewatch/playback.py) |
| Tracking and gate logic | Confirms crossings and collects plate evidence | [tracking.py](backend/gatewatch/tracking.py) |
| Vision inference | Runs the vehicle detector and FastALPR on the CPU | [vision.py](backend/gatewatch/vision.py) |
| SQLite visit store | Records arrival and departure times and stores plate crops | [store.py](backend/gatewatch/store.py) |

### Local Model Files

The starters download the three ONNX weights and OCR configuration to `backend/data/models/` by default. [Model installer](backend/gatewatch/install_models.py)

| Model | File | Use |
| --- | --- | --- |
| YOLO26n | `yolo26n.onnx` | Detects trucks in video frames |
| YOLOv9-t-384 | `plate-detector.onnx` | Locates the number plate in a truck crop |
| CCT-S v2 | `plate-ocr.onnx`, with `plate-ocr.yaml` | Reads the plate characters |

---

## 🔧 Configuration

### Use Your Own Footage

1. **Choose the source.** In **Change source**, choose **MP4 file** for a local upload up to 1 GB or **Live camera** for a webcam index such as `0` or an RTSP or HTTP(S) stream URL.
2. **Calibrate the gate.** Use a **Vertical** line for side-to-side movement or a **Horizontal** line for top-to-bottom movement in the frame. Set its position and choose the direction that counts as an arrival.
3. **Apply and run.** Select **Apply source**. For MP4 playback, press **Play**. For a camera, wait for the **Live** badge before the first pass.

The source and gate settings are saved in `backend/data/config.json`. To set a source before startup, copy the example to that path and edit it. For a local MP4, use `"kind": "video"` and the file path in `source.address`, for example `C:/Footage/gate.mp4` on Windows. MP4 visit times use the playback start time plus the clip offset. [Example configuration](backend/config.example.json)

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `GATEWATCH_DATA` | `backend/data/` | Directory for models, uploads, and the database |
| `GATEWATCH_CONFIG` | `config.json` in the data directory | Path to source and gate settings |
| `GATEWATCH_ORIGINS` | Loopback dashboard origins on port 3000 | Comma-separated frontend origins accepted by the API |
| `NEXT_PUBLIC_GATEWATCH_API` | `http://127.0.0.1:8000` | API URL used by the dashboard at build time |

---

## 🧪 Verification

The Windows batch and Git Bash starters were checked on this PC. The video pipeline was exercised with the bundled sample, an uploaded MP4, and a local HTTP camera test stream. Use representative gate footage to measure recognition accuracy for your camera angle and plate formats.

To check the frontend after setup, run these commands from the project folder.

```sh
cd frontend
npm run typecheck
npm run build
```
